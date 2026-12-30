import { api } from './api.js'
import { isSearchable, library, untilReady } from './library.js'
import { createStore, randomId, storage } from './store.js'

/** Conversations are kept in this browser only. In the public demo nobody else can read them,
 *  and the server has nothing to protect.
 *
 *  chat: { id, title, documentIds, turns }
 *  turn: { id, question, status, stage, answer, sources }
 *  status: working | answered | not_found | no_documents | stopped | error */
const KEY = 'chats'
const MAX_CHATS = 50
const MAX_HISTORY = 3

function load() {
  const saved = storage.read(KEY, [])
  const list = Array.isArray(saved) ? saved.filter((chat) => Array.isArray(chat?.turns)) : []
  return list.map((chat) => ({
    ...chat,
    // The page was closed while an answer was being written.
    turns: chat.turns.map((turn) => (turn.status === 'working' ? { ...turn, status: 'stopped' } : turn)),
  }))
}

export const chats = createStore({ list: load() })
const running = new Map() // chat id -> AbortController

// Another tab has saved its conversations. Take them over, so that the tabs don't overwrite each
// other, but keep the ones this tab is writing at the moment.
window.addEventListener('storage', ({ key }) => {
  if (key !== KEY) return
  const isRunning = (chat) => running.has(chat.id)
  chats.set(({ list }) => ({ list: [...list.filter(isRunning), ...load().filter((chat) => !isRunning(chat))] }))
})

function save() {
  let list = chats.get().list.slice(0, MAX_CHATS)
  while (!storage.write(KEY, list) && list.length > 1) list = list.slice(0, -1) // full: drop the oldest
}

function updateChat(id, change) {
  chats.set(({ list }) => ({ list: list.map((chat) => (chat.id === id ? { ...chat, ...change(chat) } : chat)) }))
}

function updateTurn(chatId, turnId, change) {
  updateChat(chatId, ({ turns }) => ({
    turns: turns.map((turn) => (turn.id === turnId ? { ...turn, ...change(turn) } : turn)),
  }))
}

/** Starts a conversation and returns its id. The answer arrives in the background. */
export function startChat(question, documentIds = null) {
  const chat = { id: randomId(), title: question, documentIds, turns: [] }
  chats.set(({ list }) => ({ list: [chat, ...list] }))
  ask(chat.id, question)
  return chat.id
}

export function removeChat(id) {
  stop(id)
  chats.set(({ list }) => ({ list: list.filter((chat) => chat.id !== id) }))
  save()
}

export function removeAllChats() {
  running.forEach((controller) => controller.abort())
  chats.set({ list: [] })
  save()
}

export function limitToDocuments(id, documentIds) {
  updateChat(id, () => ({ documentIds }))
  save()
}

/** The documents to search, or null for all. A document can be deleted after a conversation was limited to it. */
function scopeOf({ documentIds }) {
  const { documents } = library.get()
  const usable = documentIds?.filter((id) => !documents || documents.some((doc) => doc.id === id && isSearchable(doc)))
  return usable?.length ? usable : null
}

export function stop(id) {
  running.get(id)?.abort()
}

export function retry(id) {
  const turn = chats.get().list.find((chat) => chat.id === id)?.turns.at(-1)
  if (!turn || turn.status === 'working') return
  updateChat(id, ({ turns }) => ({ turns: turns.slice(0, -1) }))
  ask(id, turn.question)
}

export async function ask(id, question) {
  const chat = chats.get().list.find((item) => item.id === id)
  if (!chat || running.has(id)) return
  const history = chat.turns
    .filter((turn) => turn.status === 'answered')
    .slice(-MAX_HISTORY)
    .map((turn) => ({ question: turn.question, answer: turn.answer.slice(0, 8000) }))
  const turn = { id: randomId(), question, status: 'working', stage: null, answer: '', sources: [] }
  updateChat(id, ({ turns }) => ({ turns: [...turns, turn] }))
  save()

  const controller = new AbortController()
  running.set(id, controller)
  const update = (change) => updateTurn(id, turn.id, change)
  try {
    await untilReady((stage) => update(() => ({ stage })), controller.signal)
    const request = { question, history, document_ids: scopeOf(chat) }
    for await (const event of api.ask(request, controller.signal)) {
      if (event.type === 'status') update(() => ({ stage: event }))
      if (event.type === 'source') update(({ sources }) => ({ sources: [...sources, event] }))
      if (event.type === 'delta') update(({ answer }) => ({ answer: answer + event.text }))
      if (event.type === 'done') update(() => ({ status: event.status, answer: event.answer, sources: event.sources }))
    }
  } catch (error) {
    if (controller.signal.aborted) update(() => ({ status: 'stopped' }))
    else update(() => ({ status: 'error', answer: error.message, sources: [] }))
  } finally {
    running.delete(id)
    update(() => ({ stage: null }))
    save()
  }
}
