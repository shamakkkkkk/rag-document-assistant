import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import StatusBadge from '../components/StatusBadge.jsx'
import { formatBytes, PROVIDER_LABELS } from '../utils.js'

export default function Documents() {
  const [docs, setDocs] = useState(null)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [dragging, setDragging] = useState(false)
  const inputRef = useRef(null)

  const load = useCallback(async () => {
    try {
      setDocs(await api.documents())
      setError('')
    } catch (e) {
      setError(e.message)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const hasProcessing = docs && docs.some((d) => d.status === 'processing')
  useEffect(() => {
    if (!hasProcessing) return undefined
    const timer = setInterval(load, 2000)
    return () => clearInterval(timer)
  }, [hasProcessing, load])

  async function uploadFiles(files) {
    if (!files.length) return
    setUploading(true)
    setError('')
    try {
      for (const file of files) await api.upload(file)
    } catch (e) {
      setError(e.message)
    } finally {
      setUploading(false)
      if (inputRef.current) inputRef.current.value = ''
      load()
    }
  }

  async function remove(doc) {
    if (!window.confirm(`Delete "${doc.filename}" and its indexed text?`)) return
    try {
      await api.deleteDocument(doc.id)
    } catch (e) {
      setError(e.message)
    }
    load()
  }

  return (
    <div>
      <h1>Documents</h1>

      <label
        className={`dropzone${dragging ? ' dragging' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); uploadFiles([...e.dataTransfer.files]) }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.txt,application/pdf,text/plain"
          multiple
          disabled={uploading}
          onChange={(e) => uploadFiles([...e.target.files])}
        />
        <span className="dropzone-title">{uploading ? 'Uploading…' : 'Choose files or drop them here'}</span>
        <span className="muted">PDF with selectable text, or TXT · up to 20 MB each</span>
      </label>

      {error && <div className="notice notice-error" role="alert">{error}</div>}

      {docs === null && !error && <p className="muted">Loading…</p>}
      {docs && docs.length === 0 && (
        <div className="empty">
          <strong>No documents yet</strong>
          <p className="muted">Upload a PDF or TXT file to start asking questions about it.</p>
        </div>
      )}
      {docs && docs.length > 0 && (
        <ul className="doc-list">
          {docs.map((d) => (
            <li key={d.id} className="doc">
              <div className="doc-main">
                <span className="doc-name">{d.filename}</span>
                <span className="muted doc-meta">
                  {formatBytes(d.size_bytes)}
                  {d.page_count ? `, ${d.page_count} pages` : ''}
                  {d.status === 'ready' ? `, ${d.chunk_count} chunks` : ''}
                  {` · indexed with ${PROVIDER_LABELS[d.provider]}`}
                </span>
                {d.status === 'failed' && d.error && <span className="doc-error">{d.error}</span>}
              </div>
              <StatusBadge status={d.status} />
              <button className="btn btn-quiet" onClick={() => remove(d)}>Delete</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
