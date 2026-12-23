package com.nekobooru.app.data

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import androidx.documentfile.provider.DocumentFile
import coil.Coil
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PostEntity
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest

/**
 * Mirrors the library offline per the [OfflinePolicy]. Thumbnails for every
 * synced post are always cached (small) so the whole gallery browses offline;
 * this also keeps the N most-recent posts' full-resolution originals (or all of
 * them, for EVERYTHING) under ``filesDir/originals``, evicting the rest.
 * Best-effort: failures are swallowed so a flaky download never breaks a sync.
 */
class RetentionManager(context: Context, db: NekoDatabase = NekoDatabase.get(context)) {
    private val appContext = context.applicationContext
    private val postDao = db.postDao()
    private val originalsDir = MediaPaths.originalsDir(appContext)
    private val thumbs = MediaPaths.thumbs(appContext)

    /** Remove the thumbnail and the original of every post that was deleted. */
    suspend fun removeDeleted() = withContext(Dispatchers.IO) {
        for (post in postDao.allDeleted()) {
            thumbs.remove(post)
            if (post.localOriginalPath != null) evict(post)
        }
    }

    /** Remove every file that came with the library or waits to be sent, also from the folder the user chose. */
    suspend fun forgetEverything() = withContext(Dispatchers.IO) {
        removeHalfCopies()
        for (kept in postDao.localPaths()) kept.localOriginalPath?.let { removeFile(it, kept.sha256) }
        originalsDir.deleteRecursively()
        thumbs.clear()
        MediaPaths.pendingDir(appContext).deleteRecursively()
        Coil.imageLoader(appContext).run {
            memoryCache?.clear()
            diskCache?.clear()
        }
    }

    /**
     * Run the offline-cache pass after a successful pull.
     *
     * Eviction is cheap and always runs. The downloads (thumbnails + originals)
     * only happen when [downloadOriginals] is true — i.e. from the background
     * [com.nekobooru.app.sync.SyncJob] — so the interactive "Sync" button
     * never blocks on caching hundreds of files. The gallery falls back to server
     * thumbnails until the background pass has cached them.
     */
    suspend fun run(
        serverUrl: String,
        policy: OfflinePolicy,
        downloadOriginals: Boolean,
    ) = withContext(Dispatchers.IO) {
        removeHalfCopies()
        val posts = postDao.allVisible().filter { !it.sha256.startsWith("pending-") }

        // Which posts keep their original: the N most recent (by createdAt), or all.
        val keep = if (policy.limit == null) posts
        else posts.sortedByDescending { it.createdAt ?: "" }.take(policy.limit)
        val keepShas = keep.mapTo(HashSet()) { it.sha256 }

        // Evict originals that fall outside the window (cheap; always runs).
        posts.forEach { if (it.sha256 !in keepShas && it.localOriginalPath != null) evict(it) }

        if (!downloadOriginals) return@withContext
        try {
            cacheThumbnails(serverUrl, posts)   // offline gallery
            downloadOriginals(serverUrl, keep)  // full-res mirror per policy
        } finally {
            SyncProgress.clear()
        }
    }

    /**
     * Ensure the original for [sha] is cached locally, downloading it if needed.
     * Returns the local path or null. Used for on-demand viewing (the next sync
     * may evict it again if it's outside the offline window).
     */
    suspend fun fetchOriginal(serverUrl: String, sha: String): String? = withContext(Dispatchers.IO) {
        val post = postDao.getBySha(sha) ?: return@withContext null
        if (post.sha256.startsWith("pending-")) return@withContext post.localMediaPath
        val path = ensureDownloaded(serverUrl, post, exportTree())
        postDao.touchAccess(sha, System.currentTimeMillis())
        path
    }

    /**
     * Download the thumbnails that are missing or that the server has made again.
     * Deliberately does NOT touch the DB — the UI looks for the file — so caching
     * hundreds of thumbs doesn't re-fire the gallery's live query (which made
     * scrolling lag).
     */
    private suspend fun cacheThumbnails(serverUrl: String, posts: List<PostEntity>) {
        val api = ApiFactory.create(serverUrl, AppSettings(appContext).apiToken)
        val missing = posts.filter { it.thumbUrl.isNotBlank() && thumbs.current(it) == null }
        var done = 0
        for (post in missing) {
            try {
                val url = ApiFactory.absoluteUrl(serverUrl, post.thumbUrl)
                api.download(url).byteStream().use { thumbs.save(post, it) }
            } catch (e: Exception) {
                // Leave it for the next sync; the server thumbnail is still used meanwhile.
            }
            SyncProgress.report("Caching thumbnails", ++done, missing.size)
        }
    }

