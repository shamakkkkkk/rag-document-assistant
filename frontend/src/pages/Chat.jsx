import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'

function Sources({ sources }) {
  if (!sources.length) return null
  return (
    <div className="sources">
      <span className="sources-title">Sources</span>
      {sources.map((s, i) => (
        <details key={i} className="source" open={i === 0}>
          <summary>
            <span className="source-name">{s.filename}</span>
            {s.page ? <span className="muted">page {s.page}</span> : null}
          </summary>
          <blockquote>{s.text}</blockquote>
        </details>
      ))}
    </div>
  )
}

export default function Chat({ go }) {
  const [messages, setMessages] = useState([])
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  async function ask(e) {
    e.preventDefault()
    const text = question.trim()
    if (!text || loading) return
    setMessages((m) => [...m, { role: 'user', text }])
    setQuestion('')
    setLoading(true)
    try {
      const res = await api.chat(text)
      setMessages((m) => [...m, { role: 'assistant', ...res }])
    } catch (err) {
      setMessages((m) => [...m, { role: 'assistant', status: 'error', answer: err.message, sources: [] }])
    } finally {
      setLoading(false)
    }
  }

  function onKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) ask(e)
  }

  return (
    <div className="chat">
      <h1>Chat</h1>
      <div className="thread" aria-live="polite">
        {messages.length === 0 && (
          <div className="empty">
            <strong>Ask about your documents</strong>
            <p className="muted">Answers use only your uploaded files, and the source passages are shown below each answer.</p>
          </div>
        )}
        {messages.map((m, i) =>
          m.role === 'user' ? (
            <div key={i} className="msg msg-user">{m.text}</div>
          ) : (
            <div key={i} className={`msg msg-bot msg-${m.status}`}>
              {m.status === 'answered' && (
                <>
                  <p className="answer-text">{m.answer}</p>
                  <Sources sources={m.sources} />
                </>
              )}
              {m.status === 'not_found' && (
                <>
                  <strong>Not found in your documents</strong>
                  <p>{m.answer}</p>
                </>
              )}
              {m.status === 'no_documents' && (
                <>
                  <p>{m.answer}</p>
                  <button className="btn" onClick={() => go('documents')}>Go to Documents</button>
                </>
              )}
              {m.status === 'error' && (
                <>
                  <strong>Something went wrong</strong>
                  <p>{m.answer}</p>
                  <button className="btn" onClick={() => go('settings')}>Check settings</button>
                </>
              )}
            </div>
          ),
        )}
        {loading && <div className="msg msg-bot"><span className="spinner" aria-hidden="true" /> Searching your documents…</div>}
        <div ref={endRef} />
      </div>

      <form className="composer" onSubmit={ask}>
        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask a question about your documents"
          rows={2}
          maxLength={2000}
          aria-label="Question"
        />
        <button className="btn btn-primary" type="submit" disabled={loading || !question.trim()}>Ask</button>
      </form>
      <p className="muted small">Each question is answered on its own; the conversation isn't saved after you leave this page.</p>
    </div>
  )
}
