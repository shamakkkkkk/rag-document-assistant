import { library } from '../library.js'
import { useStore } from '../store.js'

export default function DemoNotice() {
  const { stats } = useStore(library)
  if (!stats?.demo) return null
  return (
    <p className="hint">
      This is a public demo. Other visitors can’t see your files, and they are deleted after {stats.demo_keep_days}{' '}
      days. {stats.provider_name} processes the text, so please don’t upload anything confidential.
    </p>
  )
}
