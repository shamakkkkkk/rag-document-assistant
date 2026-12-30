import { useSyncExternalStore } from 'react'

/** Four addresses don't need a routing library: / , /chat/:id , /documents and /settings. */
const CHANGED = 'app:navigate'

export function navigate(path) {
  if (path === window.location.pathname) return
  window.history.pushState(null, '', path)
  window.scrollTo(0, 0) // for Back and Forward the browser restores the position itself
  window.dispatchEvent(new Event(CHANGED))
}

function subscribe(listener) {
  window.addEventListener('popstate', listener) // Back and Forward
  window.addEventListener(CHANGED, listener)
  return () => {
    window.removeEventListener('popstate', listener)
    window.removeEventListener(CHANGED, listener)
  }
}

export function useRoute() {
  const path = useSyncExternalStore(subscribe, () => window.location.pathname)
  const [page, id] = path.split('/').filter(Boolean)
  if (page === 'chat' && id) return { page: 'chat', id }
  return { page: ['documents', 'settings'].includes(page) ? page : 'home' }
}

export function Link({ to, onClick, ...props }) {
  function follow(event) {
    onClick?.(event)
    const newTab = event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0
    if (event.defaultPrevented || newTab) return
    event.preventDefault()
    navigate(to)
  }
  return <a href={to} onClick={follow} {...props} />
}
