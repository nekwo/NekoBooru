import { computed, ref, watch } from 'vue'
import { mediaRatio, thumbFrameStyle } from '../utils/thumbFrame.js'

// The frame of one grid card. The post's stored size reserves the right space
// before the thumbnail loads; the loaded thumbnail then has the last word, for
// posts with no stored size and for videos stored with a rotation flag.
export function useThumbFrame(getPost) {
  const loadedRatio = ref(null)
  watch(() => getPost().thumbUrl, () => { loadedRatio.value = null })

  const ratio = computed(() => loadedRatio.value || mediaRatio(getPost().width, getPost().height))
  const frameStyle = computed(() => thumbFrameStyle(ratio.value))

  function onThumbLoad(e) {
    const natural = mediaRatio(e.target.naturalWidth, e.target.naturalHeight)
    if (!natural) return
    // Thumbnails round to whole pixels; don't nudge the layout for that.
    const stored = mediaRatio(getPost().width, getPost().height)
    if (!stored || Math.abs(natural / stored - 1) > 0.05) loadedRatio.value = natural
  }

  return { ratio, frameStyle, onThumbLoad }
}
