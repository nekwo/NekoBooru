package com.nekobooru.app.data

import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PendingChangeEntity
import java.io.File

/** Sends the changes queued on this device to the server. */
class SyncPush(db: NekoDatabase, private val api: NekoBooruApi) {
    private val postDao = db.postDao()
    private val poolDao = db.poolDao()
    private val outboxDao = db.outboxDao()
    private val asking = Asking()

    /**
     * Push queued offline changes home, those queued meanwhile too. New posts go
     * through [NewPosts]; everything else through POST /api/sync/push. On
     * success the placeholder is removed and the canonical post arrives via the
     * next [SyncPull.pull]. What the server refuses stays in the queue with its
     * reason, and the rest goes on; only when it cannot be reached does this throw.
     */
    suspend fun push() {
        var last = 0L
        val waiting = mutableSetOf<String>()
        while (true) {
            val change = outboxDao.next(last) ?: break
            last = change.id
            // Sent out of order, the older one would undo this one at the next sync.
            if (change.target in waiting) continue
            try {
                send(change)
                outboxDao.delete(change.id)
                outboxDao.deleteEarlier(change.id, change.type, change.sha256, change.uuid)
            } catch (e: Refused) {
                if (e.isOutOfReach || e.status == 401) throw e
                outboxDao.setProblem(change.id, e.message, stopped = e.forGood)
                if (!e.forGood) waiting += change.target
            }
        }
    }

    private suspend fun send(c: PendingChangeEntity) {
        when {
            // New post: its file, then the post.
            c.isNewPost -> {
                val file = File(c.localMediaPath!!)
                if (file.exists()) {
                    NewPosts(api, asking).add(file, PostFacts(c.tagList, c.safety, c.source, c.library), UnderWay(c.uploadId, c.jobId)) {
                        outboxDao.setUnderWay(c.id, it.uploadId, it.jobId)
                    }
                }
                postDao.deleteBySha(c.placeholder)
                file.delete()
            }
            // Metadata edit of an existing post (no updatedAt -> client change wins).
            c.type == "post" && c.op == "upsert" -> sendOne(
                PushChangeDto(type = "post", sha256 = c.sha256, library = c.library, tags = c.tagList, safety = c.safety)
            )
            // Delete (soft-delete on the server, propagates as a tombstone), or favorite toggle.
            c.type == "post" || c.type == "favorite" -> sendOne(
                PushChangeDto(c.type, c.op, sha256 = c.sha256, library = c.library)
            )
            // Pool create/update (full membership reconcile).
            c.type == "pool" && c.op == "upsert" -> {
                sendOne(
                    PushChangeDto(
                        type = "pool", uuid = c.uuid, name = c.name, description = c.description,
                        postSha256s = c.poolMembers,
                    )
                )
                // Clear the dirty flag now that the server has it.
                poolDao.getByUuid(c.uuid!!)?.let { poolDao.upsert(it.copy(dirty = false)) }
            }
            c.type == "pool" -> {
                sendOne(PushChangeDto(type = "pool", op = "delete", uuid = c.uuid))
                poolDao.deleteByUuid(c.uuid!!)
            }
        }
    }

    private suspend fun sendOne(change: PushChangeDto) {
        val result = asking.once { api.push(PushRequestDto(listOf(change))) }.results.firstOrNull()
        if (result == null || result.status == "error") throw Refused.of(result)
    }
}
