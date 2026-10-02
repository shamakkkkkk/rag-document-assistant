import { useEffect, useState } from 'react'
import { api } from '../api.js'

export default function Dashboard({ go }) {
  const [stats, setStats] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.stats().then(setStats).catch((e) => setError(e.message))
  }, [])

  const waiting = stats ? stats.provider === 'local' && !stats.provider_ready : false
  useEffect(() => {
    if (!waiting) return undefined
    const timer = setInterval(() => {
      api.stats().then(setStats).catch(() => {})
    }, 3000)
    return () => clearInterval(timer)
  }, [waiting])

  if (error) return <div className="notice notice-error" role="alert">{error}</div>
  if (!stats) return <p className="muted">Loading…</p>

  const steps = [
    {
      done: stats.provider_ready,
      title: 'Pick a model provider',
      text: stats.provider_message,
      action: 'Open settings',
      page: 'settings',
    },
    {
      done: stats.documents_ready > 0,
      title: 'Upload a document',
      text: 'PDF (with selectable text) or TXT, up to 20 MB.',
      action: 'Upload',
      page: 'documents',
    },
    {
      done: false,
      title: 'Ask a question',
      text: 'Answers come only from your documents and show their sources.',
      action: 'Open chat',
      page: 'chat',
    },
  ]

  return (
    <div>
      <h1>Dashboard</h1>

      {stats.documents_processing > 0 && (
        <div className="notice">{stats.documents_processing} document(s) are being processed.</div>
      )}
      {stats.documents_failed > 0 && (
        <div className="notice notice-error">
          {stats.documents_failed} document(s) failed to process. Open Documents for details.
        </div>
      )}
      {stats.documents_ready > 0 && stats.searchable_documents === 0 && (
        <div className="notice notice-warn">
          Your documents were indexed with a different provider, so they can't be searched now.
          Switch back in Settings or upload them again.
        </div>
      )}

      <h2>Get started</h2>
      <ol className="steps">
        {steps.map((s) => (
          <li key={s.title} className={s.done ? 'step done' : 'step'}>
            <div>
              <strong>{s.title}</strong>
              <p className="muted">{s.text}</p>
            </div>
            <button className="btn" onClick={() => go(s.page)}>{s.action}</button>
          </li>
        ))}
      </ol>
    </div>
  )
}
