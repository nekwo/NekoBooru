package com.nekobooru.app.data

import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException

/** A new picture or video reaches the server whole and once, whatever happens on the way. */
class NewPostsTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val server = FakeServer()
    private lateinit var posts: NewPosts
    private val facts = PostFacts(listOf("cat"), "safe")
    private var kept = UnderWay()

    @Before
    fun start() {
        server.web.start()
        posts = NewPosts(ApiFactory.create(server.web.url("/").toString()), Asking(pause = {}))
    }

    @After
    fun stop() = server.web.shutdown()

    @Test
    fun `a large file goes up in pieces and a job saves it`() = runBlocking<Unit> {
        val file = file(LARGE)
        server.cutOffNextPieceAt = 1000

        posts.add(file, facts) { kept = it }

        assertArrayEquals(file.readBytes(), server.saved.single())
        assertEquals(UnderWay("upload-1", "job-1"), kept)
    }

    @Test
    fun `after a break it goes on from what the server has`() = runBlocking<Unit> {
        val file = file(LARGE)
        server.lostAfter = 1
        assertThrows(IOException::class.java) { runBlocking { posts.add(file, facts, kept) { kept = it } } }
        server.lostAfter = Int.MAX_VALUE
        server.sentPieces.clear()

        posts.add(file, facts, kept) { kept = it }

        assertEquals(listOf(16 * MB, LARGE - 32 * MB), server.sentPieces)
        assertEquals(1, server.begun)
        assertArrayEquals(file.readBytes(), server.saved.single())
    }

    @Test
    fun `one that was saved without our hearing of it is not sent again`() = runBlocking<Unit> {
        val file = file(LARGE)
        posts.add(file, facts) { kept = it }
        server.sentPieces.clear()

        // The app was ended before it heard of the job, and that is forgotten.
        posts.add(file, facts, kept.copy(jobId = null)) { kept = it }

        assertEquals(1, server.saved.size)
        assertEquals(emptyList<Int>(), server.sentPieces)
    }

    @Test
    fun `a server from before all this gets the file in one request`() = runBlocking<Unit> {
        server.old = true
        val file = file(LARGE)

        posts.add(file, facts)

        assertEquals(1, server.saved.size)
        assertEquals(emptyList<Int>(), server.sentPieces)
    }

    @Test
    fun `a small file the server kept is not sent again`() = runBlocking<Unit> {
        val file = file(5000)
        val full = """{"code":"storage_limit_reached","message":"Your space is full."}"""
        server.refuseSaving = full
        repeat(2) { assertThrows(Refused::class.java) { runBlocking { posts.add(file, facts, kept) { kept = it } } } }
        assertEquals(1, server.sentWhole)

        server.forgetFile()
        server.refuseSaving = null
        posts.add(file, facts, kept) { kept = it }

        assertEquals(2, server.sentWhole)
        assertArrayEquals(file.readBytes(), server.saved.single())
    }

    private fun file(size: Int): File =
        folder.newFile("video.mp4").apply { writeBytes(ByteArray(size) { (it / 1000).toByte() }) }

    /** The parts of the server's API that a new post goes through (backend/app/uploads, library/routes/posts.py). */
    private class FakeServer {
        val web = MockWebServer().apply { dispatcher = Answers() }
        val saved = mutableListOf<ByteArray>()
        val sentPieces = mutableListOf<Int>()
        var begun = 0
        var sentWhole = 0
        var refuseSaving: String? = null
        var old = false
        var cutOffNextPieceAt = 0
        var lostAfter = Int.MAX_VALUE
        private var size = 0
        private var open = false
        private var whole: ByteArray? = null
        private val pieces = ByteArrayOutputStream()

        private inner class Answers : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val path = request.path!!.removePrefix("/api/")
                val body = request.body
                return when {
                    path == "uploads" -> {
                        whole = body.readByteArray().contentOfPart()
                        sentWhole += 1
                        json("""{"token":"whole"}""")
                    }
                    path == "posts" -> save(body.readUtf8())
                    path.startsWith("posts?") -> {
                        val wanted = request.requestUrl!!.queryParameter("q")!!.removePrefix("sha256:")
                        val there = !old && saved.any { sha256Of(it.inputStream()) == wanted }
                        json(if (there) """{"results":[{"id":1,"sha256":"$wanted","sharedBy":null,"inServerLibrary":false}]}""" else "{}")
                    }
                    path == "posts/1" -> json("""{"id":1,"sha256":"x","tags":["cat","more"]}""")
                    old -> json("""{"detail":"Not Found"}""", 404)
                    path == "uploads/pieces" -> {
                        begun += 1
                        open = true
                        size = Regex(""""size":(\d+)""").find(body.readUtf8())!!.groupValues[1].toInt()
                        progress()
                    }
                    path == "upload-jobs/job-1" -> json("""{"id":"job-1","status":"completed","resultPostId":1}""")
                    whole != null && path.endsWith("/finish") -> json("""{"token":"upload-1"}""")
                    !open -> json("""{"detail":{"code":"upload_not_found","message":"This upload is not known."}}""", 404)
                    request.method == "PUT" -> take(path.substringAfter("offset=").toInt(), body.readByteArray())
                    path.endsWith("/finish") -> {
                        whole = pieces.toByteArray()
                        open = false
                        json("""{"token":"upload-1"}""")
                    }
                    else -> progress()
                }
            }
        }

        private fun take(offset: Int, piece: ByteArray): MockResponse {
            if (offset != pieces.size()) return json("""{"detail":{"code":"wrong_offset","message":"Elsewhere."}}""", 409)
            if (sentPieces.size >= lostAfter) return MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST)
            if (cutOffNextPieceAt > 0) {
                pieces.write(piece, 0, cutOffNextPieceAt)
                cutOffNextPieceAt = 0
                return MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST)
            }
            sentPieces += piece.size
            pieces.write(piece)
            return json("""{"received":${pieces.size()}}""")
        }

        fun forgetFile() {
            whole = null
        }

        /** What is between the head of the only part of a form and its end. */
        private fun ByteArray.contentOfPart(): ByteArray {
            val text = toString(Charsets.ISO_8859_1)
            return copyOfRange(text.indexOf("\r\n\r\n") + 4, text.lastIndexOf("\r\n--"))
        }

        private fun save(request: String): MockResponse {
            refuseSaving?.takeIf { whole != null }?.let { return json("""{"detail":$it}""", 403) }
            val file = whole ?: return json("""{"detail":"Invalid or expired content token"}""", 404)
            whole = null
            saved += file
            return if (old || """"mayAnswerLater":true""" !in request) json("""{"id":1,"sha256":"x"}""")
            else json("""{"job":{"id":"job-1","status":"publishing"}}""", 202)
        }

        private fun progress() = json("""{"id":"upload-1","size":$size,"pieceSize":${16 * MB},"received":${pieces.size()}}""")

        private fun json(body: String, status: Int = 200) =
            MockResponse().setResponseCode(status).setHeader("Content-Type", "application/json").setBody(body)
    }

    private companion object {
        const val MB = 1024 * 1024
        const val LARGE = 32 * MB + 5000
    }
}
