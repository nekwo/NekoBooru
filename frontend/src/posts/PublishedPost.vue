<template>
  <article class="published-box">
    <div class="published">
      <div class="published-media">
        <div v-if="failed" class="published-failed" role="alert">
          <p>The file could not be loaded. The server may be busy with others: try again in a moment.</p>
          <button type="button" class="btn btn-secondary" @click="failed = false">Try again</button>
        </div>
        <video
          v-else-if="kindOf(post) === 'video'"
          :key="post.fileUrl"
          :src="post.fileUrl"
          :poster="post.thumbUrl"
          :width="post.width || undefined"
          :height="post.height || undefined"
          :aria-label="describePost(post)"
          controls
          loop
          playsinline
          preload="metadata"
          @error="failed = true"
        ></video>
        <a v-else :href="post.fileUrl" target="_blank" rel="noopener" title="Open the original">
          <img
            :key="post.fileUrl"
            :src="post.fileUrl"
            :alt="describePost(post)"
            :width="post.width || undefined"
            :height="post.height || undefined"
            :style="loaded ? undefined : { backgroundImage: `url(&quot;${encodeURI(post.thumbUrl || '')}&quot;)` }"
            @load="loaded = true"
            @error="failed = true"
          />
        </a>
      </div>

      <div class="published-about">
        <slot />
        <a class="btn published-download" :href="post.fileUrl" :download="fileName(post)">Download the original</a>
        <p v-if="post.fileChanged" class="published-note">
          What a camera or program wrote into the file is left out, so it may differ from the owner’s. The picture itself stays as it is.
        </p>

        <dl class="published-facts">
          <template v-for="[name, value] in facts" :key="name">
            <dt>{{ name }}</dt>
            <dd>{{ value }}</dd>
          </template>
          <template v-if="source.text">
            <dt>Source</dt>
            <dd>
              <a v-if="source.url" :href="source.url" target="_blank" rel="noopener noreferrer nofollow ugc">{{ source.text }}</a>
              <template v-else>{{ source.text }}</template>
            </dd>
          </template>
        </dl>

        <section v-for="group in groups" :key="group.category" class="published-tags">
          <h3>{{ group.label }}</h3>
          <ul>
            <li v-for="tag in group.tags" :key="tag.name">
              <router-link v-if="searchFor" :to="searchFor(tag)" :style="{ '--tag': group.color }">{{ tagLabel(tag) }}</router-link>
              <span v-else :style="{ '--tag': group.color }">{{ tagLabel(tag) }}</span>
            </li>
          </ul>
        </section>
      </div>
    </div>
  </article>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { groupTags, tagLabel } from '../tags'
import { formatFileSize, serverTime } from '../ui'
import { describePost, fileName, kindOf, lengthOf, linkFrom } from './publishedPost.js'

// One published post with everything a visitor is told about it. Above it, in the
// slot, whoever shows it puts the way back.
const props = defineProps({
  post: { type: Object, required: true },
  // Where a tag leads, as a router location; without it tags are only text.
  searchFor: { type: Function, default: null },
})

const RATINGS = { safe: 'Safe', sketchy: 'Sketchy', unsafe: 'Unsafe' }

const loaded = ref(false)
const failed = ref(false)
watch(() => props.post.fileUrl, () => { loaded.value = failed.value = false })

const groups = computed(() => groupTags(props.post.tags || []))
const source = computed(() => linkFrom(props.post.source))
const facts = computed(() => {
  const { width, height, fileSize, rating, createdAt } = props.post
  return [
    ['Size', [width && height && `${width} × ${height}`, fileSize && formatFileSize(fileSize)].filter(Boolean).join(', ')],
    ['Length', lengthOf(props.post)],
    ['Rating', RATINGS[rating] || ''],
    ['Added', createdAt ? serverTime(createdAt).toLocaleDateString(undefined, { dateStyle: 'medium' }) : ''],
  ].filter(([, value]) => value)
})
</script>

<style scoped>
/* Its own width decides, not the window's: the settings show it in a narrow column. */
.published-box {
  container-type: inline-size;
}

.published {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 19rem;
  gap: 1.75rem;
  align-items: start;
}

.published-media {
  display: flex;
  justify-content: center;
  border-radius: 3px;
  background: var(--bg-secondary);
}

.published-failed {
  display: grid;
  justify-items: center;
  gap: 1rem;
  padding: 4rem 1.5rem;
  text-align: center;
}

.published-media a {
  display: contents;
}

.published-media :is(img, video) {
  display: block;
  width: auto;
  max-width: 100%;
  height: auto;
  max-height: calc(100vh - 7rem);
  background-size: 100% 100%;
}

.published-media a:focus-visible img {
  outline: 3px solid var(--accent);
}

.published-about {
  display: grid;
  gap: 1rem;
  overflow-wrap: anywhere;
}

.published-download {
  color: white;
}

.published-note {
  color: var(--text-secondary);
  font-size: 0.85rem;
}

.published-facts {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.2rem 0.9rem;
  font-size: 0.9rem;
}

.published-facts dt {
  color: var(--text-secondary);
}

.published-tags h3 {
  margin-bottom: 0.3rem;
  font-size: 0.9rem;
}

.published-tags ul {
  display: flex;
  flex-wrap: wrap;
  gap: 0.3rem 0.9rem;
  list-style: none;
}

/* A category's colour is any colour its owner chose: mixed with the text's, it can be read. */
.published-tags li > * {
  color: color-mix(in srgb, var(--tag) 60%, var(--text-primary));
  font-size: 0.95rem;
}

.published-tags a:hover {
  text-decoration: underline;
}

@container (max-width: 820px) {
  .published {
    grid-template-columns: minmax(0, 1fr);
    gap: 1rem;
  }

  .published-media :is(img, video) {
    max-height: 80vh;
  }

  .published-tags li > * {
    display: inline-block;
    padding: 0.25rem 0;
  }
}
</style>
