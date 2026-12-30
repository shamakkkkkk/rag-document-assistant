import { api } from './api.js'
import { createStore } from './store.js'

/** The user's documents, the files being uploaded and what the server can do right now. */
export const library = createStore({
  documents: null, // null = not loaded yet
  samples: [],
  stats: null,
  uploading: [], // names of files that are being sent and read
  problems: [], // { id, name, message }, stay until the user closes them
  offline: '',
})

/** The active AI model has read this document. */
export const isSearchable = (doc) => doc.status === 'ready' && doc.searchable

const POLL_MS = 1500
let timer = null
let newest = 0
let problemId = 0
let warmedUp = false

export async function refresh() {
  clearTimeout(timer)
  const request = ++newest
  let update
  try {
    const [documents, stats] = await Promise.all([api.documents(), api.stats()])
    update = { documents, stats, offline: '' }
  } catch (error) {
    update = { offline: error.message }
  }
  if (request !== newest) return // a later request already knows more
  library.set(update)
  // Look again only while something is going on: an idle page must not keep the server awake.
  const { documents, stats, offline } = library.get()
  const reading = documents?.some((doc) => doc.status === 'processing')
  const starting = stats?.provider === 'local' && !stats.provider_ready
  if (reading || starting || offline) timer = setTimeout(refresh, offline ? 5000 : POLL_MS)
  if (!warmedUp && stats?.provider === 'local' && stats.provider_ready) {
    warmedUp = true
    api.warmUp().catch(() => {}) // only saves time, so a failure doesn't matter
  }
}

export async function loadLibrary() {
  api.samples().then((samples) => library.set({ samples }), () => {})
  await refresh()
}

function report(name, message) {
  library.set(({ problems }) => ({ problems: [...problems, { id: ++problemId, name, message }] }))
}

export function dismissProblem(id) {
  library.set(({ problems }) => ({ problems: problems.filter((problem) => problem.id !== id) }))
}

/** Runs an action for one document. A failure is shown to the user and never thrown. */
async function attempt(name, action) {
  try {
    return await action()
  } catch (error) {
    report(name, error.message)
    return null
  }
}

export async function uploadFiles(files) {
  const limit = library.get().stats?.max_upload_mb ?? 20
  library.set(({ uploading }) => ({ uploading: [...uploading, ...files.map((file) => file.name)] }))
  for (const file of files) {
    if (!/\.(pdf|txt)$/i.test(file.name)) report(file.name, 'Only PDF and TXT files can be read.')
    else if (file.size > limit * 1024 * 1024) report(file.name, `This file is larger than ${limit} MB.`)
    else await attempt(file.name, () => api.upload(file))
    library.set(({ uploading }) => ({ uploading: uploading.toSpliced(uploading.indexOf(file.name), 1) }))
    await refresh()
  }
}

export async function addSample(sample) {
  const added = await attempt(sample.title, () => api.addSample(sample.id))
  await refresh()
  return added
}

export async function reindex(doc) {
  await attempt(doc.filename, () => api.reindex(doc.id))
  await refresh()
}

export async function removeDocument(doc) {
  await attempt(doc.filename, () => api.deleteDocument(doc.id))
  await refresh()
}

/** What a question has to wait for: the local AI on its first start, or the first document. */
function obstacle({ documents, stats }) {
  if (stats?.provider === 'local' && !stats.provider_ready) return { stage: 'starting', message: stats.provider_message }
  if (documents?.some(isSearchable)) return null
  const reading = documents?.find((doc) => doc.status === 'processing')
  return reading ? { stage: 'indexing', filename: reading.filename, progress: reading.progress } : null
}

/** Resolves when questions can be answered. Until then it reports what it is waiting for. */
export function untilReady(onWait, signal) {
  return new Promise((resolve) => {
    const check = () => {
      const stage = signal.aborted ? null : obstacle(library.get())
      if (stage) {
        onWait(stage)
        return
      }
      stop()
      resolve()
    }
    const stop = library.subscribe(check)
    signal.addEventListener('abort', check, { once: true })
    check()
  })
}
