import { X } from 'lucide-react'
import { Fragment, useEffect, useRef, useState } from 'react'
import { excerpt, splitQuotes } from '../utils.js'
import { markerClass } from './Answer.jsx'
import { useDrawer } from './useDrawer.js'

const WITHOUT_SOURCES = {
  working: 'The passages behind the answer appear here.',
  answered: 'This answer has no source.',
  not_found: 'No passage in your documents answers this question.',
}

/** Line breaks in a passage separate paragraphs and headings. */
function Paragraphs({ children }) {
  return children.split('\n').map((line, index) => (
    <Fragment key={index}>
      {index > 0 && <span className="paragraph-gap" />}
      {line}
    </Fragment>
  ))
}

function Passage({ source, active, onSelect }) {
  const [whole, setWhole] = useState(false)
  const card = useRef(null)
  const short = excerpt(source.text, source.quotes)
  const shown = short && !whole ? short : source

  useEffect(() => {
    // Not when the pointer is already on it: the card would move away from under it.
    if (active && !card.current.matches(':hover')) card.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [active])

  return (
    <li
      ref={card}
      id={source.number ? `source-${source.number}` : undefined}
      className={`passage ${source.number ? markerClass(source.number) : 'uncited'}${active ? ' active' : ''}`}
      onMouseEnter={() => source.number && onSelect(source.number)}
    >
      <header>
        {source.number && <span className="passage-number">{source.number}</span>}
        <span className="passage-file">{source.filename}</span>
        {source.page && <span className="passage-page">page {source.page}</span>}
      </header>
      <blockquote>
        {short?.before && !whole && '… '}
        {splitQuotes(shown.text, shown.quotes).map((piece, index) =>
          piece.quote ? (
            <mark key={index}>
              <Paragraphs>{piece.text}</Paragraphs>
            </mark>
          ) : (
            <Paragraphs key={index}>{piece.text}</Paragraphs>
          ),
        )}
        {short?.after && !whole && ' …'}
      </blockquote>
      {short && (
        <button className="text-button" onClick={() => setWhole(!whole)} aria-expanded={whole}>
          {whole ? 'Show less' : 'Show the whole passage'}
        </button>
      )}
    </li>
  )
}

/** The passages behind an answer. A column on wide screens, a sheet over the page on small ones. */
export default function Evidence({ turn, active, onSelect, open, onClose }) {
  const panel = useDrawer(open, onClose)
  const sources = turn?.sources ?? []
  const cited = sources.some((source) => source.number)
  return (
    <>
      {open && <div className="scrim evidence-scrim" onClick={onClose} />}
      <aside ref={panel} className={`evidence${open ? ' open' : ''}`} aria-label="Sources">
        <div className="evidence-head">
          <h2>{cited || !sources.length ? 'Sources' : 'Closest passages'}</h2>
          <button className="icon-button drawer-close" onClick={onClose} aria-label="Close sources">
            <X />
          </button>
        </div>
        {!sources.length && <p className="hint">{WITHOUT_SOURCES[turn?.status]}</p>}
        {sources.length > 0 && !cited && (
          <p className="hint">The answer doesn’t name its source. These are the passages the AI has read.</p>
        )}
        <ul>
          {sources.map((source, index) => (
            <Passage
              key={source.number ?? `uncited-${index}`}
              source={source}
              active={source.number !== null && source.number === active}
              onSelect={onSelect}
            />
          ))}
        </ul>
      </aside>
    </>
  )
}
