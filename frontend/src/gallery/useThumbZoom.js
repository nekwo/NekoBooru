import { computed, ref } from 'vue'

const ZOOM_KEY = 'nekobooru-thumb-zoom'
const DEFAULT = 100
const STEP = 10
const MIN = 60
// Stored thumbnails are 300px on their long side; past this they look soft.
const MAX = 180

// The nearest step, or the default when the value is missing or not a number.
function toLevel(percent) {
  if (!percent) return DEFAULT
  return Math.min(MAX, Math.max(MIN, Math.round(percent / STEP) * STEP))
}

// Phones lay out by column count: 5 at the smallest, 3 at 100%, 1 at the largest.
function phoneColumns(percent) {
  const range = percent < DEFAULT ? DEFAULT - MIN : MAX - DEFAULT
  return Math.round(3 - (2 * (percent - DEFAULT)) / range)
}

function loadPercent() {
  try {
    return toLevel(Number(localStorage.getItem(ZOOM_KEY)) * 100)
  } catch {
    return DEFAULT
  }
}

// The home grid's thumbnail size, remembered per browser. `gridStyle` goes on
// an ancestor of the grids, which read the variables in their column rules.
export function useThumbZoom() {
  const percent = ref(loadPercent())

  function setPercent(value) {
    percent.value = toLevel(value)
    try {
      localStorage.setItem(ZOOM_KEY, String(percent.value / 100))
    } catch {
      // localStorage unavailable (private mode, blocked storage)
    }
  }

  return {
    percent,
    canZoomIn: computed(() => percent.value < MAX),
    canZoomOut: computed(() => percent.value > MIN),
    zoomIn: () => setPercent(percent.value + STEP),
    zoomOut: () => setPercent(percent.value - STEP),
    resetZoom: () => setPercent(DEFAULT),
    // Nothing at the default level: the grids' own fallbacks apply.
    gridStyle: computed(() => (percent.value === DEFAULT ? undefined : {
      '--thumb-scale': String(percent.value / 100),
      '--thumb-phone-columns': String(phoneColumns(percent.value)),
    })),
  }
}
