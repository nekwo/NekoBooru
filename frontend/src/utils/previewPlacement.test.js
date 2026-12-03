import { describe, expect, it } from 'vitest'
import { placePreview } from './previewPlacement.js'

const viewport = { viewportWidth: 1200, viewportHeight: 900 }

describe('placePreview', () => {
  it('opens above the cursor, centred on it', () => {
    const box = placePreview({ x: 600, y: 800, ratio: 1, ...viewport })
    expect(box).toEqual({ left: 320, top: 224, width: 560, height: 560 })
  })

  it('shrinks to the room above and keeps the ratio', () => {
    const box = placePreview({ x: 600, y: 624, ratio: 0.5, ...viewport })
    expect(box).toEqual({ left: 450, top: 8, width: 300, height: 600 })
  })

  it('stays inside the side edges', () => {
    expect(placePreview({ x: 5, y: 800, ratio: 1, ...viewport }).left).toBe(8)
    expect(placePreview({ x: 1195, y: 800, ratio: 1, ...viewport }).left).toBe(632)
  })

  it('opens below when the top would squeeze it', () => {
    expect(placePreview({ x: 600, y: 100, ratio: 1, ...viewport }).top).toBe(116)
    // A tall image is squeezed at a height where a wide one still fits above.
    expect(placePreview({ x: 600, y: 400, ratio: 0.5, ...viewport })).toMatchObject({ top: 416, height: 476 })
    expect(placePreview({ x: 600, y: 400, ratio: 2, ...viewport })).toMatchObject({ top: 104, height: 280 })
  })

  it('stays above when there is even less room below', () => {
    expect(placePreview({ x: 600, y: 500, ratio: 0.5, ...viewport })).toMatchObject({ top: 8, height: 476 })
  })
})
