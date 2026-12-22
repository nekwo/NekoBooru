package com.nekobooru.app.data

import com.nekobooru.app.data.db.PoolEntity
import com.nekobooru.app.data.db.PostEntity
import org.junit.Assert.assertEquals
import org.junit.Test

/** The offline search finds what the server's finds (tests/test_library_reading.py, tests/test_search.py). */
class LibrarySearchTest {
    private val md5 = "5b0a745707109a96fe76320c74aa04ab"
    private val posts = listOf(
        post("a", "or_a", width = 1920, isFavorited = true),
        post("b", "or_b miyu_blue_archive", safety = "unsafe"),
        post("c", "or_c", extension = ".gif", filename = "sample_$md5.gif"),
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
    fun `a negated term stands alone on either side of an OR`() = assertFinds(
        "or_a OR -safety:safe" to "",
        "-or_a OR or_b" to "b",
        "or_a OR -or_b OR or_c" to "",
    )

    @Test
    fun `tags and filters must all match`() = assertFinds(
        "" to "abc",
        "Miyu" to "b",
        "miyu_(blue_archive)" to "b",
        "or_a or_b" to "",
        "-or_a" to "bc",
        "safety:safe -fav:true" to "c",
        "width:>=1920" to "a",
        "-width:>=1920" to "", // the others have no width to compare
        "pool:3 -type:gif" to "a",
        md5 to "c",
        "hash:not-a-hash" to "",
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
    )
}
