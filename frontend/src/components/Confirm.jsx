/** Replaces a delete button after the first click. */
export default function Confirm({ question, busy, onYes, onNo }) {
  return (
    <div className="confirm" role="group" aria-label={question}>
      <span>{question}</span>
      <button className="button danger" onClick={onYes} disabled={busy}>
        Delete
      </button>
      <button className="button quiet" onClick={onNo} disabled={busy} autoFocus>
        Keep
      </button>
    </div>
  )
}
