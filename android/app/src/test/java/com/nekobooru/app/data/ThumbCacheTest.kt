package com.nekobooru.app.data

import com.nekobooru.app.data.db.PostEntity
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.SequenceInputStream

/** The phone shows and keeps the thumbnail the server has now. */
class ThumbCacheTest {
    @get:Rule
    val folder = TemporaryFolder()

    @Test
    fun `a thumbnail the server made again replaces the kept one once it is saved`() {
        val thumbs = ThumbCache(folder.root)
        // Kept by an app version that knew no thumbnail versions.
        File(folder.root, "$SHA.jpg").writeText("first")
        val before = post("/api/media/thumbs/aa/$SHA.jpg")
        assertEquals("first", thumbs.current(before)?.readText())

        val remade = post("/api/media/thumbs/aa/$SHA.jpg?v=2")
        assertEquals(null, thumbs.current(remade))
        assertEquals("first", thumbs.older(remade)?.readText())

        assertThrows(IOException::class.java) { thumbs.save(remade, cutOff("sec")) }
        assertEquals(null, thumbs.current(remade))
        assertEquals("first", thumbs.older(remade)?.readText())

        thumbs.save(remade, "second".byteInputStream())
        assertEquals("second", thumbs.current(remade)?.readText())
        assertEquals(1, folder.root.list()?.size)
    }

    private fun cutOff(start: String): InputStream = SequenceInputStream(
        ByteArrayInputStream(start.toByteArray()),
        object : InputStream() {
            override fun read(): Int = throw IOException("connection lost")
        },
    )

    private fun post(thumbUrl: String) = PostEntity(
        sha256 = SHA,
        serverId = 1,
        filename = null,
        extension = ".png",
        fileSize = 1,
        width = null,
        height = null,
        duration = null,
        safety = "safe",
        source = null,
        createdAt = null,
        updatedAt = null,
        deletedAt = null,
        tags = "",
        isFavorited = false,
        thumbUrl = thumbUrl,
        contentUrl = "",
    )

    private companion object {
        val SHA = "a".repeat(64)
    }
}
