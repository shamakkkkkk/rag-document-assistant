import { library } from '../library.js'
import { useStore } from '../store.js'

export default function DemoNotice() {
  const { stats } = useStore(library)
  if (!stats?.demo) return null
  return (
    <p className="hint">
      This is a public demo. Your files are visible only in this browser and are deleted after {stats.demo_keep_days}{' '}
      days. Their text is sent to {stats.provider_name}, so don’t upload anything private.
    </p>
  )
}
