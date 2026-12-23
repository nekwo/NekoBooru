// The image CDN as the admin sets it up. The Cloudflare token is only ever sent:
// what is kept is not shown, just that there is one.
import { computed, reactive, ref } from 'vue'
import { imageCdnApi } from '../api'
import { useSavedCopy } from '../ui'

const DAY = 24
const MOST_HOURS = 7 * DAY

export function useSettingsImageCdn() {
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  const form = reactive({ enabled: false, address: '', linkHours: DAY, cloudflareZone: '', cloudflareToken: '' })
  const tokenSet = ref(false)
  const savedEnabled = ref(false)
  const { dirty, markSaved } = useSavedCopy(() => form)
  const busy = ref('') // '', 'save', 'test' or 'key'
  const status = ref(null)
  const testStatus = ref(null)
  const keyStatus = ref(null)

  function adopt(answer) {
    Object.assign(form, {
      enabled: answer.enabled === true,
      address: answer.address || '',
      linkHours: answer.linkHours || DAY,
      cloudflareZone: answer.cloudflareZone || '',
      cloudflareToken: '',
    })
    tokenSet.value = answer.cloudflareTokenSet === true
    savedEnabled.value = form.enabled
    markSaved()
  }

  async function load() {
    state.value = 'loading'
    try {
      adopt(await imageCdnApi.get())
      state.value = 'ready'
    } catch {
      state.value = 'failed'
    }
  }

  const hoursOk = computed(() => Number.isInteger(form.linkHours) && form.linkHours >= 1 && form.linkHours <= MOST_HOURS)
  const problem = computed(() => {
    if (form.enabled && !/^https:\/\/[^\s/]+/i.test(form.address.trim())) return 'Write the address of the CDN, beginning with https://.'
    return hoursOk.value ? '' : `Write how many hours a link works: 1 to ${MOST_HOURS}.`
  })
  const lasts = computed(() => {
    const hours = hoursOk.value ? form.linkHours : DAY
    if (hours < 48) return `${hours} hour${hours === 1 ? '' : 's'}`
    return `${(hours / DAY).toLocaleString(undefined, { maximumFractionDigits: 1 })} days`
  })

  // One thing at a time; what it says stands where it was asked.
  async function run(what, into, work) {
    if (busy.value) return
    busy.value = what
    status.value = testStatus.value = keyStatus.value = null
    try {
      into.value = { show: true, success: true, ...await work() }
    } catch (error) {
      into.value = { show: true, success: false, message: error.message }
    } finally {
      busy.value = ''
    }
  }

  const save = () => run('save', status, async () => {
    const { cloudflareToken, ...rest } = form
    const token = cloudflareToken.trim()
    adopt(await imageCdnApi.save({
      ...rest,
      address: form.address.trim(),
      cloudflareZone: form.cloudflareZone.trim(),
      ...(token && { cloudflareToken: token }),
    }))
    return { message: savedEnabled.value ? 'Saved. Pictures now come from the CDN.' : 'Saved. Pictures come from this server.' }
  })

  const test = () => run('test', testStatus, async () => {
    const { ok, message } = await imageCdnApi.test()
    return { success: ok === true, message: message || (ok ? 'The CDN answers.' : 'The CDN does not answer.') }
  })

  const newKey = () => run('key', keyStatus, async () => {
    if (!window.confirm('Make a new key? Every link to a picture stops working at once. Open pages have to be loaded again, and the CDN fetches every picture anew.')) return { show: false }
    await imageCdnApi.newKey()
    return { message: 'There is a new key. No older link works.' }
  })

  return { state, form, tokenSet, savedEnabled, dirty, busy, status, testStatus, keyStatus, problem, lasts, load, save, test, newKey }
}
