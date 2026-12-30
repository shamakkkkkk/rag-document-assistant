import { expect, test } from 'vitest'
import { count, excerpt, fileType, formatBytes, splitQuotes } from './utils.js'

const show = (pieces) => pieces.map(({ text, quote }) => (quote ? `<${text}>` : text)).join('')

test('marks the quoted sentences', () => {
  expect(show(splitQuotes('One. Two. Three.', [[5, 9]]))).toBe('One. <Two.> Three.')
  expect(show(splitQuotes('One. Two.', [[0, 4]]))).toBe('<One.> Two.')
  expect(show(splitQuotes('One.', []))).toBe('One.')
})

test('neighbouring sentences get one stroke', () => {
  const quotes = [
    [0, 4],
    [5, 9],
  ]
  expect(show(splitQuotes('One. Two. Three.', quotes))).toBe('<One. Two.> Three.')
})

test('positions count characters, not UTF-16 units', () => {
  expect(show(splitQuotes('😀😀 Paris is big.', [[3, 16]]))).toBe('😀😀 <Paris is big.>')
})

test('a long passage is cut to the part around the quotes, at whole words', () => {
  const filler = 'lorem ipsum '.repeat(40)
  const text = `${filler}The answer. ${filler}`
  const short = excerpt(text, [[filler.length, filler.length + 11]])
  expect(short.before && short.after).toBe(true)
  expect(short.text.length).toBeLessThan(400)
  expect(short.text).toMatch(/^(lorem|ipsum) /)
  expect(short.text).toMatch(/ (lorem|ipsum)$/)
  expect(splitQuotes(short.text, short.quotes).find((piece) => piece.quote).text).toBe('The answer.')
})

test('a short passage is shown completely', () => {
  expect(excerpt('Short. The answer.', [[7, 18]])).toBeNull()
  expect(excerpt('word '.repeat(300), [])).toBeNull()
})

test('formats sizes, numbers and file types', () => {
  expect([512, 2048, 5.5 * 1024 * 1024].map(formatBytes)).toEqual(['512 B', '2 KB', '5.5 MB'])
  expect([count(1, 'page'), count(0, 'page'), count(1200, 'page')]).toEqual(['1 page', '0 pages', '1,200 pages'])
  expect(fileType('annual.report.pdf')).toBe('PDF')
})
