const LABELS = { processing: 'Processing', ready: 'Ready', failed: 'Failed' }

export default function StatusBadge({ status }) {
  return (
    <span className={`badge badge-${status}`}>
      {status === 'processing' && <span className="spinner" aria-hidden="true" />}
      {LABELS[status] || status}
    </span>
  )
}
