import { FileText, RotateCw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import Confirm from '../components/Confirm.jsx'
import DemoNotice from '../components/DemoNotice.jsx'
import Problems from '../components/Problems.jsx'
import Reading from '../components/Reading.jsx'
import UploadButton from '../components/UploadButton.jsx'
import { addSample, library, reindex, removeDocument } from '../library.js'
import { useStore } from '../store.js'
import { count, fileType, formatBytes } from '../utils.js'

const dateFormat = new Intl.DateTimeFormat('en', { day: 'numeric', month: 'short', year: 'numeric' })
const formatDate = (value) => dateFormat.format(new Date(value)).replaceAll(' ', '\u00a0') // stays on one line

function DocumentRow({ doc }) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const processing = doc.status === 'processing'
  const outdated = doc.status === 'ready' && !doc.searchable

  async function run(action) {
    setBusy(true)
    await action(doc)
    setBusy(false)
    setAsking(false)
  }

  return (
    <li className="document">
      <span className="file-type">{fileType(doc.filename)}</span>
      <div className="document-text">
        <h2>{processing ? <Reading doc={doc} /> : doc.filename}</h2>
        {processing && (
          <p role="progressbar" aria-label={`Reading ${doc.filename}`} aria-valuenow={doc.progress}>
            Reading, {doc.progress}% done
          </p>
        )}
        {doc.status === 'ready' && (
          <p>
            {doc.page_count ? `${count(doc.page_count, 'page')}, ` : ''}
            {formatBytes(doc.size_bytes)}, added {formatDate(doc.created_at)}
          </p>
        )}
        {outdated && (
          <p className="warning">This file was read by another AI model ({doc.embed_model}). Read it again to search it.</p>
        )}
        {doc.status === 'failed' && <p className="warning">{doc.error}</p>}
      </div>
      {asking ? (
        <Confirm
          question="Delete this file?"
          busy={busy}
          onYes={() => run(removeDocument)}
          onNo={() => setAsking(false)}
        />
      ) : (
        <div className="document-actions">
          {(outdated || doc.status === 'failed') && (
            <button className="button quiet" onClick={() => run(reindex)} disabled={busy}>
              <RotateCw aria-hidden="true" /> {outdated ? 'Read again' : 'Try again'}
            </button>
          )}
          <button className="icon-button" onClick={() => setAsking(true)} aria-label={`Delete ${doc.filename}`}>
            <Trash2 />
          </button>
        </div>
      )}
    </li>
  )
}

export default function Documents() {
  const { documents, samples, stats, uploading } = useStore(library)
  const [adding, setAdding] = useState(null)
  if (!documents) return <p className="loading">Loading</p>
  const unused = samples.filter((sample) => !documents.some((doc) => doc.filename === sample.filename))

  return (
    <div className="page">
      <header className="page-head">
        <h1>Documents</h1>
        <UploadButton>Upload</UploadButton>
      </header>
      <p className="hint">
        PDF and TXT files up to {stats?.max_upload_mb ?? 20} MB. You can also drop them into this window.
      </p>
      <Problems />
      {documents.length + uploading.length === 0 && (
        <div className="empty">
          <FileText aria-hidden="true" />
          <p>No documents yet. Upload one, or add a sample below.</p>
        </div>
      )}
      <ul className="document-list">
        {uploading.map((name, index) => (
          <li className="document" key={`${name}-${index}`}>
            <span className="file-type">{fileType(name)}</span>
            <div className="document-text">
              <h2>{name}</h2>
              <p>{index === 0 ? 'Uploading' : 'Waiting'}</p>
            </div>
          </li>
        ))}
        {documents.map((doc) => (
          <DocumentRow key={doc.id} doc={doc} />
        ))}
      </ul>
      {unused.length > 0 && (
        <section aria-labelledby="unused-title">
          <h2 id="unused-title">Samples to try</h2>
          <ul className="document-list">
            {unused.map((sample) => (
              <li className="document" key={sample.id}>
                <span className="file-type">{fileType(sample.filename)}</span>
                <div className="document-text">
                  <h3>{sample.title}</h3>
                  <p>{sample.description}</p>
                </div>
                <div className="document-actions">
                  <button
                    className="button quiet"
                    disabled={adding !== null}
                    onClick={async () => {
                      setAdding(sample.id)
                      await addSample(sample)
                      setAdding(null)
                    }}
                  >
                    Add
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      <DemoNotice />
    </div>
  )
}
