package com.nekobooru.app.data

import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PendingChangeEntity
import java.io.File

/** Sends the changes queued on this device to the server. */
class SyncPush(db: NekoDatabase, private val api: NekoBooruApi) {
    private val postDao = db.postDao()
    private val poolDao = db.poolDao()
    private val outboxDao = db.outboxDao()

    /**
     * Push queued offline changes home, those queued meanwhile too. New posts go
     * through [NewPosts]; everything else through POST /api/sync/push. On
     * success the placeholder is removed and the canonical post arrives via the
     * next [SyncPull.pull]. Returns the number of changes successfully pushed.
     */
    suspend fun push(): Int {
        var pushed = 0
        var last = 0L
        while (true) {
            val c = outboxDao.next(last) ?: break
            last = c.id
            val ok = when {
                // New post: its file, then the post.
                c.type == "post" && c.op == "upsert" && c.localMediaPath != null -> {
                    val file = File(c.localMediaPath)
                    val added = !file.exists() || addPost(c, file)
                    if (added) {
                        postDao.deleteBySha(c.placeholder)
                        file.delete()
                    }
                    added
                }
                // Metadata edit of an existing post (no updatedAt -> client change wins).
                c.type == "post" && c.op == "upsert" && c.sha256 != null -> {
                    val status = api.pushOne(
                        PushChangeDto(
                            type = "post", op = "upsert", sha256 = c.sha256,
                            tags = c.tagList, safety = c.safety,
                        )
                    )
                    status != null && status != "error"
                }
                // Delete (soft-delete on the server, propagates as a tombstone).
                c.type == "post" && c.op == "delete" && c.sha256 != null -> {
                    val status = api.pushOne(PushChangeDto(type = "post", op = "delete", sha256 = c.sha256))
                    status != null && status != "error"
                }
                // Favorite toggle.
                c.type == "favorite" && c.sha256 != null -> {
                    val status = api.pushOne(PushChangeDto(type = "favorite", op = c.op, sha256 = c.sha256))
                    status != null && status != "error"
                }
                // Pool create/update (full membership reconcile) or delete.
                c.type == "pool" && c.op == "upsert" && c.uuid != null -> {
                    val status = api.pushOne(
                        PushChangeDto(
                            type = "pool", op = "upsert", uuid = c.uuid,
                            name = c.name, description = c.description,
                            postSha256s = c.poolMembers,
                        )
                    )
                    if (status != null && status != "error") {
                        // Clear the dirty flag now that the server has it.
                        poolDao.getByUuid(c.uuid)?.let { poolDao.upsert(it.copy(dirty = false)) }
                        true
                    } else false
                }
                c.type == "pool" && c.op == "delete" && c.uuid != null -> {
                    val status = api.pushOne(PushChangeDto(type = "pool", op = "delete", uuid = c.uuid))
                    if (status != null && status != "error") {
                        poolDao.deleteByUuid(c.uuid)
                        true
                    } else false
                }
                else -> true // unknown/empty entry: drop it
            }
            if (ok) {
                outboxDao.delete(c.id)
                pushed++
            }
        }
        return pushed
    }

    /** False when the server does not take it. The rest of the queue goes on. */
    private suspend fun addPost(c: PendingChangeEntity, file: File): Boolean = try {
        NewPosts(api).add(file, PostFacts(c.tagList, c.safety, c.source), UnderWay(c.uploadId, c.jobId)) {
            outboxDao.setUnderWay(c.id, it.uploadId, it.jobId)
        }
        true
    } catch (e: Refused) {
        if (e.isOutOfReach || e.status == 401) throw e
        outboxDao.setProblem(c.id, e.message, stopped = e.forGood)
        false
    }
}

internal suspend fun NekoBooruApi.pushOne(change: PushChangeDto): String? =
    push(PushRequestDto(listOf(change))).results.firstOrNull()?.status
