import { ref, computed } from 'vue'
import { api } from '../../api'
import { loadAllPools } from '../../pools'
import { useAuthStore } from '../../account'
import { moveQuestion, moveToServerLibrary, sameLibrary, usePostsStore } from '../../posts'

// Direct edits to the selected library posts: bulk tag/rating changes,
// adding to a pool, and soft-delete.
export function useBatchPostEdits({ selection, operations, browser }) {
  const { selectMode, selectedIds, selectedItems, clearSelection } = selection
  const {
    busy,
    showMessage,
    leftOutNote,
    beginBatchOperation,
    updateBatchOperation,
    completeBatchOperation,
    failBatchOperation,
  } = operations
  const { fetchPosts, updateLocalPost } = browser

  // --- Tags & rating ---
  const batchTagMode = ref('add')
  const batchTags = ref([])
  const batchSafety = ref('')

  function parseBatchTags() {
    const seen = new Set()
    return (batchTags.value || [])
      .map((tag) => String(tag).trim().toLowerCase().replace(/\s+/g, '_'))
      .filter((tag) => {
        if (!tag || seen.has(tag)) return false
        seen.add(tag)
        return true
      })
  }

  function batchTagsForPost(post, tags) {
    const existing = Array.isArray(post.tags) ? post.tags : []
    const incoming = tags || []
    if (batchTagMode.value === 'add') return [...new Set([...existing, ...incoming])]
    if (batchTagMode.value === 'remove') {
      const remove = new Set(incoming)
      return existing.filter((tag) => !remove.has(tag))
    }
    if (batchTagMode.value === 'replace') return incoming
    if (batchTagMode.value === 'clear') return []
    return existing
  }

  function applyBatchUpdateToLocalPosts({ tags, willChangeTags, willChangeSafety }) {
    for (const post of selectedItems.value) {
      updateLocalPost(post.id, {
        ...(willChangeTags ? { tags: batchTagsForPost(post, tags) } : {}),
        ...(willChangeSafety ? { safety: batchSafety.value } : {}),
      })
    }
  }

  async function applyBatchUpdateIndividually({ tags, willChangeTags, willChangeSafety }) {
    const selectedPosts = selectedItems.value
    if (selectedPosts.length !== selectedIds.value.length) {
      throw new Error('Some selected posts are no longer visible. Clear selection and select them again.')
    }

    let updated = 0
    for (const post of selectedPosts) {
      const data = {}
      if (willChangeTags) data.tags = batchTagsForPost(post, tags)
      if (willChangeSafety) data.safety = batchSafety.value
      await api.updatePost(post.id, data)
      updateLocalPost(post.id, data)
      updated += 1
      updateBatchOperation(
        `Updated ${updated} / ${selectedPosts.length} selected post(s).`,
        Math.round((updated / selectedPosts.length) * 88),
      )
    }
    return { updated }
  }

  async function applyBatchTagUpdate() {
    if (!selectedIds.value.length || busy.value) return
    const tags = parseBatchTags()
    const willChangeTags = batchTagMode.value === 'clear' || tags.length > 0
    const willChangeSafety = Boolean(batchSafety.value)
    if (!willChangeTags && !willChangeSafety) {
      showMessage('Choose tags or a safety rating before applying.', 'error')
      return
    }
    if (batchTagMode.value === 'replace' && !confirm(`Replace all tags on ${selectedIds.value.length} selected post(s)?${leftOutNote()}`)) return
    if (batchTagMode.value === 'clear' && !confirm(`Clear every tag from ${selectedIds.value.length} selected post(s)?${leftOutNote()}`)) return
    busy.value = true
    try {
      beginBatchOperation('Applying tag and rating changes', 'Validating selected posts and requested changes.')
      let result
      try {
        result = await api.bulkUpdatePosts({
          postIds: [...selectedIds.value],
          tagMode: willChangeTags ? batchTagMode.value : null,
          tags,
          safety: batchSafety.value || null,
        })
      } catch (e) {
        if (!String(e.message || '').toLowerCase().includes('not found')) throw e
        updateBatchOperation('Bulk route is not available on this backend yet. Falling back to per-post updates.', 18)
        result = await applyBatchUpdateIndividually({ tags, willChangeTags, willChangeSafety })
      }
      applyBatchUpdateToLocalPosts({ tags, willChangeTags, willChangeSafety })
      if (selectMode.value) {
        updateBatchOperation('Keeping the current edit view and selection for your next operation.', 88)
      } else {
        updateBatchOperation('Refreshing the current page with updated tags and ratings.', 82)
        await fetchPosts()
      }
      completeBatchOperation(
        selectMode.value
          ? `Updated ${result.updated} post(s). Selection is still active for another operation.`
          : `Updated ${result.updated} selected post(s).`,
        result.updated,
      )
      showMessage(`Updated ${result.updated} selected post(s).`)
    } catch (e) {
      failBatchOperation(e.message)
      showMessage(`Batch update failed: ${e.message}`, 'error')
    } finally {
      busy.value = false
    }
  }

  async function clearTagsSelected() {
    if (!selectedIds.value.length || busy.value) return
    const previousMode = batchTagMode.value
    batchTagMode.value = 'clear'
    await applyBatchTagUpdate()
    batchTagMode.value = previousMode
  }

  // --- Add to pool ---
  const poolModalOpen = ref(false)
  const pools = ref([])
  const chosenPoolId = ref('')
  const newPoolName = ref('')
  // 'server' only for an admin.
  const newPoolLibrary = ref('mine')

  const canConfirmPool = computed(() => {
    if (chosenPoolId.value === '__new__') return newPoolName.value.trim().length > 0
    return Boolean(chosenPoolId.value)
  })

  async function openPoolModal() {
    if (!selectedIds.value.length) return
    chosenPoolId.value = ''
    newPoolName.value = ''
    newPoolLibrary.value = 'mine'
    try {
      pools.value = await loadAllPools(api)
    } catch {
      pools.value = []
    }
    poolModalOpen.value = true
  }

  // Of the selection, what this pool can hold: posts of its own library.
  function idsForPool(pool) {
    const known = new Map(selectedItems.value.map((post) => [post.id, post]))
    return selectedIds.value.filter((id) => {
      const post = known.get(id) || usePostsStore().knownPost(id)
      return !post || sameLibrary(post, pool)
    })
  }

  async function confirmAddToPool() {
    if (!canConfirmPool.value || busy.value) return
    busy.value = true
    try {
      beginBatchOperation('Adding selected posts to pool', 'Preparing pool selection.', selectedIds.value.length)
      let poolId = chosenPoolId.value
      let poolName = ''
      const library = newPoolLibrary.value
      const ids = idsForPool(poolId === '__new__'
        ? { sharedBy: library === 'server' ? useAuthStore().user?.serverLibrary?.name : null }
        : pools.value.find((pool) => pool.id === Number(poolId)))
      const others = selectedIds.value.length - ids.length
      if (!ids.length) throw new Error('These posts are in another library than that pool.')
      if (poolId === '__new__') {
        updateBatchOperation('Creating the new pool.', 35)
        const created = await api.createPool({ name: newPoolName.value.trim(), library })
        poolId = created.id
        poolName = created.name
      } else {
        poolId = Number(poolId)
        poolName = pools.value.find((p) => p.id === poolId)?.name || 'pool'
      }
      updateBatchOperation(`Adding ${ids.length} post(s) to "${poolName}".`, 65)
      await api.addPostsToPool(poolId, ids)
      const note = others ? ` ${others} in another library could not go in it.` : ''
      completeBatchOperation(`Added ${ids.length} post(s) to "${poolName}".${note} Selection is still active.`, ids.length)
      showMessage(`Added ${ids.length} post(s) to "${poolName}".${note}`)
      poolModalOpen.value = false
    } catch (e) {
      failBatchOperation(e.message)
      showMessage(`Add to pool failed: ${e.message}`, 'error')
    } finally {
      busy.value = false
    }
  }

  // --- Move to the server library ---
  async function moveSelectedToServerLibrary() {
    if (!selectedIds.value.length || busy.value) return
    const count = selectedIds.value.length
    if (!confirm(moveQuestion(count) + leftOutNote())) return
    busy.value = true
    try {
      beginBatchOperation('Moving posts to the server library', `Moving ${count} post(s).`, count)
      const { movedIds, text } = await moveToServerLibrary([...selectedIds.value])
      const server = useAuthStore().user?.serverLibrary?.name
      for (const id of movedIds) updateLocalPost(id, { sharedBy: server, inServerLibrary: true, addedBy: useAuthStore().user.username })
      if (movedIds.length) completeBatchOperation(text, movedIds.length)
      else failBatchOperation(text)
      showMessage(text, movedIds.length ? 'success' : 'error')
      if (!selectMode.value) await fetchPosts()
    } catch (e) {
      failBatchOperation(e.message)
      showMessage(`Not moved: ${e.message}`, 'error')
    } finally {
      busy.value = false
    }
  }

  // --- Delete ---
  async function deleteSelected() {
    if (!selectedIds.value.length || busy.value) return
    const leftOut = leftOutNote()
    if (!confirm(`Delete ${selectedIds.value.length} selected post(s)? They are soft-deleted and hidden from search.${leftOut}`)) {
      return
    }
    busy.value = true
    try {
      beginBatchOperation('Deleting selected posts', 'Soft-deleting selected posts from search results.', selectedIds.value.length)
      const res = await api.bulkDeletePosts([...selectedIds.value])
      if (selectMode.value) {
        updateBatchOperation('Keeping the current edit view. Deleted posts will disappear after you leave or refresh.', 82)
      } else {
        updateBatchOperation('Refreshing the current page after delete.', 82)
        await fetchPosts()
      }
      completeBatchOperation(`Deleted ${res.deleted} selected post(s).${leftOut}`, res.deleted)
      showMessage(`Deleted ${res.deleted} post(s).${leftOut}`)
      clearSelection()
    } catch (e) {
      failBatchOperation(e.message)
      showMessage(`Delete failed: ${e.message}`, 'error')
    } finally {
      busy.value = false
    }
  }

  return {
    batchTagMode,
    batchTags,
    batchSafety,
    applyBatchTagUpdate,
    clearTagsSelected,
    poolModalOpen,
    pools,
    chosenPoolId,
    newPoolName,
    newPoolLibrary,
    canConfirmPool,
    openPoolModal,
    confirmAddToPool,
    moveSelectedToServerLibrary,
    deleteSelected,
  }
}
