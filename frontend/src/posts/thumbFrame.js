// How a grid thumbnail is sized: the card takes the post's own aspect ratio
// and fits inside a square the width of its column, like a booru's post list.

// Past these the card would be too thin for its badges and checkbox; the image
// is letterboxed inside the clamped card instead.
const MIN_RATIO = 0.45
const MAX_RATIO = 2.2

/** Width / height, or null when either is missing. */
export function mediaRatio(width, height) {
  return width > 0 && height > 0 ? width / height : null
}

/** Inline style for a grid card showing media of this ratio (null: square). */
export function thumbFrameStyle(ratio) {
  const shown = Math.min(MAX_RATIO, Math.max(MIN_RATIO, ratio || 1))
  return {
    aspectRatio: String(Number(shown.toFixed(4))),
    width: `${Number((Math.min(1, shown) * 100).toFixed(2))}%`,
  }
}
