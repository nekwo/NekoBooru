<template>
  <div class="comment-section">
    <h3>Comments<template v-if="state === 'ready'"> ({{ comments.length }})</template></h3>

    <form v-if="editable" @submit.prevent="addComment" class="comment-form">
      <textarea
        v-model="newComment"
        placeholder="Write a comment..."
        rows="3"
      ></textarea>
      <button type="submit" class="btn" :disabled="saving.has(postId) || !newComment.trim()">
        {{ saving.has(postId) ? 'Saving...' : 'Post Comment' }}
      </button>
    </form>

    <div class="comments-list">
      <div
        v-for="comment in comments"
        :key="comment.id"
        class="comment"
      >
        <div class="comment-content">
          <p>{{ comment.text }}</p>
          <div class="comment-meta">
            <span><template v-if="comment.author">{{ comment.author }} · </template>{{ formatDate(comment.createdAt) }}</span>
            <button v-if="editable" @click="deleteComment(comment.id)" class="delete-btn">
              Delete
            </button>
          </div>
        </div>
      </div>
      <div v-if="state === 'failed'" class="no-comments" role="alert">
        <p>The comments could not be loaded.</p>
        <button type="button" class="btn btn-secondary btn-sm" @click="loadComments">Try again</button>
      </div>
      <div v-else-if="comments.length === 0" class="no-comments">
        {{ state === 'loading' ? 'Loading comments...' : 'No comments yet' }}
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import api from '../api'
import { serverTime } from '../ui'
import { useCommentDraftsStore } from './commentDrafts.js'

const props = defineProps({
  postId: {
    type: Number,
    required: true,
  },
  // The post is only being passed: its comments are asked for if the page stays.
  waiting: {
    type: Boolean,
    default: false,
  },
  // Only a post's owner may write and delete here; others read.
  editable: {
    type: Boolean,
    default: true,
  },
})

const comments = ref([])
const state = ref('loading') // 'loading', 'ready' or 'failed'
const drafts = useCommentDraftsStore()
const newComment = computed({
  get: () => drafts.draftFor(props.postId),
  set: (text) => drafts.keepDraft(props.postId, text),
})
// The posts a comment is being saved for.
const saving = reactive(new Set())

// The post page stays open from one post to the next.
watch([() => props.postId, () => props.waiting], loadComments, { immediate: true })

async function loadComments() {
  const postId = props.postId
  comments.value = []
  state.value = 'loading'
  if (props.waiting) return
  try {
    const found = await api.getComments(postId)
    if (postId !== props.postId) return
    // One saved here in the meantime may be missing from this answer.
    const saved = comments.value.filter((comment) => !includes(found, comment))
    comments.value = [...found, ...saved]
    state.value = 'ready'
  } catch (e) {
    console.error('Failed to load comments:', e)
    if (postId === props.postId) state.value = 'failed'
  }
}

function includes(list, comment) {
  return list.some(({ id }) => id === comment.id)
}

// By the time it is saved, another post may be on the page and more typed.
async function addComment() {
  const postId = props.postId
  const text = newComment.value
  if (!text.trim() || saving.has(postId)) return
  saving.add(postId)
  try {
    const comment = await api.createComment(postId, text)
    if (drafts.draftFor(postId) === text) drafts.keepDraft(postId, '')
    if (postId === props.postId && !includes(comments.value, comment)) comments.value.push(comment)
  } catch (e) {
    alert('Failed to add comment: ' + e.message)
  } finally {
    saving.delete(postId)
  }
}

async function deleteComment(id) {
  if (!confirm('Delete this comment?')) return
  try {
    await api.deleteComment(id)
    comments.value = comments.value.filter(c => c.id !== id)
  } catch (e) {
    alert('Failed to delete comment: ' + e.message)
  }
}

function formatDate(dateStr) {
  return serverTime(dateStr).toLocaleString()
}
</script>

<style scoped>
.comment-section {
  margin-top: 2rem;
}

.comment-section h3 {
  margin-bottom: 1rem;
}

.comment-form {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 1.5rem;
}

.comment-form textarea {
  resize: vertical;
}

.comment-form button {
  align-self: flex-end;
}

.comments-list {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.comment {
  background: var(--bg-secondary);
  border-radius: 0.5rem;
  padding: 1rem;
}

.comment-content p {
  margin-bottom: 0.5rem;
  white-space: pre-wrap;
}

.comment-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.delete-btn {
  background: none;
  border: none;
  color: #ef4444;
  cursor: pointer;
  padding: 0;
}

.delete-btn:hover {
  text-decoration: underline;
}

.no-comments p {
  margin-bottom: 0.75rem;
}

.no-comments {
  color: var(--text-secondary);
  text-align: center;
  padding: 2rem;
}
</style>
