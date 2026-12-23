package com.nekobooru.app.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.asRequestBody
import okio.BufferedSink
import okio.buffer
import okio.source
import java.io.File
import java.io.IOException

/** What the person says about a new post. */
data class PostFacts(val tags: List<String>, val safety: String, val source: String? = null, val library: String? = null)

/** Where the server keeps a file that is under way: its upload (in pieces, or by its token), and the job that makes a post of it. */
data class UnderWay(val uploadId: String? = null, val jobId: String? = null)

/**
 * Makes new posts on the server. No request takes longer than a proxy waits: a large
 * file goes up in pieces and is saved by a job that is asked how far it is. A server
 * from before those answers when it is done, and gets the file in one go.
 *
 * Everything throws [Refused] when the server does not want it, and an IOException
 * when it cannot be reached.
 */
class NewPosts(private val api: NekoBooruApi, private val asking: Asking = Asking()) {

    /**
     * Adds [file]. [keep] is told where the server has what is under way; handing that in
     * again as [underWay] after a break goes on from there. The server has a file once, so
     * even one that was saved without our hearing of it makes no second post.
     */
    suspend fun add(
        file: File,
        facts: PostFacts,
        underWay: UnderWay = UnderWay(),
        keep: suspend (UnderWay) -> Unit = {},
    ) {
        if (file.length() <= PIECE_BYTES) return addSmall(file, facts, underWay.uploadId, keep)
        if (underWay.jobId != null) {
            try {
                return waitFor(underWay.jobId, facts)
            } catch (e: Refused) {
                keep(underWay.copy(jobId = null)) // the next try starts another one
                if (e.status != 404) throw e
            }
        }
        val known = underWay.uploadId?.let { goOn(file, it) }
        val token = known ?: run {
            postOf(file)?.let { return addTags(it, facts.tags) }
            sendNew(file) { keep(UnderWay(uploadId = it)) }
        }
        try {
            save(token, facts) { keep(UnderWay(token, it)) }
        } catch (e: Refused) {
            keep(if (e.status == 404) UnderWay() else UnderWay(token))
            // Used up or forgotten since we last heard of it.
            if (e.status == 404 && known != null) return add(file, facts, UnderWay(), keep)
            throw e
        }
    }

    /** Servers keep a file when saving it failed in a way that may pass; those up to 4.7.0 do not. */
    private suspend fun addSmall(file: File, facts: PostFacts, sent: String?, keep: suspend (UnderWay) -> Unit) {
        val token = sent ?: sendWhole(file).also { keep(UnderWay(it)) }
        try {
            save(token, facts) {}
        } catch (e: Refused) {
            if (sent == null || (e.status != 404 && e.code != "upload_used")) throw e
            addSmall(file, facts, null, keep)
        }
    }

    /** Makes a post of a file the server has already; [started] gets the id of the job, if it takes one. */
    suspend fun save(token: String, facts: PostFacts, started: suspend (String) -> Unit) {
        val answer = try {
            asking.patiently {
                api.createPost(
                    NewPostDto(token, facts.tags, facts.safety, facts.source, facts.library, autoTag = false, mayAnswerLater = true)
                )
            }
        } catch (e: Refused) {
            return acceptDuplicate(e, facts)
        }
        val job = answer.job ?: return
        started(job.id)
        waitFor(job.id, facts)
    }

    private suspend fun waitFor(jobId: String, facts: PostFacts) {
        val job = try {
            asking.until {
                api.uploadJob(jobId).also {
                    if (it.status == "publishing") SyncProgress.report("Saving", it.overallProgress.toInt(), 100)
                }.takeIf { it.status != "publishing" }
            }
        } finally {
            SyncProgress.clear()
        }
        if (job.status != "completed") acceptDuplicate(Refused(400, job.error ?: JsonPrimitive(job.message)), facts)
    }

    /** The library has the file already: what was wanted. Its post keeps what is said there, and gets our tags too. */
    private suspend fun acceptDuplicate(e: Refused, facts: PostFacts) {
        val postId = e.about?.get("postId")?.toString()?.toIntOrNull()
        if (e.code != "duplicate_post" || postId == null) throw e
        if (e.about["deleted"]?.toString() == "true") {
            if (!unlessNotOurs { api.restorePost(postId) }) return
        }
        addTags(postId, facts.tags)
    }

