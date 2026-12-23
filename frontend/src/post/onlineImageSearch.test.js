import { describe, expect, it, vi } from 'vitest'
import { openSearchTarget } from './onlineImageSearch.js'

describe('online image search helpers', () => {
  it('opens a named target before preparing an upload', () => {
    const target = { document: { title: '', body: { textContent: '' } } }
    const openWindow = vi.fn(() => target)
    const result = openSearchTarget('google', openWindow)
    expect(openWindow).toHaveBeenCalledWith('', result.targetName)
    expect(target.document.body.textContent).toBe('Preparing image search...')
  })
})
