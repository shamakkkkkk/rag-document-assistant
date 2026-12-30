import { useSyncExternalStore } from 'react'

/** A value outside of React that components can subscribe to. Uploads and answers live in stores,
 *  so they continue when the user opens another page. */
export function createStore(initial) {
  let state = initial
  const listeners = new Set()
  return {
    get: () => state,
    set(update) {
      state = { ...state, ...(typeof update === 'function' ? update(state) : update) }
      listeners.forEach((listener) => listener())
    },
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
  }
}

export const useStore = (store) => useSyncExternalStore(store.subscribe, store.get)

/** localStorage can be full, blocked or contain anything: never let that break the app. */
export const storage = {
  read(key, fallback) {
    try {
      return JSON.parse(localStorage.getItem(key)) ?? fallback
    } catch {
      return fallback
    }
  },
  write(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value))
      return true
    } catch {
      return false
    }
  },
}

export function randomId() {
  if (crypto.randomUUID) return crypto.randomUUID() // only on https and localhost
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('')
}
