import { Menu } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import DropZone from './components/DropZone.jsx'
import Logo from './components/Logo.jsx'
import Sidebar from './components/Sidebar.jsx'
import { chats } from './chats.js'
import { library, loadLibrary } from './library.js'
import Chat from './pages/Chat.jsx'
import Documents from './pages/Documents.jsx'
import Home from './pages/Home.jsx'
import Settings from './pages/Settings.jsx'
import { Link, useRoute } from './router.jsx'
import { useStore } from './store.js'

export default function App() {
  const route = useRoute()
  const { offline } = useStore(library)
  const { list } = useStore(chats)
  const [menuOpen, setMenuOpen] = useState(false)
  const closeMenu = useCallback(() => setMenuOpen(false), [])
  const main = useRef(null)
  const chat = route.page === 'chat' ? list.find((item) => item.id === route.id) : null

  useEffect(() => {
    loadLibrary()
  }, [])

  const heading = { documents: 'Documents', settings: 'Settings', chat: chat?.title }[route.page]
  useEffect(() => {
    document.title = heading ? `${heading} · Document Assistant` : 'Document Assistant'
  }, [heading])

  useEffect(() => {
    // Keyboard and screen reader continue in the new page, unless a field there already has the focus.
    if (!main.current.contains(document.activeElement)) main.current.focus({ preventScroll: true })
  }, [route.page, route.id])

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <Logo /> Document Assistant
        </Link>
        <button className="icon-button" onClick={() => setMenuOpen(true)} aria-label="Open menu" aria-expanded={menuOpen}>
          <Menu />
        </button>
      </header>
      <Sidebar route={route} open={menuOpen} onClose={closeMenu} />
      <main ref={main} tabIndex={-1}>
        {offline && (
          <p className="offline" role="alert">
            {offline} The page updates by itself as soon as it works again.
          </p>
        )}
        {route.page === 'home' && <Home />}
        {route.page === 'chat' && <Chat key={route.id} chat={chat} />}
        {route.page === 'documents' && <Documents />}
        {route.page === 'settings' && <Settings />}
      </main>
      <DropZone />
    </div>
  )
}
