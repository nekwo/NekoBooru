package com.nekobooru.app.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Upsert
import kotlinx.coroutines.flow.Flow

@Dao
interface PostDao {
    @Query("SELECT * FROM posts WHERE deleted = 0 AND deletedAt IS NULL ORDER BY createdAt DESC")
    fun observeVisible(): Flow<List<PostEntity>>

    @Query("SELECT * FROM posts WHERE sha256 = :sha")
    fun observeBySha(sha: String): Flow<PostEntity?>

    @Query("UPDATE posts SET tags = :tags, safety = :safety, dirty = 1 WHERE sha256 = :sha")
    suspend fun updateMeta(sha: String, tags: String, safety: String)

    @Upsert
    suspend fun upsert(posts: List<PostEntity>)

    @Upsert
    suspend fun upsertOne(post: PostEntity)

    @Query("DELETE FROM posts WHERE sha256 = :sha")
    suspend fun deleteBySha(sha: String)

    @Query("UPDATE posts SET deleted = 1 WHERE sha256 = :sha")
    suspend fun markDeleted(sha: String)

    /** Until the server tells of them again. */
    @Query("UPDATE posts SET deleted = 1 WHERE inServerLibrary = 1")
    suspend fun hideServerLibrary()

    @Query("UPDATE posts SET deleted = 0 WHERE sha256 = :sha")
    suspend fun unmarkDeleted(sha: String)

    @Query("UPDATE posts SET isFavorited = :favorited WHERE sha256 = :sha")
    suspend fun setFavorite(sha: String, favorited: Boolean)

    @Query("SELECT COUNT(*) FROM posts")
    suspend fun count(): Int

    /** Whether the server tells MD5s, and there are posts here without one. */
    @Query(
        "SELECT EXISTS(SELECT 1 FROM posts WHERE md5 IS NOT NULL) AND EXISTS(" +
            "SELECT 1 FROM posts WHERE md5 IS NULL AND serverId IS NOT NULL AND deleted = 0 AND deletedAt IS NULL)"
    )
    suspend fun lacksMd5s(): Boolean

    @Query("SELECT COUNT(*) FROM posts WHERE localOriginalPath IS NOT NULL")
    suspend fun cachedOriginalCount(): Int

    // --- retention (step 7) ---

    @Query("SELECT * FROM posts WHERE deleted = 0 AND deletedAt IS NULL")
    suspend fun allVisible(): List<PostEntity>

    /** What is deleted on the server as well; a deletion made here first has to be sent. */
    @Query(
        "SELECT * FROM posts WHERE (deleted = 1 OR deletedAt IS NOT NULL) " +
            "AND sha256 NOT IN (SELECT sha256 FROM pending_changes WHERE sha256 IS NOT NULL)"
    )
    suspend fun allDeleted(): List<PostEntity>

    @Query("SELECT * FROM posts WHERE sha256 = :sha")
    suspend fun getBySha(sha: String): PostEntity?

    /** Lightweight projection of the local-only cache columns, keyed by sha. */
    @Query("SELECT sha256, localThumbPath, localOriginalPath, lastAccessedAt FROM posts")
    suspend fun localPaths(): List<PostLocalPaths>

    @Query("UPDATE posts SET localOriginalPath = :path WHERE sha256 = :sha")
    suspend fun setLocalOriginal(sha: String, path: String?)

    @Query("UPDATE posts SET localThumbPath = :path WHERE sha256 = :sha")
    suspend fun setLocalThumb(sha: String, path: String?)

    @Query("UPDATE posts SET lastAccessedAt = :ts WHERE sha256 = :sha")
    suspend fun touchAccess(sha: String, ts: Long)
}

@Dao
interface PoolDao {
    @Query("SELECT * FROM pools WHERE deleted = 0 ORDER BY name COLLATE NOCASE ASC")
    fun observeVisible(): Flow<List<PoolEntity>>

    @Query("SELECT * FROM pools WHERE uuid = :uuid")
    fun observeByUuid(uuid: String): Flow<PoolEntity?>

    @Query("SELECT * FROM pools WHERE uuid = :uuid")
    suspend fun getByUuid(uuid: String): PoolEntity?

    @Query("SELECT * FROM pools WHERE deleted = 0")
    suspend fun getAll(): List<PoolEntity>

    @Upsert
    suspend fun upsert(pool: PoolEntity)

    @Query("DELETE FROM pools WHERE uuid = :uuid")
    suspend fun deleteByUuid(uuid: String)

    @Query("UPDATE pools SET deleted = 1 WHERE uuid = :uuid")
    suspend fun markDeleted(uuid: String)
}

@Dao
interface SyncStateDao {
    @Query("SELECT * FROM sync_state WHERE id = 0")
    suspend fun get(): SyncStateEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun setState(state: SyncStateEntity)

    /** Have the next sync ask for everything again. */
    @Query("UPDATE sync_state SET cursor = 0")
    suspend fun startOver()
}

@Dao
interface OutboxDao {
    @Insert
    suspend fun insert(change: PendingChangeEntity): Long

    @Query("SELECT * FROM pending_changes ORDER BY id ASC")
    suspend fun all(): List<PendingChangeEntity>

    /** The one to send after [id], in the order they were made. */
    @Query("SELECT * FROM pending_changes WHERE id > :id AND stopped = 0 ORDER BY id LIMIT 1")
    suspend fun next(id: Long): PendingChangeEntity?

    @Query("UPDATE pending_changes SET uploadId = :uploadId, jobId = :jobId WHERE id = :id")
    suspend fun setUnderWay(id: Long, uploadId: String?, jobId: String?)

    @Query("UPDATE pending_changes SET problem = :problem, stopped = :stopped WHERE id = :id")
    suspend fun setProblem(id: Long, problem: String?, stopped: Boolean)

    @Query("UPDATE pending_changes SET library = :library WHERE id = :id")
    suspend fun setLibrary(id: Long, library: String?)

    @Query("SELECT * FROM pending_changes WHERE problem IS NOT NULL ORDER BY id")
    fun observeProblems(): Flow<List<PendingChangeEntity>>

    @Query("SELECT COUNT(*) FROM pending_changes")
    suspend fun count(): Int

    /** The changes of the same post or pool that this one was made after. */
    @Query("DELETE FROM pending_changes WHERE id < :id AND type = :type AND (sha256 = :sha256 OR uuid = :uuid)")
    suspend fun deleteEarlier(id: Long, type: String, sha256: String?, uuid: String?)

    @Query("DELETE FROM pending_changes WHERE id = :id")
    suspend fun delete(id: Long)
}
