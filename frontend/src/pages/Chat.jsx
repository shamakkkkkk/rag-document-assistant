import { Check, Copy, Quote, RotateCw, SearchX, TriangleAlert } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ask, limitToDocuments, retry, stop } from '../chats.js'
import Answer, { sourceName } from '../components/Answer.jsx'
import Composer from '../components/Composer.jsx'
import Evidence from '../components/Evidence.jsx'
import { library } from '../library.js'
import { Link } from '../router.jsx'
import { useStore } from '../store.js'
import { count } from '../utils.js'

function stageText(stage) {
  if (stage?.stage === 'starting') return stage.message
  if (stage?.stage === 'indexing') return `Reading ${stage.filename}, ${stage.progress}% done`
  if (stage?.stage === 'searching') return `Searching ${count(stage.documents, 'document')}`
  if (stage?.stage === 'reading') return `Reading ${count(stage.passages, 'passage')}`
  return 'Sending the question'
}

/** Without a graphics chip the local model needs its time. Nobody should think that the app hangs. */
function SlowHint() {
  const { stats } = useStore(library)
  const [late, setLate] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setLate(true), 10_000)
    return () => clearTimeout(timer)
  }, [])
  if (!late || stats?.provider !== 'local') return null
  return (
    <p className="hint">The AI runs on this computer, so an answer can take a minute or two. Later ones are faster.</p>
  )
}

function CopyButton({ turn }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    const cited = turn.sources.filter((source) => source.number)
    const list = cited.map((source) => `[${source.number}] ${sourceName(source)}`)
    await navigator.clipboard.writeText([turn.answer, list.join('\n')].filter(Boolean).join('\n\n'))
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  if (!navigator.clipboard) return null // only on https and localhost
  return (
    <button className="text-button" onClick={() => copy().catch(() => {})}>
      {copied ? <Check /> : <Copy />} {copied ? 'Copied' : 'Copy'}
    </button>
  )
}

function Notice({ icon: Icon, children, tone = '' }) {
  return (
    <div className={`notice ${tone}`}>
      <Icon aria-hidden="true" />
      <div>{children}</div>
    </div>
  )
}

function Turn({ turn, last, active, onSelect, onShowSources, onRetry }) {
  const { status, answer, sources } = turn
  const working = status === 'working'
  const text = ['working', 'answered', 'stopped'].includes(status) && answer
  return (
    <article className="turn" aria-busy={working}>
      <h2>{turn.question}</h2>
      {working && !answer && <p className="stage">{stageText(turn.stage)}</p>}
      {working && !answer && turn.stage?.stage === 'reading' && <SlowHint />}
      {text && <Answer text={answer} sources={sources} active={active} onSelect={onSelect} writing={working} />}
      {status === 'stopped' && <p className="hint">Stopped.</p>}
      {status === 'not_found' && <Notice icon={SearchX}>{answer}</Notice>}
      {status === 'no_documents' && (
        <Notice icon={SearchX}>
          {answer} <Link to="/documents">Go to Documents</Link>
        </Notice>
      )}
      {status === 'error' && (
        <Notice icon={TriangleAlert} tone="danger">
          {answer}
        </Notice>
      )}
      {!working && (
        <footer>
          {sources.length > 0 && (
            <button className="text-button show-sources" onClick={onShowSources}>
              <Quote /> {count(sources.length, 'source')}
            </button>
          )}
          {text && <CopyButton turn={turn} />}
          {last && (
            <button className="text-button" onClick={onRetry}>
              <RotateCw /> Ask again
            </button>
          )}
        </footer>
      )}
    </article>
  )
}

/** Keeps the newest text in view, unless the reader has scrolled up. */
function useFollow(content) {
  const following = useRef(true)
  useEffect(() => {
    const onScroll = () => {
      const { scrollHeight } = document.documentElement
      following.current = window.innerHeight + window.scrollY > scrollHeight - 100
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  useEffect(() => {
    if (following.current) window.scrollTo({ top: document.documentElement.scrollHeight })
  }, [content])
  return useCallback(() => {
    following.current = true
  }, [])
}

export default function Chat({ chat }) {
  const [selected, setSelected] = useState({ turn: null, source: null }) // turn: null = the newest one
  const [sheetOpen, setSheetOpen] = useState(false)
  const follow = useFollow(chat?.turns)
  const closeSheet = useCallback(() => setSheetOpen(false), [])

  if (!chat) {
    return (
      <div className="page">
        <h1>This conversation isn’t here</h1>
        <p>
          Conversations are stored in the browser they were started in. <Link to="/">Ask a new question</Link>
        </p>
      </div>
    )
  }

  const newest = chat.turns.at(-1)
  const shown = chat.turns.find((turn) => turn.id === selected.turn) ?? newest
  const show = (turn, source) => {
    setSelected({ turn: turn.id, source })
    setSheetOpen(true)
  }

  return (
    <div className="chat">
      <div className="conversation">
        <h1 className="visually-hidden">Conversation</h1>
        <div className="turns" aria-live="polite">
          {chat.turns.map((turn) => (
            <Turn
              key={turn.id}
              turn={turn}
              last={turn === newest}
              active={turn === shown ? selected.source : null}
              onSelect={(source) => show(turn, source)}
              onShowSources={() => show(turn, null)}
              onRetry={() => {
                setSelected({ turn: null, source: null })
                follow()
                retry(chat.id)
              }}
            />
          ))}
        </div>
        <div className="reply">
          <Composer
            onAsk={(question) => {
              setSelected({ turn: null, source: null })
              follow()
              ask(chat.id, question)
            }}
            onStop={() => stop(chat.id)}
            busy={newest?.status === 'working'}
            documentIds={chat.documentIds}
            onLimit={(documentIds) => limitToDocuments(chat.id, documentIds)}
            placeholder="Ask a follow-up question"
            autoFocus
          />
        </div>
      </div>
      <Evidence
        key={shown?.id}
        turn={shown}
        active={selected.source}
        onSelect={(source) => setSelected({ turn: shown.id, source })}
        open={sheetOpen}
        onClose={closeSheet}
      />
    </div>
  )
}
