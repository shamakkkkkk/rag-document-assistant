import { randomId, storage } from './store.js'

// Empty: the API is on the same address, which is the normal case. See .env.example.
const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

let ownId // a browser that blocks storage must not get a new, empty library with every request

/** The public demo keeps every browser's files apart by this random id. Other installations ignore it. */
function workspaceId() {
  const saved = storage.read('workspace', null)
  if (saved) return saved
  ownId ??= randomId()
  storage.write('workspace', ownId)
  return ownId
}

function describeError(body, status) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((item) => item.msg).join('; ')
  if (status === 413) return 'This file is too large.'
  if (status >= 502 && status <= 504) return 'The server is starting or not reachable. Try again in a minute.'
  return `The request failed (error ${status}).`
}

async function send(path, options = {}) {
  let response
  try {
    response = await fetch(`${BASE}/api${path}`, {
      ...options,
      headers: { 'X-Workspace-Id': workspaceId(), ...options.headers },
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('Cannot reach the server.', { cause: error })
  }
  if (!response.ok) throw new Error(describeError(await response.json().catch(() => null), response.status))
  return response
}

async function request(path, options) {
  const response = await send(path, options)
  return response.status === 204 ? null : response.json()
}

const json = (method, data) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

const INTERRUPTED = 'The connection was interrupted before the answer was complete.'

/** Reads server-sent events ("data: {...}" separated by empty lines) as they arrive. */
export async function* readEvents(body) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read().catch((cause) => {
      throw new Error(INTERRUPTED, { cause })
    })
    if (done) return
    buffer += value
    const events = buffer.split('\n\n')
    buffer = events.pop() // the last one may be incomplete
    for (const event of events) yield JSON.parse(event.replace(/^data: /, ''))
  }
}

export const api = {
  stats: () => request('/stats'),
  warmUp: () => request('/warm-up', { method: 'POST' }),
  documents: () => request('/documents'),
  upload(file) {
    const form = new FormData()
    form.append('file', file)
    return request('/documents', { method: 'POST', body: form })
  },
  reindex: (id) => request(`/documents/${id}/index`, { method: 'POST' }),
  deleteDocument: (id) => request(`/documents/${id}`, { method: 'DELETE' }),
  samples: () => request('/samples'),
  addSample: (id) => request(`/samples/${id}`, { method: 'POST' }),
  settings: () => request('/settings'),
  saveSettings: (data) => request('/settings', json('PUT', data)),
  testSettings: () => request('/settings/test', { method: 'POST' }),
  /** Yields the events described in the API docs. The last one is always "done". */
  async *ask(data, signal) {
    const response = await send('/chat/stream', { ...json('POST', data), signal })
    for await (const event of readEvents(response.body)) {
      if (event.type === 'error') throw new Error(event.message)
      yield event
      if (event.type === 'done') return
    }
    throw new Error(INTERRUPTED)
  },
}
