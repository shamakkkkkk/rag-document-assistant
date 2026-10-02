// Empty = same origin (Docker Compose, nginx proxies /api). Set VITE_API_URL when the API is on another domain.
const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

function describeError(body, status) {
  const detail = body && body.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join('; ')
  return `Request failed (${status})`
}

async function request(path, options = {}) {
  let res
  try {
    res = await fetch(`${BASE}/api${path}`, options)
  } catch {
    throw new Error('Cannot reach the server. Is the backend running?')
  }
  if (res.status === 204) return null
  let body = null
  try {
    body = await res.json()
  } catch {
    /* non-JSON error page */
  }
  if (!res.ok) throw new Error(describeError(body, res.status))
  return body
}

const json = (method, data) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

export const api = {
  stats: () => request('/stats'),
  documents: () => request('/documents'),
  upload: (file) => {
    const form = new FormData()
    form.append('file', file)
    return request('/documents', { method: 'POST', body: form })
  },
  deleteDocument: (id) => request(`/documents/${id}`, { method: 'DELETE' }),
  chat: (question) => request('/chat', json('POST', { question })),
  settings: () => request('/settings'),
  saveSettings: (data) => request('/settings', json('PUT', data)),
  localStatus: () => request('/settings/local-status'),
  testSettings: () => request('/settings/test', { method: 'POST' }),
}
