package com.nekobooru.app.data

import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PoolEntity
import com.nekobooru.app.data.db.PostEntity
import com.nekobooru.app.data.db.SyncStateEntity
import kotlinx.serialization.json.decodeFromJsonElement

/** Brings what changed on the server into the library on this device. */
class SyncPull(db: NekoDatabase, private val api: NekoBooruApi) {
    private val postDao = db.postDao()
    private val poolDao = db.poolDao()
    private val syncDao = db.syncStateDao()

    /** Pull all changes since the saved cursor into the local DB. */
    suspend fun pull() {
        var cursor = syncDao.getCursor() ?: 0L

        while (true) {
            val resp = api.getChanges(since = cursor, limit = 500)
            applyChanges(resp.changes)
            cursor = resp.cursor
            syncDao.setState(SyncStateEntity(id = 0, cursor = cursor))
            if (!resp.hasMore) break
        }
    }

    private suspend fun applyChanges(changes: List<SyncChange>) {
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
                        )
                    }
                }
                "favorite" -> postDao.setFavorite(ch.key, ch.op == "upsert")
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
}

private fun PostDto.toEntity(): PostEntity = PostEntity(
    sha256 = sha256,
    serverId = id,
    filename = filename,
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
)
