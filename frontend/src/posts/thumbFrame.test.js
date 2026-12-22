import { describe, expect, it } from 'vitest'
import { mediaRatio, thumbFrameStyle } from './thumbFrame.js'

describe('thumbFrameStyle', () => {
  it('fits the media ratio inside the column square', () => {
    expect(thumbFrameStyle(mediaRatio(1600, 800))).toEqual({ aspectRatio: '2', width: '100%' })
    expect(thumbFrameStyle(mediaRatio(750, 1000))).toEqual({ aspectRatio: '0.75', width: '75%' })
  })

  it('is square without a size and clamps extreme strips', () => {
    expect(thumbFrameStyle(mediaRatio(null, 100))).toEqual({ aspectRatio: '1', width: '100%' })
    expect(thumbFrameStyle(mediaRatio(100, 5000))).toEqual({ aspectRatio: '0.45', width: '45%' })
    expect(thumbFrameStyle(mediaRatio(5000, 100))).toEqual({ aspectRatio: '2.2', width: '100%' })
  })
})