    private suspend fun addTags(postId: Int, tags: List<String>) {
        unlessNotOurs {
            val there = api.post(postId).tags
            val all = (there + tags).distinct()
            if (all.size > there.size) api.updatePost(postId, PostTagsDto(all))
        }
    }

    /** False when the post is somebody else's, in the server library. */
    private suspend fun unlessNotOurs(change: suspend () -> Unit): Boolean = try {
        asking.patiently { change() }
        true
    } catch (e: Refused) {
        if (e.forGood || e.status !in listOf(403, 404)) throw e
        false
    }

    /** The id of the post this account has of [file], from servers that say whose a post is. */
    private suspend fun postOf(file: File): Int? {
        val sha256 = withContext(Dispatchers.IO) { file.inputStream().use { sha256Of(it) } }
        return asking.once { api.listPosts(q = "sha256:$sha256", limit = 1, library = "mine") }.results
            .firstOrNull { it.sha256 == sha256 && it.sharedBy == null && it.inServerLibrary == false }?.id
    }

    private suspend fun sendWhole(file: File): String {
        val part = MultipartBody.Part.createFormData("content", file.name, file.asRequestBody(mimeOf(file).toMediaType()))
        return asking.once { api.upload(part).token }
    }

    private suspend fun sendNew(file: File, began: suspend (String) -> Unit): String {
        val upload = try {
            asking.once { api.beginPieces(PiecesBeginDto(file.name, file.length())) }
        } catch (e: Refused) {
            // A server from before pieces.
            if (e.code == null && (e.status == 404 || e.status == 405)) return sendWhole(file)
            throw e
        }
        began(upload.id)
        return sendPieces(file, upload)
    }

    /** The token of an upload that was begun before; null when the server has forgotten it. */
    private suspend fun goOn(file: File, uploadId: String): String? = try {
        val upload = try {
            asking.once { api.pieces(uploadId) }
        } catch (e: Refused) {
            if (e.status != 404) throw e
            null // or all of it arrived, and the answer to that got lost
        }
        if (upload == null) asking.once { api.finishPieces(uploadId).token } else sendPieces(file, upload)
    } catch (e: Refused) {
        if (e.status != 404) throw e
        null
    }

    private suspend fun sendPieces(file: File, upload: PiecesDto): String {
        try {
            sendRest(file, upload)
        } finally {
            SyncProgress.clear()
        }
        return asking.patiently { api.finishPieces(upload.id).token }
    }

    private suspend fun sendRest(file: File, upload: PiecesDto) {
        var received = upload.received
        while (received < upload.size) {
            SyncProgress.report("Sending MB", (received / MB).toInt(), (upload.size / MB).toInt())
            val before = received
            received = asking.patiently { again ->
                // How much arrived is the server's to say: a piece can be cut off half way.
                val from = if (again) api.pieces(upload.id).received else before
                if (from != before) from
                else api.sendPiece(upload.id, from, Piece(file, from, minOf(upload.pieceSize, upload.size - from))).received
            }
            if (received == before) throw IOException("The server did not take the file.")
        }
    }

    private fun mimeOf(file: File): String = when (file.extension.lowercase()) {
        "jpg", "jpeg" -> "image/jpeg"
        "png" -> "image/png"
        "gif" -> "image/gif"
        "webp" -> "image/webp"
        "mp4" -> "video/mp4"
        "webm" -> "video/webm"
        else -> "application/octet-stream"
    }

    companion object {
        /** The size of the server's pieces. A file no larger goes in one request. */
        const val PIECE_BYTES = 16L * 1024 * 1024
        private const val MB = 1024L * 1024
    }
}

/** [length] bytes of [file] from [start] on. */
private class Piece(private val file: File, private val start: Long, private val length: Long) : RequestBody() {
    override fun contentType() = "application/octet-stream".toMediaType()
    override fun contentLength() = length
    override fun writeTo(sink: BufferedSink) {
        file.source().buffer().use {
            it.skip(start)
            sink.write(it, length)
        }
    }
}
