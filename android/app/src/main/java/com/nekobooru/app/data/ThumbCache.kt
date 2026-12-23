package com.nekobooru.app.data

import com.nekobooru.app.data.db.PostEntity
import java.io.File
import java.io.IOException
import java.io.InputStream

/**
 * The thumbnails kept in [dir], one per post. The server adds ``?v=N`` to a
 * post's thumbUrl each time it makes the thumbnail again; the file is named
 * after that version (``<sha>.jpg`` when never remade), so a file is known to be
 * out of date without a DB column.
 */
class ThumbCache(private val dir: File) {
    /** The kept thumbnail, if it is the one the server has now. */
    fun current(post: PostEntity): File? = file(post, version(post)).takeIf { it.exists() }

    /** The thumbnail from before the server made it again, for when the server cannot be reached. */
    fun older(post: PostEntity): File? = olderFiles(post).firstOrNull { it.exists() }

    /** Keep [picture] as the post's thumbnail, in place of an older one. Nothing changes if it breaks off. */
    fun save(post: PostEntity, picture: InputStream) {
        dir.mkdirs()
        val file = file(post, version(post))
        val partial = File(dir, "${file.name}.part")
        try {
            partial.outputStream().use { picture.copyTo(it) }
            if (!partial.renameTo(file)) throw IOException("Could not save ${file.name}")
        } finally {
            partial.delete()
        }
        olderFiles(post).forEach { it.delete() }
    }

    /** Forget the post's thumbnail, however old. */
    fun remove(post: PostEntity) = (version(post) downTo 0).forEach { file(post, it).delete() }

    fun clear() {
        dir.deleteRecursively()
    }

    private fun version(post: PostEntity): Int =
        post.thumbUrl.substringAfter("?v=", "").toIntOrNull()?.coerceAtLeast(0) ?: 0

    private fun olderFiles(post: PostEntity): Sequence<File> =
        (version(post) - 1 downTo 0).asSequence().map { file(post, it) }

    private fun file(post: PostEntity, version: Int): File =
        File(dir, if (version == 0) "${post.sha256}.jpg" else "${post.sha256}.v$version.jpg")
}
