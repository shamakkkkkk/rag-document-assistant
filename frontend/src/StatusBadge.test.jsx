import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import StatusBadge from './components/StatusBadge.jsx'

describe('StatusBadge', () => {
  it('shows a readable label per status', () => {
    const { rerender } = render(<StatusBadge status="ready" />)
    expect(screen.getByText('Ready')).toBeTruthy()
    rerender(<StatusBadge status="failed" />)
    expect(screen.getByText('Failed')).toBeTruthy()
    rerender(<StatusBadge status="processing" />)
    expect(screen.getByText('Processing')).toBeTruthy()
  })
})
