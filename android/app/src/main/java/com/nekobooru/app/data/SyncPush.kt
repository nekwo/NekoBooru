package com.nekobooru.app.data

import com.nekobooru.app.data.db.NekoDatabase
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import java.io.File

/** Sends the changes queued on this device to the server. */
class SyncPush(db: NekoDatabase, private val api: NekoBooruApi) {
    private val postDao = db.postDao()
    private val poolDao = db.poolDao()
    private val outboxDao = db.outboxDao()

    /**
     * Push queued offline changes home. New posts upload their file via
     * /api/uploads, then POST /api/sync/push (server dedups by hash). On
     * success the placeholder is removed and the canonical post arrives via the
     * next [SyncPull.pull]. Returns the number of changes successfully pushed.
     */
    suspend fun push(): Int {
        var pushed = 0
        for (c in outboxDao.all()) {
            val ok = when {
                // New post: upload the file, then create on the server (dedup by hash).
                c.type == "post" && c.op == "upsert" && c.localMediaPath != null -> {
                    val file = File(c.localMediaPath)
                    if (!file.exists()) {
                        outboxDao.delete(c.id); continue
                    }
                    val token = uploadFile(file)
                    val status = api.pushOne(
                        PushChangeDto(
                            type = "post", op = "upsert", clientId = c.clientId,
                            contentToken = token, tags = c.tagList,
                            safety = c.safety, source = c.source,
                        )
                    )
                    if (status == "created" || status == "deduped") {
                        postDao.deleteBySha("pending-${c.clientId}")
                        file.delete()
                        true
                    } else false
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

    private suspend fun uploadFile(file: File): String {
        val mime = when (file.extension.lowercase()) {
            "jpg", "jpeg" -> "image/jpeg"
            "png" -> "image/png"
            "gif" -> "image/gif"
            "webp" -> "image/webp"
            "mp4" -> "video/mp4"
            "webm" -> "video/webm"
            else -> "application/octet-stream"
        }
        val part = MultipartBody.Part.createFormData(
            "content", file.name, file.asRequestBody(mime.toMediaType()),
        )
        return api.upload(part).token
    }
}

internal suspend fun NekoBooruApi.pushOne(change: PushChangeDto): String? =
    push(PushRequestDto(listOf(change))).results.firstOrNull()?.status
