// One public booru as its owner sets it up. `library`: 'mine', or 'server' for the
// server library's. What is let out starts empty, and nothing goes live before the
// owner has been shown the posts it opens.
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { publicBooruApi, publishingApi } from '../api'
import { useSavedCopy } from '../ui'

const PREVIEW_AFTER_MS = 500
const NAME = /^[a-z0-9-]{3,40}$/

const tagsOf = (text) => [...new Set(text.toLowerCase().split(/[\s,]+/).filter(Boolean))]

export function useSettingsPublicBooru(library) {
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  // As the server has it; null while there is none.
  const saved = ref(null)
  const form = reactive({})
  const { dirty, markSaved } = useSavedCopy(() => form)
  // How many posts the open booru shows right now; null while that is not known.
  const shownNow = ref(null)
  const saving = ref(false)
  const status = ref(null)

  function adopt(booru) {
    saved.value = booru
    Object.assign(form, {
      enabled: booru?.enabled === true,
      name: booru?.name || '',
      title: booru?.title || '',
      description: booru?.description || '',
      contact: booru?.contact || '',
      ratings: [...(booru?.ratings || [])],
      // 'tags', 'everything', or '' until the owner chose.
      which: !booru ? '' : booru.everything ? 'everything' : 'tags',
      requiredTags: (booru?.requiredTags || []).join(' '),
      excludedTags: (booru?.excludedTags || []).join(' '),
      keepMetadata: booru?.keepMetadata === true,
      showSources: booru?.showSources === true,
      searchEngines: booru?.searchEngines === true,
      listed: booru?.listed === true,
      showAdded: booru?.showAdded === true,
    })
    markSaved()
    countShown()
  }

  // The preview shows what saving would open. That can be more than is open now: the
  // server shows nothing at all once a tag that keeps posts out was deleted.
  async function countShown() {
    shownNow.value = null
    const booru = saved.value
    if (!booru?.enabled) return
    const about = await publicBooruApi.getBooru(booru.name).catch(() => null)
    if (booru === saved.value) shownNow.value = about?.posts ?? null
  }
  adopt(null)

  async function load() {
    state.value = 'loading'
    try {
      adopt(await publishingApi.getBooru(library))
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  const asked = computed(() => {
    const everything = form.which === 'everything'
    return {
      ...form,
      which: undefined,
      name: form.name.trim(),
      ratings: ['safe', 'sketchy', 'unsafe'].filter((rating) => form.ratings.includes(rating)),
      everything,
      requiredTags: everything ? [] : tagsOf(form.requiredTags),
      excludedTags: tagsOf(form.excludedTags),
    }
  })

  // What is still missing before anything can be shown, in words.
  const missing = computed(() => {
    if (!asked.value.ratings.length) return 'Tick at least one rating.'
    if (!form.which) return 'Choose which posts to show.'
    if (form.which === 'tags' && !asked.value.requiredTags.length) return 'Write at least one tag.'
    return ''
  })
  const nameProblem = computed(() => (NAME.test(asked.value.name) ? '' : 'Give it an address of 3 to 40 small letters, numbers and dashes.'))

  // { state: 'loading' | 'ready' | 'failed', posts, total, page, pages, message } of `previewed`.
  const preview = ref(null)
  const letOut = computed(() => {
    const { ratings, everything, requiredTags, excludedTags, keepMetadata, showSources } = asked.value
    return JSON.stringify({ ratings, everything, requiredTags, excludedTags, keepMetadata, showSources })
  })
  let previewTimer = null
  let latest = 0

  async function loadPreview(page = 1) {
    clearTimeout(previewTimer)
    const now = ++latest
    preview.value = { state: 'loading', page }
    try {
      const answer = await publishingApi.previewBooru(library, asked.value, page)
      if (now === latest) preview.value = { ...answer, state: 'ready' }
    } catch (error) {
      if (now === latest) preview.value = { state: 'failed', page, message: error.message }
    }
  }

  watch([letOut, state], () => {
    clearTimeout(previewTimer)
    latest += 1
    preview.value = null
    if (state.value !== 'ready' || missing.value) return
    preview.value = { state: 'loading', page: 1 }
    previewTimer = setTimeout(loadPreview, PREVIEW_AFTER_MS)
  })
  onBeforeUnmount(() => clearTimeout(previewTimer))

  const opening = computed(() => form.enabled && saved.value?.enabled !== true)
  const canSave = computed(() => state.value === 'ready' && !missing.value && !nameProblem.value
    && (!form.enabled || preview.value?.state === 'ready'))

  async function save() {
    if (!canSave.value || saving.value) return
    saving.value = true
    status.value = null
    try {
      adopt(await publishingApi.saveBooru(library, asked.value))
      status.value = { show: true, success: true, message: saved.value.enabled ? 'Saved. It is open to everyone.' : 'Saved. It is closed: nobody can look at it.' }
    } catch (error) {
      status.value = { show: true, success: false, message: `Could not save: ${error.message}` }
    } finally {
      saving.value = false
    }
  }

  async function remove() {
    if (!window.confirm('Remove this public booru? Its address stops working and others can take the name. Your posts stay.')) return
    saving.value = true
    status.value = null
    try {
      await publishingApi.deleteBooru(library)
      adopt(null)
      status.value = { show: true, success: true, message: 'Removed. Nothing is public any more.' }
    } catch (error) {
      status.value = { show: true, success: false, message: `Could not remove it: ${error.message}` }
    } finally {
      saving.value = false
    }
  }

  const address = computed(() => (saved.value?.enabled ? new URL(saved.value.address || `/b/${saved.value.name}`, window.location.origin).href : ''))

  return { state, saved, shownNow, form, dirty, saving, status, missing, nameProblem, preview, opening, canSave, address, load, loadPreview, save, remove }
}
