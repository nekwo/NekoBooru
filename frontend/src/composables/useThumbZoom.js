import { computed, ref } from 'vue'

const ZOOM_KEY = 'nekobooru-thumb-zoom'
const DEFAULT_SCALE = 1
// Stored thumbnails are 300px on their long side, so the largest level stops
// where they would start to look soft. Phones lay out by column count instead.
const LEVELS = [
  { scale: 0.6, phoneColumns: 5 },
  { scale: 0.8, phoneColumns: 4 },
  { scale: DEFAULT_SCALE, phoneColumns: 3 },
  { scale: 1.35, phoneColumns: 2 },
  { scale: 1.8, phoneColumns: 1 },
]
const DEFAULT_INDEX = LEVELS.findIndex((level) => level.scale === DEFAULT_SCALE)

function loadIndex() {
  try {
    const saved = Number(localStorage.getItem(ZOOM_KEY))
    const index = LEVELS.findIndex((level) => level.scale === saved)
    return index < 0 ? DEFAULT_INDEX : index
  } catch {
    return DEFAULT_INDEX
  }
}

// The home grid's thumbnail size, remembered per browser. `gridStyle` goes on
// an ancestor of the grids, which read the variables in their column rules.
export function useThumbZoom() {
  const index = ref(loadIndex())

  function setIndex(value) {
    index.value = Math.min(LEVELS.length - 1, Math.max(0, value))
    try {
      localStorage.setItem(ZOOM_KEY, String(LEVELS[index.value].scale))
    } catch {
      // localStorage unavailable (private mode, blocked storage)
    }
  }

  return {
    percent: computed(() => Math.round(LEVELS[index.value].scale * 100)),
    canZoomIn: computed(() => index.value < LEVELS.length - 1),
    canZoomOut: computed(() => index.value > 0),
    zoomIn: () => setIndex(index.value + 1),
    zoomOut: () => setIndex(index.value - 1),
    resetZoom: () => setIndex(DEFAULT_INDEX),
    // Nothing at the default level: the grids' own fallbacks apply.
    gridStyle: computed(() => (index.value === DEFAULT_INDEX ? undefined : {
      '--thumb-scale': String(LEVELS[index.value].scale),
      '--thumb-phone-columns': String(LEVELS[index.value].phoneColumns),
    })),
  }
}
