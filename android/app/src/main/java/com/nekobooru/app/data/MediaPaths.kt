package com.nekobooru.app.data

import android.content.Context
import android.net.Uri
import java.io.File

/**
 * Where cached media is kept on the device. Thumbnails are found by file name
 * (see [ThumbCache], no DB column) so caching them doesn't churn the gallery's
 * live query — the UI just checks whether the file exists.
 */
object MediaPaths {
    // NOTE: these must NOT touch the filesystem (no mkdirs), because the grid
    // calls them on every item while scrolling. Creating the dirs is the
    // writer's job (ThumbCache.save, RetentionManager).
    fun thumbs(context: Context): ThumbCache = ThumbCache(File(context.filesDir, "thumbs"))

    fun originalsDir(context: Context): File = File(context.filesDir, "originals")

    /** New posts that the server does not have yet. */
    fun pendingDir(context: Context): File = File(context.filesDir, "pending")

    /**
     * Turn a stored original path into a Uri: a ``content://`` string (user's
     * chosen folder) is parsed as-is; anything else is treated as a file path.
     */
    fun toUri(path: String): Uri =
        if (path.startsWith("content://")) Uri.parse(path) else Uri.fromFile(File(path))

    fun isContentUri(path: String): Boolean = path.startsWith("content://")
}
