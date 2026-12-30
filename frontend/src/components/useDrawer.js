import { useEffect, useRef } from 'react'

/** A panel that slides over the page on small screens: Escape closes it, and the keyboard focus
 *  moves into it and back. */
export function useDrawer(open, onClose) {
  const panel = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const before = document.activeElement
    panel.current.querySelector('.drawer-close').focus()
    const onKeyDown = (event) => event.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      before?.focus({ preventScroll: true })
    }
  }, [open, onClose])
  return panel
}
