// Moving your own post to the library everyone on the server sees.
import { computed, ref, watch } from 'vue'
import { mayEdit, moveQuestion, moveToServerLibrary, useUploadLibraryStore } from '../posts'

export function usePostMove({ post, loadPost }) {
  const uploadLibrary = useUploadLibraryStore()
  const moving = ref(false)
  // { postId, success, text } of the last try.
  const moveResult = ref(null)
  const canMove = computed(() => uploadLibrary.canMoveThere && Boolean(post.value)
    && !post.value.sharedBy && !post.value.inServerLibrary && mayEdit(post.value))
  watch(() => post.value?.id, (id) => { if (moveResult.value?.postId !== id) moveResult.value = null })

  async function movePost() {
    const { id } = post.value
    if (moving.value || !confirm(moveQuestion(1))) return
    moving.value = true
    moveResult.value = null
    let result
    try {
      const { movedIds, text } = await moveToServerLibrary([id])
      result = { postId: id, success: movedIds.length > 0, text }
    } catch (e) {
      result = { postId: id, success: false, text: `Not moved: ${e.message}` }
    } finally {
      moving.value = false
    }
    // By now another post may be on the page.
    if (post.value?.id !== id) return
    moveResult.value = result
    if (result.success) await loadPost()
  }

  return { canMove, moving, moveResult, movePost }
}
