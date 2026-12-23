package com.nekobooru.app.data.db

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.PrimaryKey

/**
 * Local mirror of a server post. Keyed by sha256 (the cross-device stable id).
 * Some columns (dirty/deleted/localMediaPath) support later offline-write steps
 * and are unused by the read-only pull in this increment.
 */
@Entity(tableName = "posts")
data class PostEntity(
    @PrimaryKey val sha256: String,
    val serverId: Int?,
    val filename: String?,
    val extension: String?,
    val fileSize: Long,
    val width: Int?,
    val height: Int?,
    val duration: Double?,
    val safety: String,
    val source: String?,
    val createdAt: String?,
    val updatedAt: String?,
    val deletedAt: String?,
    val tags: String,          // space-separated tag names
    val isFavorited: Boolean,
    val thumbUrl: String,
    val contentUrl: String,
    // local-only fields (future increments)
    val dirty: Boolean = false,
    val deleted: Boolean = false,
    val localMediaPath: String? = null,
    // offline cache: thumbnail is always cached on sync; the (large) original is
    // cached per the retention policy. lastAccessedAt drives LRU eviction.
    val localThumbPath: String? = null,
    val localOriginalPath: String? = null,
    val lastAccessedAt: Long = 0,
    // For the search. The MD5 is null until the server has told it, and "" when it cannot read the file.
    val md5: String? = null,
    val originalName: String? = null,
    /** This account added it to the library that everyone on the server sees. */
    @ColumnInfo(defaultValue = "0") val inServerLibrary: Boolean = false,
) {
    val isVideo: Boolean get() = extension == ".mp4" || extension == ".webm"
    val tagList: List<String> get() = if (tags.isBlank()) emptyList() else tags.split(" ")
}

/**
 * Local mirror of a server pool, keyed by uuid (the cross-device stable id).
 * Membership is stored as an ordered CSV of post sha256s (mirrors the server's
 * ``postSha256s``). ``dirty`` marks a locally-changed pool awaiting push.
 */
@Entity(tableName = "pools")
data class PoolEntity(
    @PrimaryKey val uuid: String,
    val serverId: Int?,
    val name: String,
    val description: String?,
    val createdAt: String?,
    val updatedAt: String?,
    val postSha256sCsv: String,   // ordered, comma-separated sha256s
    val dirty: Boolean = false,
    val deleted: Boolean = false,
) {
    val postSha256s: List<String>
        get() = if (postSha256sCsv.isBlank()) emptyList() else postSha256sCsv.split(",")

    companion object {
        fun csv(shas: List<String>): String = shas.filter { it.isNotBlank() }.joinToString(",")
    }
}

/** Projection of a post's local-only cache columns (see PostDao.localPaths). */
data class PostLocalPaths(
    val sha256: String,
    val localThumbPath: String?,
    val localOriginalPath: String?,
    val lastAccessedAt: Long,
)

/** Single-row table: whose library is on this phone, and how much of it. */
@Entity(tableName = "sync_state")
data class SyncStateEntity(
    @PrimaryKey val id: Int = 0,
    val cursor: Long = 0,
    /** When everything was last asked for from the start. */
    @ColumnInfo(defaultValue = "0") val startedOverAt: Long = 0,
    // The account whose library this is (see SignIn); null until the first sync that could ask.
    val server: String? = null,
    val serverKey: String? = null,
    val accountId: Int? = null,
    val accountName: String? = null,
    /** The library that everyone there sees, whose posts by this account are here too. */
    val serverLibrary: String? = null,
)

/**
 * Outbox of changes made while offline, to be pushed when the server is
 * reachable. This increment uses it for newly added posts (op=upsert with a
 * local media file); edits/deletes reuse it in the next increment.
 */
@Entity(tableName = "pending_changes")
data class PendingChangeEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val type: String,                 // "post" | "favorite" | "pool"
    val op: String,                   // "upsert" | "delete"
    val clientId: String,             // stable client id for a new post
    val sha256: String? = null,       // for edits/deletes of known posts
    val localMediaPath: String? = null, // file to upload for new posts
    val tags: String = "",            // space-separated
    val safety: String = "safe",
    val source: String? = null,
    /**
     * "server" for a change of a post in the server library. A new post is only for "mine", unless the
     * person was told that everyone will see it; then this is null, and the server decides.
     */
    val library: String? = null,
    // pool payload (type == "pool")
    val uuid: String? = null,
    val name: String? = null,
    val description: String? = null,
    val postSha256sCsv: String? = null, // ordered, comma-separated members
    // Where the server has a large file that is on its way, to go on from there.
    val uploadId: String? = null,
    val jobId: String? = null,
    /** Why the server did not take it the last time. */
    val problem: String? = null,
    /** It never will, as far as one can tell, so it is not asked again until the person wants that. */
    @ColumnInfo(defaultValue = "0") val stopped: Boolean = false,
    val createdAt: Long = System.currentTimeMillis(),
) {
    val tagList: List<String> get() = if (tags.isBlank()) emptyList() else tags.split(" ")
    /** The key of the post that stands in for a new one until the server has it. */
    val placeholder: String get() = "pending-$clientId"
    val isNewPost: Boolean get() = type == "post" && op == "upsert" && localMediaPath != null
    /** The key here of the post it is about; null for a pool. */
    val post: String? get() = if (type == "pool") null else sha256 ?: placeholder
    /** What it is about. Of two changes of the same, the later one says all that the earlier one said. */
    val target: String get() = "$type ${uuid ?: post}"
    val poolMembers: List<String>
        get() = postSha256sCsv?.takeIf { it.isNotBlank() }?.split(",") ?: emptyList()
}
