package com.nekobooru.app.data

import com.nekobooru.app.data.db.PoolEntity
import com.nekobooru.app.data.db.PostEntity

/**
 * The server's search (`backend/app/library/query.py`) over the offline cache.
 *
 * Whitespace-separated terms must all match, `OR` joins the tag or filter after
 * it to the one before, and `-` excludes; an excluded term stands alone, on
 * either side of an OR. A filter with a value it cannot read filters nothing. Unlike the
 * server, letter case never matters, because phone keyboards capitalize.
 */
fun searchLibrary(posts: List<PostEntity>, pools: List<PoolEntity>, query: String): List<PostEntity> {
    val parts = query.trim().lowercase().split(WHITESPACE).filter { it.isNotEmpty() }
    val groups = mutableListOf<MutableList<Condition>>()
    var joinable = false
    var joining = false
    for ((i, part) in parts.withIndex()) {
        if (part == "or" && i > 0 && i < parts.lastIndex) {
            joining = joinable
            continue
        }
        val negated = part.startsWith("-")
        val condition = conditionFor(part.removePrefix("-"), negated, pools) ?: continue
        when {
            negated -> groups += mutableListOf<Condition>({ post -> condition(post)?.not() })
            joining -> groups.last() += condition
            else -> groups += mutableListOf(condition)
        }
        joinable = !negated
        joining = false
    }
    return posts.filter { post -> groups.all { group -> group.any { it(post) == true } } }
}

/** Whether a post matches; null when the post lacks the value, which `-` does not turn into a match. */
private typealias Condition = (PostEntity) -> Boolean?

private val WHITESPACE = Regex("\\s+")
private val NOT_IN_TAGS = Regex("[^\\p{L}\\p{N}_:.-]+")
private val UNDERSCORES = Regex("_+")
private val BARE_HASH = Regex("[0-9a-f]{32}|[0-9a-f]{64}")
private val HASH_PREFIX = Regex("[0-9a-f]{8,64}")
private val FILTER_KEYS = setOf(
    "rating", "safety", "width", "height", "fav", "favorite", "pool", "type", "sort", "hash", "md5", "sha256",
)
private val TRUE_WORDS = setOf("true", "yes", "1")
private val TYPE_EXTENSIONS = mapOf(
    "image" to setOf(".jpg", ".jpeg", ".png", ".webp"),
    "gif" to setOf(".gif"),
    "video" to setOf(".webm", ".mp4"),
)

private fun conditionFor(term: String, negated: Boolean, pools: List<PoolEntity>): Condition? {
    val key = term.substringBefore(":", "")
    return when {
        key in FILTER_KEYS -> filterCondition(key, term.substringAfter(":"), pools)
        !negated && BARE_HASH.matches(term) -> hashCondition("hash", term)
        else -> tagCondition(term)
    }
}

// A word also finds the longer names it is a whole part of: "miyu" finds
// "miyu_blue_archive". Aliases are not in the offline cache.
private fun tagCondition(term: String): Condition? {
    val name = normalizeTag(term)
    if (name.isEmpty()) return null
    return { post -> post.tagList.any { "_${it.lowercase()}_".contains("_${name}_") } }
}

// The stored spelling of a tag, as the server's normalize_tag() makes it.
private fun normalizeTag(term: String): String =
    term.replace(NOT_IN_TAGS, "_").replace(UNDERSCORES, "_").trim('_')

private fun filterCondition(key: String, raw: String, pools: List<PoolEntity>): Condition? {
    val op = listOf(">=", "<=", ">", "<").firstOrNull { raw.startsWith(it) }.orEmpty()
    val value = raw.removePrefix(op)
    return when (key) {
        "rating", "safety" -> { post -> post.safety.lowercase() == value }
        "width" -> sizeCondition(op, value) { it.width }
        "height" -> sizeCondition(op, value) { it.height }
        "fav", "favorite" -> { post -> post.isFavorited == (value in TRUE_WORDS) }
        "pool" -> value.toIntOrNull()?.let { poolCondition(it, pools) }
        "type" -> TYPE_EXTENSIONS[value]?.let { extensions -> { post -> post.extension?.let { it in extensions } } }
        "hash", "md5", "sha256" -> hashCondition(key, value)
        else -> null // sort: filters nothing
    }
}

private fun poolCondition(id: Int, pools: List<PoolEntity>): Condition {
    val members = pools.filter { it.serverId == id }.flatMap { it.postSha256s }.toSet()
    return { post -> post.sha256 in members }
}

private fun sizeCondition(op: String, value: String, size: (PostEntity) -> Int?): Condition? {
    val wanted = value.toIntOrNull() ?: return null
    return { post ->
        size(post)?.let {
            when (op) {
                ">=" -> it >= wanted
                "<=" -> it <= wanted
                ">" -> it > wanted
                "<" -> it < wanted
                else -> it == wanted
            }
        }
    }
}

// An unreadable hash matches nothing rather than showing the whole library.
private fun hashCondition(key: String, hash: String): Condition {
    if (!HASH_PREFIX.matches(hash) || (key == "md5" && hash.length != 32)) return { false }
    return { post ->
        (key != "sha256" && hash.length == 32 && post.md5 == hash) ||
            (key != "md5" && post.sha256.lowercase().startsWith(hash)) ||
            // A booru's MD5 of the original is often still in the file name or source.
            listOf(post.filename, post.originalName, post.source).any { it.orEmpty().lowercase().contains(hash) }
    }
}
