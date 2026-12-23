package com.nekobooru.app.data

import androidx.room.withTransaction
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PendingChangeEntity
import com.nekobooru.app.data.db.PoolEntity
import com.nekobooru.app.data.db.PostEntity
import com.nekobooru.app.data.db.SyncStateEntity
import kotlinx.serialization.json.decodeFromJsonElement

/** Brings what changed on the server into the library on this device. */
class SyncPull(private val db: NekoDatabase, private val api: NekoBooruApi) {
    private val postDao = db.postDao()
    private val poolDao = db.poolDao()
    private val outboxDao = db.outboxDao()
    private val syncDao = db.syncStateDao()

    /** Pull all changes since the saved cursor into the local DB. */
    suspend fun pull() {
        val state = pullFrom(syncDao.get() ?: SyncStateEntity())
        // The server works out the MD5s of older posts by and by, without calling the posts changed,
        // and before its update it told none. So ask for everything again, once a day until all are here.
        if (System.currentTimeMillis() - state.startedOverAt > DAY_MS && postDao.lacksMd5s()) {
            pullFrom(state.copy(cursor = 0))
        }
    }

    private suspend fun pullFrom(start: SyncStateEntity): SyncStateEntity {
        var state = if (start.cursor > 0) start else start.copy(startedOverAt = System.currentTimeMillis())
        while (true) {
            val resp = api.getChanges(since = state.cursor, limit = 500)
            if (resp.serverLibrary != state.serverLibrary) {
                // Another one is the server library now, or none, or the server has only now begun to tell of it.
                state = state.copy(cursor = 0, serverLibrary = resp.serverLibrary, startedOverAt = System.currentTimeMillis())
                db.withTransaction {
                    postDao.hideServerLibrary()
                    syncDao.setState(state)
                }
                continue
            }
            state = state.copy(cursor = resp.cursor)
            db.withTransaction {
                applyChanges(resp.changes)
                syncDao.setState(state)
            }
            if (!resp.hasMore) return state
        }
    }

    private suspend fun applyChanges(changes: List<SyncChange>) {
        val queued = outboxDao.all()
        // Preserve local-only cache columns across upserts (an upsert replaces the
        // whole row, which would otherwise wipe cached thumb/original paths and
        // force a re-download every sync).
        val localPaths = postDao.localPaths().associateBy { it.sha256 }
        val toUpsert = mutableListOf<PostEntity>()
        for (ch in changes) {
            when (ch.type) {
                "post" -> {
                    if (ch.op == "delete") {
                        postDao.markDeleted(ch.key)
                    } else if (ch.data != null) {
                        val dto = ApiFactory.json.decodeFromJsonElement<PostDto>(ch.data)
                        val local = localPaths[dto.sha256]
                        toUpsert += dto.toEntity().copy(
                            localThumbPath = local?.localThumbPath,
                            localOriginalPath = local?.localOriginalPath,
                            lastAccessedAt = local?.lastAccessedAt ?: 0,
                        ).withQueued(queued.filter { it.sha256 == dto.sha256 })
                    }
                }
                "favorite" -> if (queued.none { it.type == "favorite" && it.sha256 == ch.key }) {
                    postDao.setFavorite(ch.key, ch.op == "upsert")
                }
                "pool" -> {
                    if (ch.op == "delete") {
                        poolDao.deleteByUuid(ch.key)
                    } else if (ch.data != null) {
                        val dto = ApiFactory.json.decodeFromJsonElement<PoolSyncDto>(ch.data)
                        val local = poolDao.getByUuid(dto.uuid)
                        // Don't clobber a locally dirty pool with the server copy;
                        // our queued push will reconcile it (client edit wins).
                        if (local?.dirty != true) {
                            poolDao.upsert(
                                PoolEntity(
                                    uuid = dto.uuid,
                                    serverId = dto.id,
                                    name = dto.name,
                                    description = dto.description,
                                    createdAt = dto.createdAt,
                                    updatedAt = dto.updatedAt,
                                    postSha256sCsv = PoolEntity.csv(dto.postSha256s),
                                    dirty = false,
                                    deleted = false,
                                )
                            )
                        }
                    }
                }
                // tags / notes / comments: niche on a phone, deferred
                else -> Unit
            }
        }
        if (toUpsert.isNotEmpty()) postDao.upsert(toUpsert)
    }

    private companion object {
        const val DAY_MS = 24 * 60 * 60 * 1000L
    }
}

/** The post as the server has it, with what was changed here and has not been sent yet. */
private fun PostEntity.withQueued(changes: List<PendingChangeEntity>): PostEntity =
    changes.fold(this) { post, change ->
        when {
            change.type == "favorite" -> post.copy(isFavorited = change.op == "upsert")
            change.type != "post" -> post
            change.op == "delete" -> post.copy(deleted = true)
            else -> post.copy(tags = change.tags, safety = change.safety, dirty = true)
        }
    }

private fun PostDto.toEntity(): PostEntity = PostEntity(
    sha256 = sha256,
    md5 = md5,
    serverId = id,
    filename = filename,
    originalName = originalName,
    extension = extension,
    fileSize = fileSize,
    width = width,
    height = height,
    duration = duration,
    safety = safety,
    source = source,
    createdAt = createdAt,
    updatedAt = updatedAt,
    deletedAt = deletedAt,
    tags = tags.joinToString(" "),
    isFavorited = isFavorited,
    thumbUrl = thumbUrl,
    contentUrl = contentUrl,
    inServerLibrary = inServerLibrary == true,
)
