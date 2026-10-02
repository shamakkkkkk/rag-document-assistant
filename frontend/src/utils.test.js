import { describe, expect, it } from 'vitest'
import { formatBytes, PROVIDER_LABELS } from './utils.js'

describe('utils', () => {
  it('formats bytes', () => {
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(2048)).toBe('2.0 KB')
    expect(formatBytes(3 * 1024 * 1024)).toBe('3.0 MB')
  })

  it('has labels for both providers', () => {
    expect(PROVIDER_LABELS.local).toBe('Local AI')
    expect(PROVIDER_LABELS.openai).toBe('OpenAI')
  })
})
