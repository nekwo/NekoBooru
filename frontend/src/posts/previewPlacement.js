const CURSOR_GAP = 16
const EDGE = 8
const MAX_WIDTH = 560
const MAX_HEIGHT = 720
// When the room above would shrink the preview below this share of its full
// size, it opens under the cursor instead, if there is more room there.
const MIN_SHARE_ABOVE = 0.75

/** Fixed-position box for a hover preview: above the cursor, inside the viewport. */
export function placePreview({ x, y, ratio, viewportWidth, viewportHeight }) {
  const above = y - CURSOR_GAP - EDGE
  const below = viewportHeight - y - CURSOR_GAP - EDGE
  const maxWidth = Math.min(MAX_WIDTH, viewportWidth - EDGE * 2)
  const fullHeight = Math.min(MAX_HEIGHT, maxWidth / ratio)
  const openBelow = above < fullHeight * MIN_SHARE_ABOVE && below > above
  const maxHeight = Math.max(0, Math.min(fullHeight, openBelow ? below : above))
  const width = maxHeight * ratio
  return {
    left: Math.min(Math.max(EDGE, x - width / 2), viewportWidth - EDGE - width),
    top: openBelow ? y + CURSOR_GAP : y - CURSOR_GAP - maxHeight,
    width,
    height: maxHeight,
  }
}
