package com.nekobooru.app.data

import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PendingChangeEntity
import com.nekobooru.app.data.db.PoolEntity
import com.nekobooru.app.data.db.PostEntity
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import java.io.File
import java.time.Instant
import java.util.UUID

/**
 * The library on this device, as the screens read and change it. A change is made
 * here at once and queued for the server ([SyncPush] sends it, [SyncPull] brings
 * what changed there).
 */
class SyncRepository(db: NekoDatabase) {

    val postDao = db.postDao()
    val poolDao = db.poolDao()
    val outboxDao = db.outboxDao()

    /** Distinct tags across the cached library, ordered by frequency (for autocomplete). */
    fun observeAllTags(): Flow<List<String>> = postDao.observeVisible().map { posts ->
        val counts = HashMap<String, Int>()
        posts.forEach { p -> p.tagList.forEach { t -> counts[t] = (counts[t] ?: 0) + 1 } }
        counts.entries
            .sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy { it.key })
            .map { it.key }
    }

    /**
     * Queue a newly added post: store the media in a stable local file, add an
     * outbox entry, and insert a placeholder post (keyed ``pending-<clientId>``)
     * so it shows in the gallery immediately, even offline.
     */
    suspend fun enqueueNewPost(
        clientId: String,
        file: File,
        tags: List<String>,
        safety: String,
        source: String?,
    ) {
        val tagStr = tags.joinToString(" ")
        outboxDao.insert(
            PendingChangeEntity(
                type = "post",
                op = "upsert",
                clientId = clientId,
                localMediaPath = file.absolutePath,
                tags = tagStr,
                safety = safety,
                source = source,
            )
        )
        val now = Instant.now().toString()
        postDao.upsertOne(
            PostEntity(
                sha256 = "pending-$clientId",
                serverId = null,
                filename = file.name,
                extension = "." + file.extension.lowercase(),
                fileSize = file.length(),
                width = null, height = null, duration = null,
                safety = safety,
                source = source,
                createdAt = now,
                updatedAt = now,
                deletedAt = null,
                tags = tagStr,
                isFavorited = false,
                thumbUrl = "",
                contentUrl = "",
                dirty = true,
                deleted = false,
                localMediaPath = file.absolutePath,
            )
        )
    }

    /** The new posts that the server did not take, by their placeholder's key. */
    fun observeProblems(): Flow<Map<String, PendingChangeEntity>> =
        outboxDao.observeProblems().map { changes -> changes.associateBy { it.placeholder } }

    /** Send it again although the server refused it for good. */
    suspend fun tryAgain(refused: PendingChangeEntity) =
        outboxDao.setProblem(refused.id, null, stopped = false)

    /** Give up on a new post: it goes from this phone, with the copy of its file. */
    suspend fun discard(refused: PendingChangeEntity) {
        outboxDao.delete(refused.id)
        postDao.deleteBySha(refused.placeholder)
        refused.localMediaPath?.let { File(it).delete() }
    }

    /** Edit tags/safety of an existing (synced) post; applies locally + queues. */
    suspend fun enqueueEdit(sha: String, tags: List<String>, safety: String) {
        val tagStr = tags.joinToString(" ")
        postDao.updateMeta(sha, tagStr, safety)
        outboxDao.insert(
            PendingChangeEntity(
                type = "post", op = "upsert", clientId = UUID.randomUUID().toString(),
                sha256 = sha, tags = tagStr, safety = safety,
            )
        )
    }

    /** Soft-delete a post locally + queue the deletion to propagate as a tombstone. */
    suspend fun enqueueDelete(sha: String) {
        postDao.markDeleted(sha)
        outboxDao.insert(
            PendingChangeEntity(
                type = "post", op = "delete", clientId = UUID.randomUUID().toString(),
                sha256 = sha,
            )
        )
    }

    /** Toggle favorite locally + queue. */
    suspend fun enqueueFavorite(sha: String, favorited: Boolean) {
        postDao.setFavorite(sha, favorited)
        outboxDao.insert(
            PendingChangeEntity(
                type = "favorite", op = if (favorited) "upsert" else "delete",
                clientId = UUID.randomUUID().toString(), sha256 = sha,
            )
        )
    }

    /**
     * Create or update a pool locally (marking it dirty) and queue the change.
     * Pass the full ordered member list; the server reconciles membership to it.
     */
    suspend fun enqueuePoolUpsert(
        uuid: String,
        name: String,
        description: String?,
        members: List<String>,
    ) {
        val existing = poolDao.getByUuid(uuid)
        val now = Instant.now().toString()
        poolDao.upsert(
            PoolEntity(
                uuid = uuid,
                serverId = existing?.serverId,
                name = name,
                description = description,
                createdAt = existing?.createdAt ?: now,
                updatedAt = now,
                postSha256sCsv = PoolEntity.csv(members),
                dirty = true,
                deleted = false,
            )
        )
        outboxDao.insert(
            PendingChangeEntity(
                type = "pool", op = "upsert", clientId = UUID.randomUUID().toString(),
                uuid = uuid, name = name, description = description,
                postSha256sCsv = PoolEntity.csv(members),
            )
        )
    }

    /** Add a post to a pool (creating the pool if it doesn't exist) + queue. */
    suspend fun addPostToPool(uuid: String, sha: String) {
        val pool = poolDao.getByUuid(uuid) ?: return
        if (sha in pool.postSha256s) return
        enqueuePoolUpsert(uuid, pool.name, pool.description, pool.postSha256s + sha)
    }

    /** Soft-delete a pool locally + queue the deletion. */
    suspend fun enqueuePoolDelete(uuid: String) {
        poolDao.markDeleted(uuid)
        outboxDao.insert(
            PendingChangeEntity(
                type = "pool", op = "delete", clientId = UUID.randomUUID().toString(),
                uuid = uuid,
            )
        )
    }
}
