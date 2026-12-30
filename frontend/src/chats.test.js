import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { ask, chats, removeChat, retry, startChat, stop } from './chats.js'
import { library } from './library.js'
import { doc, event, mockApi, stats, streamOf } from './testing.js'

const neverAnswers = () => new Response(new ReadableStream())
const answer = (text, sources = []) =>
  streamOf(event({ type: 'delta', text }), event({ type: 'done', status: 'answered', answer: text, sources }))
const chat = (id) => chats.get().list.find((item) => item.id === id)
const finished = (id) => vi.waitFor(() => expect(chat(id).turns.at(-1).status).not.toBe('working'))

beforeEach(() => {
  chats.set({ list: [] })
  localStorage.clear()
  library.set({ documents: [doc(1, 'geo.txt')], stats, problems: [] })
})
afterEach(() => vi.unstubAllGlobals())

test('a conversation is answered, saved and sent as history with the next question', async () => {
  const requests = mockApi({ 'POST /chat/stream': ({ question }) => answer(`About ${question}`) })
  const id = startChat('Paris', [1])
  await finished(id)
  ask(id, 'and Rome?')
  await vi.waitFor(() => expect(chat(id).turns).toHaveLength(2))
  await finished(id)

  expect(chat(id).turns.map((turn) => turn.answer)).toEqual(['About Paris', 'About and Rome?'])
  expect(requests[1].body).toEqual({
    question: 'and Rome?',
    history: [{ question: 'Paris', answer: 'About Paris' }],
    document_ids: [1],
  })
  expect(JSON.parse(localStorage.getItem('chats'))[0].turns).toHaveLength(2)
})

test('stopping keeps what has been written so far', async () => {
  mockApi({
    'POST /chat/stream': (_, signal) => {
      const body = new ReadableStream({
        start(controller) {
          controller.enqueue(new TextEncoder().encode(event({ type: 'delta', text: 'The capital' })))
          signal.addEventListener('abort', () => controller.error(new DOMException('Aborted', 'AbortError')))
        },
      })
      return new Response(body)
    },
  })
  const id = startChat('Paris')
  await vi.waitFor(() => expect(chat(id).turns[0].answer).toBe('The capital'))
  stop(id)
  await finished(id)
  expect(chat(id).turns[0]).toMatchObject({ status: 'stopped', answer: 'The capital' })
})

test('a failed question can be asked again', async () => {
  let attempts = 0
  mockApi({
    'POST /chat/stream': () =>
      attempts++ ? answer('Paris') : Response.json({ detail: 'The local AI is starting.' }, { status: 503 }),
  })
  const id = startChat('Capital?')
  await finished(id)
  expect(chat(id).turns[0]).toMatchObject({ status: 'error', answer: 'The local AI is starting.' })
  retry(id)
  await finished(id)
  expect(chat(id).turns).toHaveLength(1)
  expect(chat(id).turns[0]).toMatchObject({ status: 'answered', answer: 'Paris' })
})

test('the question waits until the first document is read', async () => {
  library.set({ documents: [doc(1, 'geo.txt', { status: 'processing', progress: 40 })] })
  const requests = mockApi({ 'POST /chat/stream': () => answer('Paris') })
  const id = startChat('Capital?')
  expect(chat(id).turns[0].stage).toMatchObject({ stage: 'indexing', filename: 'geo.txt', progress: 40 })
  expect(requests).toHaveLength(0)
  library.set({ documents: [doc(1, 'geo.txt')] })
  await finished(id)
  expect(chat(id).turns[0].answer).toBe('Paris')
})

test('on the first start the question waits for the local AI', async () => {
  library.set({ stats: { ...stats, provider: 'local', provider_ready: false, provider_message: 'Downloading (42%)' } })
  mockApi({ 'POST /chat/stream': () => answer('Paris') })
  const id = startChat('Capital?')
  expect(chat(id).turns[0].stage).toEqual({ stage: 'starting', message: 'Downloading (42%)' })
  library.set({ stats: { ...stats, provider: 'local' } })
  await finished(id)
  expect(chat(id).turns[0].answer).toBe('Paris')
})

test('a question is not lost when the page is closed before the answer', async () => {
  mockApi({ 'POST /chat/stream': neverAnswers })
  startChat('Capital?')
  const saved = JSON.parse(localStorage.getItem('chats'))
  localStorage.setItem('chats', JSON.stringify([...saved, null, { something: 'else' }]))

  vi.resetModules()
  const reopened = await import('./chats.js')
  const { list } = reopened.chats.get()
  expect(list).toHaveLength(1) // what isn't a conversation is ignored
  expect(list[0].turns).toMatchObject([{ question: 'Capital?', status: 'stopped' }])
})

test('two tabs do not overwrite the conversations of each other', () => {
  mockApi({ 'POST /chat/stream': neverAnswers })
  startChat('written here')
  localStorage.setItem('chats', JSON.stringify([{ id: 'x', title: 'from another tab', turns: [] }]))
  window.dispatchEvent(new StorageEvent('storage', { key: 'chats' }))
  expect(chats.get().list.map(({ title }) => title)).toEqual(['written here', 'from another tab'])
})

test('a conversation about a document that was deleted continues with all others', async () => {
  const requests = mockApi({ 'POST /chat/stream': () => answer('ok') })
  const id = startChat('Capital?', [1])
  await finished(id)
  library.set({ documents: [doc(2, 'other.txt')] })
  ask(id, 'And Rome?')
  await finished(id)
  expect(requests.map(({ body }) => body.document_ids)).toEqual([[1], null])
})

test('full storage drops the oldest conversations instead of failing', async () => {
  mockApi({ 'POST /chat/stream': () => answer('ok') })
  const ids = ['first', 'second'].map((question) => startChat(question))
  await Promise.all(ids.map(finished))
  const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation((_, value) => {
    if (JSON.parse(value).length > 1) throw new DOMException('full', 'QuotaExceededError')
    localStorage.saved = value
  })
  const id = startChat('third')
  await finished(id)
  write.mockRestore()
  expect(JSON.parse(localStorage.saved).map(({ title }) => title)).toEqual(['third'])
  removeChat(id)
  expect(chats.get().list).toHaveLength(2)
})
