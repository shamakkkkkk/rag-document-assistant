import { FileText, Plus, Settings, X } from 'lucide-react'
import { useState } from 'react'
import { chats, removeChat } from '../chats.js'
import { library } from '../library.js'
import { Link, navigate } from '../router.jsx'
import { useStore } from '../store.js'
import Confirm from './Confirm.jsx'
import Logo from './Logo.jsx'
import { useDrawer } from './useDrawer.js'

function AiStatus({ stats }) {
  return (
    <p className="ai-status" role="status">
      <span className={`dot ${stats.provider_ready ? '' : 'dot-wait'}`} aria-hidden="true" />
      {stats.provider_ready ? (
        <span>
          {stats.provider_name}
          <small>{stats.chat_model}</small>
        </span>
      ) : (
        <span>{stats.provider_message}</span>
      )}
    </p>
  )
}

function RecentChat({ chat, current }) {
  const [asking, setAsking] = useState(false)
  if (asking) {
    return (
      <li>
        <Confirm
          question="Delete this conversation?"
          onNo={() => setAsking(false)}
          onYes={() => {
            removeChat(chat.id)
            if (current) navigate('/')
          }}
        />
      </li>
    )
  }
  return (
    <li>
      <Link to={`/chat/${chat.id}`} title={chat.title} aria-current={current ? 'page' : undefined}>
        <span>{chat.title}</span>
      </Link>
      <button className="icon-button" onClick={() => setAsking(true)} aria-label={`Delete “${chat.title}”`}>
        <X />
      </button>
    </li>
  )
}

export default function Sidebar({ route, open, onClose }) {
  const { list } = useStore(chats)
  const { documents, stats } = useStore(library)
  const panel = useDrawer(open, onClose)
  const current = (page) => (route.page === page ? 'page' : undefined)

  return (
    <>
      {open && <div className="scrim" onClick={onClose} />}
      <aside
        ref={panel}
        className={`sidebar${open ? ' open' : ''}`}
        onClick={(event) => event.target.closest('a') && onClose()}
      >
        <div className="sidebar-head">
          <Link to="/" className="brand">
            <Logo /> Document Assistant
          </Link>
          <button className="icon-button drawer-close" onClick={onClose} aria-label="Close menu">
            <X />
          </button>
        </div>
        <nav aria-label="Main">
          <Link to="/" className="nav-item" aria-current={current('home')}>
            <Plus /> <span>New question</span>
          </Link>
          <Link to="/documents" className="nav-item" aria-current={current('documents')}>
            <FileText /> <span>Documents</span>
            {documents?.length > 0 && <small>{documents.length}</small>}
          </Link>
          <Link to="/settings" className="nav-item" aria-current={current('settings')}>
            <Settings /> <span>Settings</span>
          </Link>
        </nav>
        {list.length > 0 && (
          <nav className="recent" aria-labelledby="recent-title">
            <h2 id="recent-title">Recent questions</h2>
            <ul>
              {list.map((chat) => (
                <RecentChat key={chat.id} chat={chat} current={route.id === chat.id} />
              ))}
            </ul>
          </nav>
        )}
        <div className="sidebar-foot">
          {stats && <AiStatus stats={stats} />}
          {stats?.source_url && (
            <a href={stats.source_url} target="_blank" rel="noreferrer">
              Source code
            </a>
          )}
        </div>
      </aside>
    </>
  )
}
