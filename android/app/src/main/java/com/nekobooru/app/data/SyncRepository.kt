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

/** Nothing is shown to everyone on the server without the person having been told: "mine" is refused there. */
fun libraryOfNew(toldEveryoneSees: Boolean): String? = if (toldEveryoneSees) null else "mine"

/** A change that the server did not take, and what the post or pool it is about is called. */
data class RefusedChange(val change: PendingChangeEntity, val name: String?)

/**
 * The library on this device, as the screens read and change it. A change is made
 * here at once and queued for the server ([SyncPush] sends it, [SyncPull] brings
 * what changed there).
 */
class SyncRepository(db: NekoDatabase) {

    val postDao = db.postDao()
    val poolDao = db.poolDao()
    val outboxDao = db.outboxDao()
    private val syncDao = db.syncStateDao()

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
        toldEveryoneSees: Boolean,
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
                library = libraryOfNew(toldEveryoneSees),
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

    /** The changes that the server did not take. */
    fun observeProblems(): Flow<List<RefusedChange>> = outboxDao.observeProblems().map { changes ->
        changes.map { change ->
            RefusedChange(
                change,
                // A new post's file has a name that says nothing.
                if (change.isNewPost) null else change.name ?: change.uuid?.let { poolDao.getByUuid(it)?.name }
                    ?: change.post?.let { postDao.getBySha(it) }?.let { it.originalName ?: it.filename },
            )
        }
    }

    /** Send it again although the server refused it for good; a new post now for everyone, if the person was told so. */
    suspend fun tryAgain(refused: PendingChangeEntity, toldEveryoneSees: Boolean) {
        if (refused.isNewPost) outboxDao.setLibrary(refused.id, libraryOfNew(toldEveryoneSees))
        outboxDao.setProblem(refused.id, null, stopped = false)
    }

    private suspend fun libraryOf(sha: String): String? =
        if (postDao.getBySha(sha)?.inServerLibrary == true) "server" else null

    /**
     * Give up on a change. A new post goes from this phone, with the copy of its file;
     * anything else is to be again what it is on the server, which the next sync asks for.
     */
    suspend fun discard(refused: PendingChangeEntity) {
        outboxDao.delete(refused.id)
        if (refused.isNewPost) {
            postDao.deleteBySha(refused.placeholder)
            refused.localMediaPath?.let { File(it).delete() }
            return
        }
        if (refused.type == "post" && refused.op == "delete") postDao.unmarkDeleted(refused.sha256!!)
        refused.uuid?.let { uuid ->
            val pool = poolDao.getByUuid(uuid)
            if (pool?.serverId == null) poolDao.deleteByUuid(uuid)
            else poolDao.upsert(pool.copy(dirty = false, deleted = false))
        }
        syncDao.startOver()
    }

    /** Edit tags/safety of an existing (synced) post; applies locally + queues. */
    suspend fun enqueueEdit(sha: String, tags: List<String>, safety: String) {
        val tagStr = tags.joinToString(" ")
        postDao.updateMeta(sha, tagStr, safety)
        outboxDao.insert(
            PendingChangeEntity(
                type = "post", op = "upsert", clientId = UUID.randomUUID().toString(),
                sha256 = sha, tags = tagStr, safety = safety, library = libraryOf(sha),
            )
        )
    }

    /** Soft-delete a post locally + queue the deletion to propagate as a tombstone. */
    suspend fun enqueueDelete(sha: String) {
        postDao.markDeleted(sha)
        outboxDao.insert(
            PendingChangeEntity(
                type = "post", op = "delete", clientId = UUID.randomUUID().toString(),
                sha256 = sha, library = libraryOf(sha),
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
                library = libraryOf(sha),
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
