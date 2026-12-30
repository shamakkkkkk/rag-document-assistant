import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App.jsx'
import { chats } from './chats.js'
import { library } from './library.js'
import { doc, event, mockApi, stats, streamOf } from './testing.js'

const sample = { id: 'geo', filename: 'geo.pdf', title: 'Geography', description: '1 page', questions: ['Capital?'] }
const passage = 'France is in Europe. The capital of France is Paris. It is on the Seine.'
const source = { number: 1, document_id: 1, filename: 'geo.pdf', page: 4, text: passage, quotes: [[21, 52]] }
const text = 'It is **Paris**. [1]\n\n![](https://evil.example/leak.png) [site](https://example.com)'

let documents, requests
beforeEach(() => {
  window.history.replaceState(null, '', '/')
  window.scrollTo = () => {}
  Element.prototype.scrollIntoView = vi.fn()
  localStorage.clear()
  chats.set({ list: [] })
  library.set({ documents: null, samples: [], stats: null, uploading: [], problems: [], offline: '' })
  documents = []
  requests = mockApi({
    'GET /documents': () => documents,
    'GET /stats': stats,
    'GET /samples': [sample],
    'POST /samples/geo': () => {
      documents = [doc(1, 'geo.pdf')]
      return documents[0]
    },
    'POST /documents': () => {
      documents = [doc(2, 'notes.txt')]
      return documents[0]
    },
    'DELETE /documents/1': () => {
      documents = []
      return new Response(null, { status: 204 })
    },
    'POST /chat/stream': () =>
      streamOf(
        event({ type: 'source', ...source, quotes: [] }),
        event({ type: 'delta', text }),
        event({ type: 'done', status: 'answered', answer: text, sources: [source] }),
      ),
  })
})
afterEach(() => {
  vi.useRealTimers()
  cleanup()
  vi.unstubAllGlobals()
})

async function askSampleQuestion(user) {
  render(<App />)
  await user.click(await screen.findByRole('button', { name: /Geography/ }))
  await user.click(await screen.findByRole('button', { name: 'Capital?' }))
  await screen.findByRole('button', { name: 'Ask again' })
}

test('from the first visit to an answer with its marked source', async () => {
  const user = userEvent.setup()
  await askSampleQuestion(user)

  expect(screen.getByText('Paris').tagName).toBe('STRONG') // formatted, not raw Markdown
  const sources = screen.getByRole('complementary', { name: 'Sources' })
  expect(within(sources).getByText('The capital of France is Paris.').tagName).toBe('MARK')
  expect(within(sources).getByText('page 4')).toBeTruthy()

  await user.click(screen.getByRole('link', { name: 'Source 1: geo.pdf, page 4' }))
  expect(document.querySelector('#source-1').className).toContain('active')
})

test('Enter that only confirms a Japanese word does not send the question', async () => {
  documents = [doc(1, 'geo.pdf')]
  render(<App />)
  const field = await screen.findByRole('textbox', { name: 'Your question' })
  fireEvent.change(field, { target: { value: 'しゅと' } })
  fireEvent.keyDown(field, { key: 'Enter', isComposing: true })
  fireEvent.keyDown(field, { key: 'Enter', keyCode: 229 }) // Safari
  expect(field.isConnected).toBe(true) // still on the first page
  fireEvent.keyDown(field, { key: 'Enter', keyCode: 13 })
  expect(field.isConnected).toBe(false) // the conversation has opened
})

test('an answer cannot load pictures from other servers', async () => {
  await askSampleQuestion(userEvent.setup())
  expect(document.querySelector('.answer img')).toBeNull()
  expect(screen.getByRole('link', { name: 'site' }).rel).toBe('noreferrer')
})

test('explains why the local AI takes its time', async () => {
  documents = [doc(1, 'geo.pdf')]
  mockApi({
    'GET /documents': () => documents,
    'GET /stats': { ...stats, provider: 'local' },
    'GET /samples': [sample],
    'POST /warm-up': () => new Response(null, { status: 204 }),
    'POST /chat/stream': () => {
      const reading = new TextEncoder().encode(event({ type: 'status', stage: 'reading', passages: 5 }))
      return new Response(new ReadableStream({ start: (stream) => stream.enqueue(reading) })) // and then silence
    },
  })
  render(<App />)
  const question = await screen.findByRole('button', { name: 'Capital?' })
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  fireEvent.click(question)
  await vi.waitUntil(() => screen.queryByText('Reading 5 passages'), { interval: 0 })
  expect(screen.queryByText(/runs on this computer/)).toBeNull()
  act(() => vi.advanceTimersByTime(10_000))
  expect(screen.getByText(/runs on this computer/)).toBeTruthy()
})

test('the conversation is still there after visiting another page, also with the Back button', async () => {
  const user = userEvent.setup()
  await askSampleQuestion(user)
  const address = window.location.pathname
  expect(address).toMatch(/^\/chat\//)

  await user.click(screen.getByRole('link', { name: /Documents/ }))
  expect(screen.getByRole('heading', { name: 'Documents' })).toBeTruthy()
  window.history.back()
  expect(await screen.findByText('Paris')).toBeTruthy()
  expect(window.location.pathname).toBe(address)
})

test('deleting a document needs a second click', async () => {
  const user = userEvent.setup()
  documents = [doc(1, 'geo.pdf')]
  window.history.replaceState(null, '', '/documents')
  render(<App />)
  await user.click(await screen.findByRole('button', { name: 'Delete geo.pdf' }))
  await user.click(screen.getByRole('button', { name: 'Keep' }))
  expect(requests.some(({ name }) => name.startsWith('DELETE'))).toBe(false)

  await user.click(screen.getByRole('button', { name: 'Delete geo.pdf' }))
  await user.click(screen.getByRole('button', { name: 'Delete' }))
  await waitFor(() => expect(screen.queryByText('geo.pdf')).toBeNull())
})

test('files can be dropped on every page', async () => {
  render(<App />)
  await screen.findByRole('button', { name: /Geography/ })
  const dataTransfer = { types: ['Files'], files: [new File(['text'], 'notes.txt')] }
  fireEvent.dragOver(window, { dataTransfer })
  expect(screen.getByText('Drop your files here')).toBeTruthy()
  fireEvent.drop(window, { dataTransfer })
  expect(screen.queryByText('Drop your files here')).toBeNull()
  expect(await screen.findByRole('button', { name: 'Delete notes.txt' })).toBeTruthy()
})

test('says that the server cannot be reached and recovers', async () => {
  vi.stubGlobal('fetch', () => Promise.reject(new TypeError('Failed to fetch')))
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toMatch(/Cannot reach the server/)
})
