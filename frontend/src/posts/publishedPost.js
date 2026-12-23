// A post of a published booru, as { id, extension, tags, source, fileUrl, thumbUrl, ... }:
// what it is, in words. Nothing in it is trusted, the owner may have typed anything.
import { tagLabel } from '../tags'

const extensionOf = (post) => String(post?.extension || '').replace(/^\./, '').toLowerCase()

export function kindOf(post) {
  const extension = extensionOf(post)
  if (['mp4', 'webm', 'mov', 'm4v'].includes(extension)) return 'video'
  return extension === 'gif' ? 'gif' : 'image'
}

export function fileName(post) {
  return `${post.id}.${extensionOf(post) || 'bin'}`
}

// What the picture is said to show, for who does not see it.
export function describePost(post) {
  const kind = { video: 'Video', gif: 'Animation', image: 'Picture' }[kindOf(post)]
  const shown = (post.tags || []).slice(0, 8).map(tagLabel).join(', ')
  return shown ? `${kind}: ${shown}` : `${kind} ${post.id}`
}

// 0:42, 1:02:03; '' for what has no length.
export function lengthOf(post) {
  const all = Math.round(Number(post.duration) || 0)
  if (all <= 0) return ''
  const [hours, minutes, seconds] = [Math.floor(all / 3600), Math.floor(all / 60) % 60, String(all % 60).padStart(2, '0')]
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}` : `${minutes}:${seconds}`
}

// { text, url }: only a web address becomes a link, or a mail address where one is expected.
export function linkFrom(value, { mail = false } = {}) {
  const text = String(value || '').trim()
  if (mail && /^[^\s@/:]+@[^\s@/:]+\.[^\s@/:]+$/.test(text)) return { text, url: `mailto:${text}` }
  try {
    const { protocol, href } = new URL(text)
    if (protocol === 'https:' || protocol === 'http:') return { text, url: href }
  } catch {
    // Just words.
  }
  return { text, url: null }
}
