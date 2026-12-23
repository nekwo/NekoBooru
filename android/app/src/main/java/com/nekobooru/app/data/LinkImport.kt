package com.nekobooru.app.data

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.decodeFromJsonElement

/** [problem] is why the server did not take the rest of what the link points to. */
data class LinkResult(val added: Int, val problem: String? = null)

/** Has the server fetch what a link points to and make posts of it. */
class LinkImport(private val api: NekoBooruApi, private val asking: Asking = Asking()) {
    private val posts = NewPosts(api, asking)

    /**
     * Submit a pasted image/video/post **link**. The server downloads the media
     * (using its own yt-dlp cookies for video sites), hands back upload token(s),
     * and we create the post(s) from those tokens. A fediverse post can yield
     * several attachments. The caller should [SyncPull.pull] afterwards to bring
     * them into the local library. Throws [Refused] when none was added.
     *
     * Requires the server to be reachable — unlike file uploads, a remote fetch
     * can't be queued offline since the server is the one doing the download.
     */
    suspend fun submitUrlPost(url: String, tags: List<String>, safety: String, toldEveryoneSees: Boolean): LinkResult {
        val library = libraryOfNew(toldEveryoneSees)
        val trimmed = url.trim()
        return when (UrlClassifier.classify(trimmed)) {
            UrlClassifier.Kind.FEDIVERSE -> {
                val found = json.decodeFromJsonElement<FediverseUploadResultDto>(fetch(trimmed, api::uploadFromFediverse))
                // Merge the user's tags with the post's hashtags (the website does this too).
                add(found.uploads.map { it.token }, PostFacts((tags + found.tags).distinct(), safety, found.source, library))
            }
            UrlClassifier.Kind.VIDEO -> add(oneFile(fetch(trimmed, api::uploadFromYtdlp)), PostFacts(tags, safety, library = library))
            // IMAGE or anything else: let the server try a direct download.
            else -> add(oneFile(fetch(trimmed, api::uploadFromUrl)), PostFacts(tags, safety, library = library))
        }
    }

    private fun oneFile(answer: JsonObject) = listOf(json.decodeFromJsonElement<UrlUploadResultDto>(answer).token)

    /** What [from] answers. A slow download goes on by itself on the server, and is asked about. */
    private suspend fun fetch(url: String, from: suspend (UrlFetchDto) -> JsonObject): JsonObject {
        val answer = asking.once { from(UrlFetchDto(url, mayAnswerLater = true)) }
        val id = ((answer["import"] as? JsonObject)?.get("id") as? JsonPrimitive)?.content ?: return answer
        val outcome = asking.until { api.importOutcome(id).takeIf { it.done } }
        return outcome.answer ?: throw Refused(outcome.refusal?.status ?: 500, outcome.refusal?.detail)
    }

    private suspend fun add(tokens: List<String>, facts: PostFacts): LinkResult {
        var refused: Refused? = null
        var added = 0
        for (token in tokens) {
            try {
                posts.save(token, facts) {}
                added++
            } catch (e: Refused) {
                refused = refused ?: e
            }
        }
        if (added == 0) refused?.let { throw it }
        return LinkResult(added, refused?.message)
    }

    private companion object {
        val json = ApiFactory.json
    }
}
