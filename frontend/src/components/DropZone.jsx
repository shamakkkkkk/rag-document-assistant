import { useEffect, useState } from 'react'
import { uploadFiles } from '../library.js'
import { navigate } from '../router.jsx'

/** Files can be dropped anywhere. Without this the browser would open them and leave the app. */
export default function DropZone() {
  const [dragging, setDragging] = useState(false)
  useEffect(() => {
    let timer = null
    const hasFiles = (event) => event.dataTransfer?.types.includes('Files')
    const listeners = {
      dragover(event) {
        if (!hasFiles(event)) return
        event.preventDefault()
        setDragging(true)
        // This event repeats as long as the files are over the window. If it stops, they have left.
        clearTimeout(timer)
        timer = setTimeout(() => setDragging(false), 700)
      },
      drop(event) {
        if (!hasFiles(event)) return
        event.preventDefault()
        clearTimeout(timer)
        setDragging(false)
        uploadFiles([...event.dataTransfer.files])
        navigate('/documents')
      },
    }
    for (const [name, listener] of Object.entries(listeners)) window.addEventListener(name, listener)
    return () => {
      clearTimeout(timer)
      for (const [name, listener] of Object.entries(listeners)) window.removeEventListener(name, listener)
    }
  }, [])
  return dragging && <div className="drop-hint">Drop your files here</div>
}
