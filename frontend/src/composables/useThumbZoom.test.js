// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { useThumbZoom } from './useThumbZoom.js'

describe('useThumbZoom', () => {
  beforeEach(() => localStorage.clear())

  it('starts at 100% and leaves the grid rules alone', () => {
    const zoom = useThumbZoom()
    expect(zoom.percent.value).toBe(100)
    expect(zoom.gridStyle.value).toBeUndefined()
  })

  it('steps, stops at both ends and resets', () => {
    const zoom = useThumbZoom()
    zoom.zoomIn()
    expect(zoom.percent.value).toBe(110)
    for (let i = 0; i < 20; i += 1) zoom.zoomIn()
    expect(zoom.percent.value).toBe(180)
    expect(zoom.canZoomIn.value).toBe(false)
    expect(zoom.gridStyle.value).toEqual({ '--thumb-scale': '1.8', '--thumb-phone-columns': '1' })
    for (let i = 0; i < 20; i += 1) zoom.zoomOut()
    expect(zoom.percent.value).toBe(60)
    expect(zoom.gridStyle.value).toEqual({ '--thumb-scale': '0.6', '--thumb-phone-columns': '5' })
    expect(zoom.canZoomOut.value).toBe(false)
    zoom.resetZoom()
    expect(zoom.percent.value).toBe(100)
  })

  it('remembers the level and ignores a bad saved one', () => {
    useThumbZoom().zoomIn()
    expect(useThumbZoom().percent.value).toBe(110)
    // A level from before the 10% steps moves to the nearest one.
    localStorage.setItem('nekobooru-thumb-zoom', '1.35')
    expect(useThumbZoom().percent.value).toBe(140)
    localStorage.setItem('nekobooru-thumb-zoom', 'huge')
    expect(useThumbZoom().percent.value).toBe(100)
  })
})
