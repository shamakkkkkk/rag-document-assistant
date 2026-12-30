import { afterEach, expect, test, vi } from 'vitest'
import { api, readEvents } from './api.js'
import { event, mockApi, streamOf } from './testing.js'

afterEach(() => vi.unstubAllGlobals())

const all = async (events) => {
  const list = []
  for await (const item of events) list.push(item)
  return list
}

test('reads events that arrive in arbitrary pieces', async () => {
  const text = event({ type: 'delta', text: 'Привет' }) + event({ type: 'done' })
  const bytes = new TextEncoder().encode(text)
  const parts = [bytes.slice(0, 33), bytes.slice(33, 34), bytes.slice(34)] // cuts a letter and an event in half
  expect(await all(readEvents(streamOf(...parts).body))).toEqual([{ type: 'delta', text: 'Привет' }, { type: 'done' }])
})

const lostConnection = () =>
  new Response(new ReadableStream({ start: (stream) => stream.error(new TypeError('network error')) }))

test.each([
  ['ends too early', () => streamOf(event({ type: 'delta', text: 'The capital of' }))],
  ['loses its connection', lostConnection],
])('an answer that %s is an error, not a short answer', async (_, reply) => {
  mockApi({ 'POST /chat/stream': reply })
  await expect(all(api.ask({ question: 'q' }))).rejects.toThrow('interrupted')
})

test('an error event ends the answer with its message', async () => {
  mockApi({ 'POST /chat/stream': () => streamOf(event({ type: 'error', message: 'The AI is out of memory.' })) })
  await expect(all(api.ask({ question: 'q' }))).rejects.toThrow('out of memory')
})

test.each([
  [Response.json({ detail: 'This file is already in your library.' }, { status: 409 }), 'already in your library'],
  [Response.json({ detail: [{ msg: 'Field required' }] }, { status: 422 }), 'Field required'],
  [new Response('<html>Bad gateway</html>', { status: 502 }), 'starting or not reachable'],
  [new Response('', { status: 413 }), 'too large'],
])('explains failed requests', async (response, message) => {
  mockApi({ 'GET /documents': () => response })
  await expect(api.documents()).rejects.toThrow(message)
})

test('the workspace id stays the same in a browser that blocks storage', async () => {
  vi.stubGlobal('localStorage', undefined)
  vi.resetModules() // like opening the page anew
  const page = await import('./api.js')
  const requests = mockApi({ 'GET /documents': [], 'POST /samples/handbook': {} })
  await page.api.addSample('handbook')
  await page.api.documents()
  const [added, listed] = requests.map(({ headers }) => headers['X-Workspace-Id'])
  expect(listed).toBe(added)
})

test('every browser has one random workspace id', async () => {
  localStorage.clear()
  const requests = mockApi({ 'GET /documents': [] })
  await api.documents()
  await api.documents()
  const ids = requests.map(({ headers }) => headers['X-Workspace-Id'])
  expect(ids[0]).toMatch(/^[0-9a-f-]{32,36}$/)
  expect(ids[1]).toBe(ids[0])
})
