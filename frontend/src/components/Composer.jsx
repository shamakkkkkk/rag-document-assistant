import { ArrowUp, ChevronDown, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { isSearchable, library } from '../library.js'
import { useStore } from '../store.js'

/** The question field. `documentIds` limits the search, null means all documents. */
export default function Composer({ onAsk, onStop, busy, documentIds, onLimit, placeholder, autoFocus }) {
  const [text, setText] = useState('')
  const field = useRef(null)
  const { documents } = useStore(library)
  const choices = documents?.filter(isSearchable) ?? []

  // On touch screens focusing would open the keyboard and hide half of the page.
  useEffect(() => {
    if (autoFocus && window.matchMedia?.('(hover: hover)').matches) field.current?.focus({ preventScroll: true })
  }, [autoFocus])

  function submit(event) {
    event.preventDefault()
    const question = text.trim()
    if (!question || busy) return
    setText('')
    onAsk(question)
  }

  function onKeyDown(event) {
    // Enter also confirms a word in Japanese or Chinese input. Safari marks that only by the code 229.
    const composing = event.nativeEvent.isComposing || event.keyCode === 229
    if (event.key === 'Enter' && !event.shiftKey && !composing) submit(event)
  }

  return (
    <form className="composer" onSubmit={submit}>
      <div className="composer-text" data-text={text}>
        <textarea
          ref={field}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          rows={1}
          maxLength={2000}
          aria-label="Your question"
        />
      </div>
      <div className="composer-tools">
        {choices.length > 1 && (
          <label className="scope">
            <span className="visually-hidden">Search in</span>
            <select
              value={documentIds?.[0] ?? ''}
              onChange={(event) => onLimit(event.target.value ? [Number(event.target.value)] : null)}
            >
              <option value="">All documents</option>
              {choices.map((doc) => (
                <option key={doc.id} value={doc.id}>
                  {doc.filename}
                </option>
              ))}
            </select>
            <ChevronDown aria-hidden="true" />
          </label>
        )}
        {busy ? (
          <button type="button" className="send" onClick={onStop} aria-label="Stop the answer">
            <Square fill="currentColor" />
          </button>
        ) : (
          <button type="submit" className="send" disabled={!text.trim()} aria-label="Ask">
            <ArrowUp />
          </button>
        )}
      </div>
    </form>
  )
}
