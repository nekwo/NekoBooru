import { describe, expect, it } from 'vitest'
import { decodeEntities } from './htmlEntities.js'

describe('decodeEntities', () => {
  it('decodes the named, decimal and hex entities the dapi JSON uses', () => {
    expect(decodeEntities('a?x=1&amp;y=&#x32;&#039;&bogus;')).toBe("a?x=1&y=2'&bogus;")
    expect(decodeEntities('&gt;_&lt; &quot;hi&quot; &APOS;')).toBe('>_< "hi" \'')
    expect(decodeEntities('a&nbsp;b')).toBe('a b')
  })

  it('leaves out-of-range code points and non-strings alone', () => {
    expect(decodeEntities('&#0; &#x110000;')).toBe('&#0; &#x110000;')
    expect(decodeEntities(null)).toBe('')
    expect(decodeEntities(42)).toBe('42')
  })
})
