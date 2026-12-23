package com.nekobooru.app.data

import com.nekobooru.app.data.db.PoolEntity
import com.nekobooru.app.data.db.PostEntity
import org.junit.Assert.assertEquals
import org.junit.Test

/** The offline search finds what the server's finds (tests/test_library_reading.py, tests/test_search.py). */
class LibrarySearchTest {
    private val md5 = "5b0a745707109a96fe76320c74aa04ab"
    private val fileMd5 = "0cc175b9c0f1b6a831c399e269772661"
    private val otherMd5 = "92eb5ffee6ae2fec3ad71c777531578f"
    private val posts = listOf(
        post("a", "or_a", width = 1920, isFavorited = true),
        post("b", "or_b miyu_blue_archive", safety = "unsafe"),
        post("c", "or_c", extension = ".gif", filename = "sample_$md5.gif"),
        post("d", "unlisted", safety = "sketchy", md5 = fileMd5, originalName = "sample_$otherMd5.png"),
    )
    private val pools = listOf(
        PoolEntity("uuid", 3, "Pool", null, null, null, postSha256sCsv = PoolEntity.csv(listOf(sha("a"), sha("c")))),
    )

    @Test
    fun `OR joins any number of tags and filters`() = assertFinds(
        "or_a OR or_b" to "ab",
        "or_a OR or_b OR or_c" to "abc",
        "or_a or or_b" to "ab",
        "or_a OR or_b OR or_c -or_b" to "ac",
        "type:gif OR or_a" to "ac",
        "or_a OR or_b or_b OR or_c" to "b",
        // The word filters nothing, so OR has nothing to join.
        "!! OR or_b" to "b",
        "or_a OR sort:date or_b" to "ab",
    )

    @Test
    fun `OR joins negated terms like any other`() = assertFinds(
        "or_a OR -safety:safe" to "abd",
        "-or_a OR or_b" to "bcd",
        "-or_b OR or_b" to "abcd",
        "or_a OR -or_b OR or_c" to "acd",
        "-or_a OR or_b type:gif" to "c",
    )

    @Test
    fun `tags and filters must all match`() = assertFinds(
        "" to "abcd",
        "Miyu" to "b",
        "miyu_(blue_archive)" to "b",
        "or_a or_b" to "",
        "-or_a" to "bcd",
        "safety:safe -fav:true" to "c",
        "width:>=1920" to "a",
        "-width:>=1920" to "", // the others have no width to compare
        "pool:3 -type:gif" to "a",
        md5 to "c",
        "hash:not-a-hash" to "",
    )

    @Test
    fun `a post is found by the MD5 of its file and the one in the name it came with`() = assertFinds(
        fileMd5 to "d",
        "hash:$fileMd5" to "d",
        "md5:${fileMd5.uppercase()}" to "d",
        "md5:${fileMd5.take(10)}" to "",
        "sha256:$fileMd5" to "",
        "md5:$otherMd5" to "d",
    )

    private fun assertFinds(vararg cases: Pair<String, String>) {
        for ((query, letters) in cases) {
            assertEquals(query, letters, searchLibrary(posts, pools, query).joinToString("") { it.sha256.take(1) })
        }
    }

    private fun sha(letter: String) = letter.repeat(64)

    private fun post(
        letter: String,
        tags: String,
        safety: String = "safe",
        extension: String = ".png",
        filename: String = "$letter$extension",
        width: Int? = null,
        isFavorited: Boolean = false,
        md5: String? = null,
        originalName: String? = null,
    ) = PostEntity(
        sha256 = sha(letter),
        serverId = null,
        filename = filename,
        extension = extension,
        fileSize = 1,
        width = width,
        height = null,
        duration = null,
        safety = safety,
        source = null,
        createdAt = null,
        updatedAt = null,
        deletedAt = null,
        tags = tags,
        isFavorited = isFavorited,
        thumbUrl = "",
        contentUrl = "",
        md5 = md5,
        originalName = originalName,
    )
}
