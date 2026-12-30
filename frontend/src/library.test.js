import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { dismissProblem, library, refresh, uploadFiles } from './library.js'
import { doc, mockApi, stats } from './testing.js'

const file = (name, size = 10) => new File(['x'.repeat(size)], name)

beforeEach(() => library.set({ documents: [], samples: [], stats, uploading: [], problems: [], offline: '' }))
afterEach(() => vi.unstubAllGlobals())

test('one refused file does not stop the others, and its message stays', async () => {
  const requests = mockApi({
    'POST /documents': (form) =>
      form.get('file').name === 'empty.txt'
        ? Response.json({ detail: 'This file contains no text.' }, { status: 422 })
        : Response.json(doc(1, form.get('file').name), { status: 201 }),
    'GET /documents': [doc(1, 'a.txt')],
    'GET /stats': stats,
  })
  await uploadFiles([file('empty.txt'), file('a.txt'), file('photo.png'), file('b.pdf')])

  const sent = requests.filter(({ name }) => name === 'POST /documents').map(({ body }) => body.get('file').name)
  expect(sent).toEqual(['empty.txt', 'a.txt', 'b.pdf']) // the picture isn't even sent
  const { problems, uploading, documents } = library.get()
  expect(problems.map(({ name, message }) => [name, message])).toEqual([
    ['empty.txt', 'This file contains no text.'],
    ['photo.png', 'Only PDF and TXT files can be read.'],
  ])
  expect(uploading).toEqual([])
  expect(documents).toHaveLength(1)

  dismissProblem(problems[0].id)
  expect(library.get().problems.map(({ name }) => name)).toEqual(['photo.png'])
})

test('a file over the limit of the server is refused before the upload', async () => {
  library.set({ stats: { ...stats, max_upload_mb: 0.00001 } })
  const requests = mockApi({ 'GET /documents': [], 'GET /stats': stats })
  await uploadFiles([file('big.txt', 100)])
  expect(requests.some(({ name }) => name === 'POST /documents')).toBe(false)
  expect(library.get().problems[0].message).toMatch(/larger than/)
})

test('the local model is loaded once, ahead of the first question', async () => {
  let ready = false
  const requests = mockApi({
    'GET /documents': [],
    'GET /stats': () => ({ ...stats, provider: 'local', provider_ready: ready }),
    'POST /warm-up': () => new Response(null, { status: 204 }),
  })
  const warmUps = () => requests.filter(({ name }) => name === 'POST /warm-up')
  await refresh()
  expect(warmUps()).toHaveLength(0) // still being downloaded
  ready = true
  await refresh()
  await refresh()
  expect(warmUps()).toHaveLength(1)
})
