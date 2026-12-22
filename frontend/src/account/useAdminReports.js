// What accounts reported, and what an admin does about it.
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { useAdminNoticesStore } from './adminNotices.js'

export function useAdminReports() {
  const notices = useAdminNoticesStore()
  const reports = ref([])
  // loading, ready or failed
  const state = ref('loading')
  // What the last decision did, in words.
  const done = ref('')

  function adopt(list) {
    reports.value = list
    notices.openReports = list.length
    state.value = 'ready'
  }

  async function load() {
    state.value = 'loading'
    try {
      adopt(await api.getReports())
    } catch {
      state.value = 'failed'
    }
  }

  async function dismiss(report) {
    await api.dismissReport(report.id)
    adopt(reports.value.filter(({ id }) => id !== report.id))
    done.value = 'Dismissed. The post stays.'
  }

  async function remove(report, { block, everywhere }) {
    const { otherCopies = 0 } = await api.removeReportedPost(postIdOf(report), { block, everywhere })
    // The server closes every report about the post.
    adopt(reports.value.filter((other) => postIdOf(other) !== postIdOf(report)))
    const others = `${otherCopies} other ${otherCopies === 1 ? 'library' : 'libraries'}`
    done.value = [
      block ? 'Removed and blocked.' : 'Removed.',
      otherCopies && (everywhere ? `It was also taken out of ${others}.` : `The same file is still in ${others}.`),
    ].filter(Boolean).join(' ')
  }

  onMounted(load)

  return { reports, state, done, load, dismiss, remove }
}

function postIdOf({ post }) {
  return post?.id ?? post
}
