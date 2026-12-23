// A link such as /settings#booru-list opens that section and brings it into view.
import { nextTick, onBeforeUnmount, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'

// What loads into the sections above pushes it away again for this long, or until somebody moves the page.
const SETTLING_MS = 4000
const MOVES = ['wheel', 'touchstart', 'pointerdown', 'keydown']

// `found` is called when the link names a section that is here; `content` is the element that grows;
// `later` changes when a section came that was not there at first.
export function useSectionLink({ showSection, found, content, later }) {
  const route = useRoute()
  let letGo = () => {}
  let missing = false

  async function follow() {
    letGo()
    const id = route.hash.slice(1)
    if (!showSection(id)) return
    found()
    await nextTick()
    const section = content.value?.querySelector(`#section-${id}`)
    missing = !section
    if (section) keepInView(section)
  }

  function keepInView(section) {
    const show = () => section.scrollIntoView()
    const observer = new ResizeObserver(show)
    const timer = setTimeout(() => letGo(), SETTLING_MS)
    letGo = () => {
      letGo = () => {}
      observer.disconnect()
      clearTimeout(timer)
      MOVES.forEach((move) => window.removeEventListener(move, letGoNow))
    }
    const letGoNow = () => letGo()
    MOVES.forEach((move) => window.addEventListener(move, letGoNow, { passive: true }))
    show()
    observer.observe(content.value)
  }

  onMounted(follow)
  watch(() => route.hash, follow)
  watch(later, () => { if (missing) follow() })
  onBeforeUnmount(() => letGo())
}
