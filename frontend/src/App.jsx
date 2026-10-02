import { useEffect, useState } from 'react'
import Dashboard from './pages/Dashboard.jsx'
import Documents from './pages/Documents.jsx'
import Chat from './pages/Chat.jsx'
import Settings from './pages/Settings.jsx'
import { api } from './api.js'
import { PROVIDER_LABELS } from './utils.js'

const PAGES = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'documents', label: 'Documents' },
  { id: 'chat', label: 'Chat' },
  { id: 'settings', label: 'Settings' },
]

export default function App() {
  const [page, setPage] = useState('dashboard')
  const [provider, setProvider] = useState(null)

  useEffect(() => {
    api.stats().then((s) => setProvider(s.provider)).catch(() => setProvider(null))
  }, [page])

  const go = (id) => setPage(id)

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">§</span>
          <span className="brand-name">Document Assistant</span>
        </div>
        <nav className="nav" aria-label="Main">
          {PAGES.map((p) => (
            <button
              key={p.id}
              className={`nav-item${page === p.id ? ' active' : ''}`}
              onClick={() => go(p.id)}
              aria-current={page === p.id ? 'page' : undefined}
            >
              {p.label}
            </button>
          ))}
        </nav>
        {provider && <div className="provider-chip">Using {PROVIDER_LABELS[provider]}</div>}
      </aside>
      <main className="content">
        {page === 'dashboard' && <Dashboard go={go} />}
        {page === 'documents' && <Documents />}
        {page === 'chat' && <Chat go={go} />}
        {page === 'settings' && <Settings />}
      </main>
    </div>
  )
}