    /** Download the in-window originals that aren't cached yet, reporting progress. */
    private suspend fun downloadOriginals(serverUrl: String, keep: List<PostEntity>) {
        val tree = exportTree()
        val missing = keep.filter {
            it.contentUrl.isNotBlank() && !isCached(it.localOriginalPath)
        }
        var done = 0
        for (post in missing) {
            ensureDownloaded(serverUrl, post, tree)
            SyncProgress.report("Saving originals", ++done, missing.size)
        }
    }

    /**
     * Download the original if not already present; returns a file path or a
     * ``content://`` URI string depending on whether a user storage folder is set.
     */
    private suspend fun ensureDownloaded(
        serverUrl: String,
        post: PostEntity,
        tree: DocumentFile?,
    ): String? = oneAtATime(post.sha256) {
        val known = postDao.getBySha(post.sha256)?.localOriginalPath
        when {
            isCached(known) -> known
            post.contentUrl.isBlank() -> null
            else -> try {
                // The copy of now may get the address of one that the person has removed.
                if (known != null) postDao.setLocalOriginal(post.sha256, null)
                val file = download(serverUrl, post)
                // A folder that does not take it is no reason to do without it.
                val path = tree?.let { moveIntoFolder(post, file, it) }
                    ?: file.path.also { postDao.setLocalOriginal(post.sha256, it) }
                // The library may have been taken off this phone meanwhile, see forgetEverything().
                path.takeIf { postDao.getBySha(post.sha256) != null || !removeFile(it, post.sha256) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                null
            }
        }
    }

    /** The whole file or, when it breaks off, none. */
    private suspend fun download(serverUrl: String, post: PostEntity): File {
        val body = ApiFactory.create(serverUrl, AppSettings(appContext).apiToken)
            .download(ApiFactory.absoluteUrl(serverUrl, post.contentUrl))
        originalsDir.mkdirs()
        val file = File(originalsDir, post.sha256 + (post.extension ?: ""))
        val partial = File(file.path + PARTIAL)
        try {
            body.byteStream().use { input -> partial.outputStream().use { input.copyTo(it) } }
            if (!partial.renameTo(file)) throw IOException("Could not save ${file.name}")
        } finally {
            partial.delete()
        }
        return file
    }

    /**
     * Move an original into the user's folder, where any app can open it. Returns its URI there; null
     * when the folder does not take it, which leaves [file] where it is and nothing in the folder. A note
     * says where the copy is until it is whole, for [removeHalfCopies] in case the app is killed on the way.
     */
    private suspend fun moveIntoFolder(post: PostEntity, file: File, folder: DocumentFile): String? {
        val name = post.filename?.takeIf { it.isNotBlank() } ?: file.name
        val copy = folder.createFile(mimeFor(post.extension), name)?.uri ?: return null
        val note = File(file.path + NOTE)
        try {
            note.writeText(copy.toString())
            val out = appContext.contentResolver.openOutputStream(copy) ?: throw IOException("Could not write $name")
            out.use { file.inputStream().use { input -> input.copyTo(it) } }
        } catch (e: Exception) {
            if (removeCopy(copy, file)) note.delete()
            return null
        }
        postDao.setLocalOriginal(post.sha256, copy.toString())
        note.delete()
        file.delete()
        return copy.toString()
    }

    /** Remove what is left of downloads and copies that were under way when the app was killed. */
    private suspend fun removeHalfCopies() {
        for (left in originalsDir.listFiles().orEmpty()) {
            if (!left.name.endsWith(NOTE) && !left.name.endsWith(PARTIAL)) continue
            val sha256 = left.name.substringBefore('.')
            oneAtATime(sha256) {
                if (left.name.endsWith(PARTIAL)) left.delete()
                else if (left.exists()) {
                    val file = File(left.path.removeSuffix(NOTE))
                    val copy = left.readText()
                    val kept = postDao.getBySha(sha256)?.localOriginalPath
                    if (kept == copy || removeCopy(Uri.parse(copy), file)) {
                        if (kept != file.path) file.delete()
                        left.delete()
                    }
                }
            }
        }
    }

    /**
     * Take a copy of [file] that did not get whole out of the user's folder. By now something of theirs may
     * be in its place, so it goes only if it is a beginning of ours. False when it could not be removed.
     */
    private fun removeCopy(copy: Uri, file: File): Boolean = try {
        val ours = file.exists() && appContext.contentResolver.openInputStream(copy)?.use { isBeginningOf(it, file) } == true
        !ours || DocumentsContract.deleteDocument(appContext.contentResolver, copy)
    } catch (e: FileNotFoundException) {
        true
    } catch (e: Exception) {
        false
    }

    private suspend fun evict(post: PostEntity) {
        if (removeFile(post.localOriginalPath ?: return, post.sha256)) postDao.setLocalOriginal(post.sha256, null)
    }

    private fun removeFile(path: String, sha256: String): Boolean =
        if (path.startsWith("content://")) removeFromFolder(Uri.parse(path), sha256)
        else !File(path).exists() || File(path).delete()

    /**
     * Delete the original we wrote into the folder the user chose. It is their folder: they may have
     * put a file of their own in its place since, so only the very same file goes. False when it is
     * still there and could not be removed.
     */
    private fun removeFromFolder(file: Uri, sha256: String): Boolean = try {
        val ours = appContext.contentResolver.openInputStream(file)?.use { sha256Of(it) } == sha256
        !ours || DocumentsContract.deleteDocument(appContext.contentResolver, file)
    } catch (e: FileNotFoundException) {
        true
    } catch (e: Exception) {
        false
    }

    /**
     * Move every app-private original into the user's chosen folder (copy then
     * delete the private file, repointing the DB at the new ``content://`` URI).
     * Returns the number moved. No-op if no folder is set.
     */
    suspend fun migrateToExportFolder(): Int = withContext(Dispatchers.IO) {
        val tree = exportTree() ?: return@withContext 0
        val candidates = postDao.allVisible().filter {
            val p = it.localOriginalPath
            p != null && !p.startsWith("content://") && File(p).exists()
        }
        var count = 0
        try {
            candidates.forEachIndexed { i, post ->
                val moved = oneAtATime(post.sha256) { moveIntoFolder(post, File(post.localOriginalPath!!), tree) }
                if (moved != null) count++
                SyncProgress.report("Moving to folder", i + 1, candidates.size)
            }
        } finally {
            SyncProgress.clear()
        }
        count
    }

    /** The user's chosen storage folder, if any (writable). */
    private fun exportTree(): DocumentFile? {
        val uri = AppSettings(appContext).exportTreeUri ?: return null
        return runCatching { DocumentFile.fromTreeUri(appContext, Uri.parse(uri)) }
            .getOrNull()?.takeIf { it.canWrite() }
    }

    /** True if the original at [path] (file path or content URI) is present. */
    private fun isCached(path: String?): Boolean {
        if (path == null) return false
        return if (path.startsWith("content://"))
            runCatching { DocumentFile.fromSingleUri(appContext, Uri.parse(path))?.exists() == true }
                .getOrDefault(false)
        else File(path).exists()
    }

    private fun mimeFor(ext: String?): String = when (ext?.lowercase()) {
        ".jpg", ".jpeg" -> "image/jpeg"
        ".png" -> "image/png"
        ".gif" -> "image/gif"
        ".webp" -> "image/webp"
        ".mp4" -> "video/mp4"
        ".webm" -> "video/webm"
        else -> "application/octet-stream"
    }

    private companion object {
        const val PARTIAL = ".part"
        const val NOTE = ".into"

        private val turns = Array(16) { Mutex() }

        /** The background and a screen may want the same original at once; the second finds what the first got. */
        suspend fun <T> oneAtATime(sha256: String, work: suspend () -> T): T =
            turns[sha256.hashCode() and 15].withLock { work() }
    }
}

private fun isBeginningOf(part: InputStream, file: File): Boolean = file.inputStream().buffered().use { whole ->
    part.buffered().let { some -> generateSequence { some.read().takeIf { it >= 0 } }.all { it == whole.read() } }
}

internal fun sha256Of(content: InputStream): String {
    val digest = MessageDigest.getInstance("SHA-256")
    val buffer = ByteArray(256 * 1024)
    while (true) {
        val read = content.read(buffer)
        if (read < 0) break
        digest.update(buffer, 0, read)
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
}
