// Comments typed but not posted yet, each kept for its own post while the app
// stays open. They end with the sign-in: the next account must not see them.
import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { useAuthStore } from '../account'

export const useCommentDraftsStore = defineStore('commentDrafts', () => {
  const texts = ref({})

  function draftFor(postId) {
    return texts.value[postId] || ''
  }

  function keepDraft(postId, text) {
    if (text) texts.value[postId] = text
    else delete texts.value[postId]
  }

  const auth = useAuthStore()
  watch(() => auth.user?.id, () => { texts.value = {} }, { flush: 'sync' })

  return { draftFor, keepDraft }
})
