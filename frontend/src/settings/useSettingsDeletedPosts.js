// How long deleted posts keep their files on this server, and what a shorter time would remove.
import { computed, ref, watch } from 'vue'
import { api } from '../api'
import { formatBytes } from '../ui'

export const MOST_DAYS = 3650
const USUAL_DAYS = 30
const REST_MS = 400

export function useSettingsDeletedPosts() {
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  const saved = ref(null) // days, or null for good
  const removes = ref(false)
  const days = ref(USUAL_DAYS)
  const saving = ref(false)
  const status = ref(null)
  // What would go now: { state: 'loading' | 'ready' | 'failed', posts, bytes }, for the days it was asked about.
  const preview = ref(null)

  const wanted = computed(() => (removes.value ? Number(days.value) : null))
  const valid = computed(() => wanted.value === null || (Number.isInteger(wanted.value) && wanted.value >= 1 && wanted.value <= MOST_DAYS))
  const dirty = computed(() => state.value === 'ready' && wanted.value !== saved.value)
  const removesMore = computed(() => wanted.value !== null && (saved.value === null || wanted.value < saved.value))
  const canSave = computed(() => state.value === 'ready' && valid.value && (!removesMore.value || preview.value?.state === 'ready'))

  function adopt(answer) {
    saved.value = answer.days ?? null
    removes.value = saved.value !== null
    days.value = saved.value ?? USUAL_DAYS
  }

  async function load() {
    state.value = 'loading'
    try {
      adopt(await api.getDeletedPosts())
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  async function loadPreview() {
    const asked = wanted.value
    if (asked === null || !valid.value) return
    preview.value = { state: 'loading' }
    let found
    try {
      found = { state: 'ready', ...await api.previewDeletedPosts(asked) }
    } catch {
      found = { state: 'failed' }
    }
    if (wanted.value === asked) preview.value = found
  }

  let rest = null
  watch(wanted, () => {
    clearTimeout(rest)
    preview.value = null
    if (removesMore.value && valid.value) rest = setTimeout(loadPreview, REST_MS)
  })

  async function save() {
    if (!canSave.value || saving.value) return
    if (removesMore.value && !window.confirm(question())) return
    saving.value = true
    status.value = null
    try {
      adopt(await api.setDeletedPosts(wanted.value))
      status.value = { show: true, success: true, message: saved.value === null ? 'Saved. Deleted posts are kept.' : 'Saved. The files go within the hour.' }
    } catch (error) {
      status.value = { show: true, success: false, message: `Could not save: ${error.message}` }
    } finally {
      saving.value = false
    }
  }

  function question() {
    const { posts, bytes } = preview.value
    const now = posts
      ? `This removes ${counted(posts)} (${formatBytes(bytes)}) within the hour, of every account here`
      : 'Nothing is removed yet'
    return `${now}, and from then on every deleted post after ${inDays(wanted.value)}. None of them can be brought back.\n\nRemove deleted posts for good?`
  }

  return { state, removes, days, wanted, valid, dirty, removesMore, canSave, saving, status, preview, load, loadPreview, save }
}

export const counted = (posts) => `${posts} deleted ${posts === 1 ? 'post' : 'posts'}`
export const inDays = (days) => (days === 1 ? 'one day' : `${days} days`)
