export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export const count = (number, noun) => `${number.toLocaleString('en')} ${noun}${number === 1 ? '' : 's'}`

export const fileType = (filename) => filename.split('.').pop().toUpperCase()

/** Splits a passage into plain and highlighted pieces. quotes: sorted [start, end] pairs. The server
 *  counts in Unicode characters and JavaScript in UTF-16 units, which differ for emoji. */
export function splitQuotes(text, quotes) {
  const characters = Array.from(text)
  const pieces = []
  let position = 0
  const add = (end, quote) => {
    const part = characters.slice(position, end).join('')
    const previous = pieces.at(-1)
    // Neighbouring sentences are marked in one stroke, including the space between them.
    if (previous?.quote && (quote || !part.trim())) previous.text += part
    else if (part) pieces.push({ text: part, quote })
    position = end
  }
  for (const [start, end] of quotes) {
    add(start, false)
    add(end, true)
  }
  add(characters.length, false)
  return pieces
}

/** The part of a long passage around its highlighted sentences. Returns null if it is short enough. */
export function excerpt(text, quotes, margin = 160) {
  const characters = Array.from(text)
  if (!quotes.length) return null
  const wordStart = (index) => {
    while (index > 0 && !/\s/.test(characters[index - 1])) index--
    return index
  }
  const start = wordStart(Math.max(0, quotes[0][0] - margin))
  const end = wordStart(Math.min(characters.length, quotes.at(-1)[1] + margin))
  if (characters.length - (end - start) < 200) return null // hiding a line or two isn't worth a button
  return {
    text: characters.slice(start, end).join('').trimEnd(),
    quotes: quotes.map(([from, to]) => [from - start, to - start]),
    before: start > 0,
    after: end < characters.length,
  }
}
