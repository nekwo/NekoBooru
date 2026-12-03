const CURSOR_GAP = 16
const EDGE = 8
const MAX_WIDTH = 560
const MAX_HEIGHT = 720
// With less room than this above the cursor, the preview opens below it when
// there is more room there.
const MIN_HEIGHT_ABOVE = 260

/** Fixed-position box for a hover preview: above the cursor, inside the viewport. */
export function placePreview({ x, y, ratio, viewportWidth, viewportHeight }) {
  const above = y - CURSOR_GAP - EDGE
  const below = viewportHeight - y - CURSOR_GAP - EDGE
  const openBelow = above < MIN_HEIGHT_ABOVE && below > above
  const maxHeight = Math.max(0, Math.min(MAX_HEIGHT, openBelow ? below : above))
  const maxWidth = Math.min(MAX_WIDTH, viewportWidth - EDGE * 2)
  const width = Math.min(maxWidth, maxHeight * ratio)
  const height = width / ratio
  return {
    left: Math.min(Math.max(EDGE, x - width / 2), viewportWidth - EDGE - width),
    top: openBelow ? y + CURSOR_GAP : y - CURSOR_GAP - height,
    width,
    height,
  }
}
