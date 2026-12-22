import { defineStore } from 'pinia'
import { ref } from 'vue'

export const usePostsStore = defineStore('posts', () => {
  const query = ref('')

  // Effective browse context (the exact query/sort/order the grid last fetched,
  // including safety exclusions) so the post view can navigate prev/next through
  // the same filtered, sorted set the user is looking at.
  const browseContext = ref({ query: '', sort: 'date', order: 'desc' })
  function setBrowseContext(ctx) {
    browseContext.value = {
      query: ctx.query || '',
      sort: ctx.sort || 'date',
      order: ctx.order || 'desc',
    }
  }

  function setQuery(q) {
    query.value = q
  }

  return { query, browseContext, setBrowseContext, setQuery }
})
