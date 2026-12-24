import { mayMerge } from '../sites'
import { lookUpTags, newTagLookups, prepareImport } from './prepareImport.js'

/**
 * Gives library posts the tags their booru posts have now and they lack. Nothing
 * else of them changes, and no tag goes.
 * `copies`: [{ post, postId }], the booru's post and yours. `onProgress(done, total)`
 * and `onUpdated(post)` follow it; `stopped()` ends it before the next post.
 * Returns { updated, failed }: how many posts got tags, and how many could not be asked or changed.
 */
export async function addBooruTags(copies, { api, onProgress, onUpdated, stopped = () => false }) {
  const lookups = newTagLookups()
  await lookUpTags(lookups, copies.map(({ post }) => post), { api })
  const result = { updated: 0, failed: 0 }
  for (const [index, { post, postId }] of copies.entries()) {
    if (stopped()) break
    onProgress?.(index, copies.length)
    try {
      const before = await api.getPost(postId)
      if (!mayMerge(before)) continue
      const { tags, tagCategories, tagDisplayNames, idTag } = prepareImport(post, lookups)
      const has = new Set(before.tags)
      const missing = tags.filter((tag) => tag !== idTag && !has.has(tag))
      if (!missing.length) continue
      const ofMissing = (values) => Object.fromEntries(missing.filter((tag) => values[tag]).map((tag) => [tag, values[tag]]))
      const after = await api.updatePost(postId, {
        addTags: missing,
        tagCategories: ofMissing(tagCategories),
        tagDisplayNames: ofMissing(tagDisplayNames),
      })
      // An alias of a tag it has already adds nothing.
      if (!after.tags.some((tag) => !has.has(tag))) continue
      result.updated += 1
      onUpdated?.(after)
    } catch {
      result.failed += 1
    }
  }
  return result
}
