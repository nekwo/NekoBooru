import { describe, expect, it } from 'vitest'
import { searchTerms } from './searchTerms.js'

describe('searchTerms', () => {
  it('keeps a bracketed qualifier with the name before it', () => {
    expect(searchTerms('thomas (aoakumasan)')).toEqual(['thomas_(aoakumasan)'])
    expect(searchTerms('solo -miyu (blue archive) blush')).toEqual(['solo', '-miyu_(blue_archive)', 'blush'])
    expect(searchTerms('saber (cosplay) (fate)')).toEqual(['saber_(cosplay)_(fate)'])
  })

  it('leaves other queries alone', () => {
    const queries = [
      'thomas_(aoakumasan) solo', 'solo (o)_(o)', 'blush (9)', 'rating:s (fate)',
      'a OR (fate)', 'solo (cat OR dog)', 'solo (cat', '>:( solo :)',
    ]
    for (const query of queries) expect(searchTerms(query).join(' ')).toBe(query)
    expect(searchTerms('')).toEqual([])
  })

  it('joins a group still being typed only for autocomplete', () => {
    expect(searchTerms('solo thomas (aoa', { typing: true })).toEqual(['solo', 'thomas_(aoa'])
    expect(searchTerms('solo miyu (blue arc', { typing: true })).toEqual(['solo', 'miyu_(blue_arc'])
  })
})
