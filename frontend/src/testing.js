import { vi } from 'vitest'

/** Answers the requests of the app. routes: { 'GET /documents': data or (body) => data or Response } */
export function mockApi(routes) {
  const requests = []
  vi.stubGlobal('fetch', async (url, { method = 'GET', body, signal, headers } = {}) => {
    const name = `${method} ${url.replace('/api', '')}`
    const sent = typeof body === 'string' ? JSON.parse(body) : body
    requests.push({ name, body: sent, headers })
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
    if (!(name in routes)) throw new Error(`Unexpected request: ${name}`)
    const route = routes[name]
    const reply = typeof route === 'function' ? await route(sent, signal) : route
    return reply instanceof Response ? reply : Response.json(reply)
  })
  return requests
}

/** A stream of server-sent events. Every string in `parts` arrives separately. */
export function streamOf(...parts) {
  const encoder = new TextEncoder()
  const body = new ReadableStream({
    async start(controller) {
      for (const part of parts) {
        controller.enqueue(typeof part === 'string' ? encoder.encode(part) : part)
        await new Promise((resolve) => setTimeout(resolve))
      }
      controller.close()
    },
  })
  return new Response(body)
}

export const event = (data) => `data: ${JSON.stringify(data)}\n\n`

export const stats = {
  provider_ready: true,
  provider_name: 'Local AI',
  chat_model: 'llama3.2',
  max_upload_mb: 20,
  demo: false,
}

export const doc = (id, filename, more = {}) => ({
  id,
  filename,
  status: 'ready',
  searchable: true,
  size_bytes: 1000,
  page_count: 6,
  progress: 100,
  created_at: '2026-01-01T00:00:00Z',
  ...more,
})
