package com.nekobooru.app.data

import android.app.Application
import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PostEntity
import com.nekobooru.app.data.db.SyncStateEntity
import com.nekobooru.app.ui.GalleryViewModel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** The library on the phone after a sync with a server that answers as these tests say. */
@RunWith(AndroidJUnit4::class)
class SyncTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val db = Room.inMemoryDatabaseBuilder(context, NekoDatabase::class.java).build()
    private val library = SyncRepository(db)
    private val asked = mutableListOf<String>()
    private lateinit var answer: (RecordedRequest) -> MockResponse
    private val server = MockWebServer().apply {
        dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                asked += "${request.method} ${request.path}"
                return answer(request)
            }
        }
    }
    private lateinit var api: NekoBooruApi

    @Before
    fun start() {
        server.start()
        api = ApiFactory.create(server.url("/").toString())
    }

    @After
    fun stop() {
        server.shutdown()
        db.close()
    }

    @Test
    fun postsFromBeforeTheServerToldMd5sGetTheirs() = runBlocking<Unit> {
        db.postDao().upsertOne(post(OLD))
        db.syncStateDao().setState(SyncStateEntity(cursor = 8))
        library.enqueueEdit(OLD, listOf("mine"), "unsafe")
        answer = { request ->
            val new = change(NEW, """"md5":"11"""")
            val old = change(OLD, """"md5":"22","tags":["theirs"]""")
            json("""{"cursor":9,"hasMore":false,"changes":[${if ("since=0&" in request.path!!) "$old,$new" else new}]}""")
        }

        SyncPull(db, api).pull()
        SyncPull(db, api).pull()

        assertEquals("22", db.postDao().getBySha(OLD)?.md5)
        // What the server has not heard of yet still shows.
        assertEquals("mine" to "unsafe", db.postDao().getBySha(OLD)?.let { it.tags to it.safety })
        assertEquals(listOf(8, 0, 9), asked.map { it.substringAfter("since=").substringBefore("&").toInt() })
    }

    @Test
    fun aDeletedPostTakesItsFilesAlong() = runBlocking<Unit> {
        val folder = File(context.cacheDir, "sync-test").apply { deleteRecursively(); mkdirs() }
        val thumbs = MediaPaths.thumbs(context)
        val original = { sha: String -> File(folder, "$sha.png") }
        // OLD is deleted on the server, NEW only here so far.
        for (sha in listOf(OLD, NEW)) {
            original(sha).writeText("picture")
            val post = post(sha).copy(thumbUrl = "/thumbs/$sha.jpg?v=1", localOriginalPath = original(sha).path)
            thumbs.save(post, "small".byteInputStream())
            db.postDao().upsertOne(post)
        }
        library.enqueueDelete(NEW)
        answer = {
            val gone = change(OLD, """"thumbUrl":"/thumbs/$OLD.jpg?v=1","deletedAt":"2026-12-23T00:00:00"""")
            json("""{"cursor":9,"hasMore":false,"changes":[$gone]}""")
        }

        SyncPull(db, api).pull()
        RetentionManager(context, db).removeDeleted()

        val kept = listOf(OLD, NEW).map { sha ->
            val post = db.postDao().getBySha(sha)!!
            listOf(original(sha).exists(), post.localOriginalPath != null, thumbs.current(post) != null)
        }
        assertEquals(listOf(listOf(false, false, false), listOf(true, true, true)), kept)
        thumbs.remove(post(NEW).copy(thumbUrl = "?v=1"))
    }

    @Test
    fun aFileRefusedForGoodIsNotSentAgainAndSaysWhy() = runBlocking<Unit> {
        val file = File(context.cacheDir, "blocked.png").apply { writeText("picture") }
        val reason = "An admin of this server blocked this file."
        var refusal: String? = """{"code":"file_blocked","message":"$reason"}"""
        answer = { request ->
            when (request.path) {
                "/api/uploads" -> json("""{"token":"token"}""")
                "/api/posts" -> refusal?.let { json("""{"detail":$it}""", 403) } ?: json("""{"id":1,"sha256":"$NEW"}""")
                else -> json("""{"cursor":9,"results":[{"status":"favorited"}]}""")
            }
        }
        library.enqueueNewPost("one", file, listOf("cat"), "safe", null, toldEveryoneSees = false)
        db.postDao().upsertOne(post(OLD))
        library.enqueueFavorite(OLD, true)

        SyncPush(db, api).push()
        SyncPush(db, api).push()

        assertEquals(listOf("POST /api/uploads", "POST /api/posts", "POST /api/sync/push"), asked)
        val refused = library.observeProblems().first().single().change
        assertEquals(reason, refused.problem)

        // Refused for now, which may pass: every sync tries it.
        asked.clear()
        refusal = """{"code":"storage_limit_reached","message":"Your space is full."}"""
        library.tryAgain(refused, toldEveryoneSees = false)
        SyncPush(db, api).push()
        refusal = null
        SyncPush(db, api).push()

        assertEquals(2, asked.count { it == "POST /api/posts" })
        assertEquals(listOf(null, false), listOf(db.outboxDao().next(0), file.exists()))
    }

    @Test
    fun aRefusedChangeStopsSaysWhyAndCanBeTakenBack() = runBlocking<Unit> {
        // As a server up to 4.7.0 says that a post is gone, as a newer one does, and a failure that passes.
        val gone = """{"status":"error","message":"Post not found and no content token"}"""
        val mayNot = """{"status":"error","code":"not_allowed","message":"You may not."}"""
        val passing = """{"status":"error","message":"Syncing this pool failed."}"""
        var poolAnswer = passing
        val sent = mutableListOf<String>()
        answer = { request ->
            val body = request.body.readUtf8()
            sent += body
            json("""{"results":[${if (OLD in body) gone else if (NEW in body) mayNot else poolAnswer}]}""")
        }
        for (sha in listOf(OLD, NEW)) db.postDao().upsertOne(post(sha).copy(filename = "$sha.png"))
        library.enqueueEdit(OLD, listOf("cat"), "safe")
        library.enqueueDelete(NEW)
        library.enqueuePoolUpsert("pool", "First", null, emptyList())
        library.enqueuePoolUpsert("pool", "Second", null, emptyList())

        SyncPush(db, api).push()
        SyncPush(db, api).push()

        // The pool's second change waits for its first one, which goes every time.
        assertEquals(listOf(OLD, NEW, "First", "First"), sent.map { listOf(OLD, NEW, "First", "Second").first { said -> said in it } })
        val refused = library.observeProblems().first()
        assertEquals(listOf("$OLD.png" to true, "$NEW.png" to true, "First" to false), refused.map { it.name to it.change.stopped })
        assertEquals("You may not.", refused[1].change.problem)

        library.discard(refused[1].change)
        assertEquals(listOf(OLD, NEW), db.postDao().observeVisible().first().map { it.sha256 }.sorted())
        poolAnswer = """{"status":"upserted"}"""
        SyncPush(db, api).push()
        assertEquals(listOf("post $OLD"), db.outboxDao().all().map { it.target })
    }

    @Test
    fun whatWasAddedForEveryoneIsShownAndChangedThere() = runBlocking<Unit> {
        var name: String? = "gallery"
        val sent = mutableListOf<String>()
        answer = { request ->
            if (request.method == "POST") {
                sent += request.body.readUtf8()
                json("""{"results":[{"status":"updated"}]}""")
            } else {
                val post = change(NEW, """"inServerLibrary":true""")
                val changes = if (name != null && "since=0&" in request.path!!) post else ""
                json("""{"cursor":9,"hasMore":false,"changes":[$changes]${name?.let { ""","serverLibrary":"$it"""" }.orEmpty()}}""")
            }
        }
        // Synced before, when the server or this app did not tell of them.
        db.syncStateDao().setState(SyncStateEntity(cursor = 8))
        db.postDao().upsertOne(post(OLD))

        SyncPull(db, api).pull()
        assertEquals(listOf(OLD to false, NEW to true), db.postDao().allVisible().map { it.sha256 to it.inServerLibrary }.sortedBy { it.first })
        library.enqueueEdit(NEW, listOf("cat"), "safe")
        library.enqueueEdit(OLD, listOf("cat"), "safe")
        SyncPush(db, api).push()
        assertEquals(listOf(true, false), sent.map { """"library":"server"""" in it })

        name = null // nobody's any more
        SyncPull(db, api).pull()
        assertEquals(listOf(OLD), db.postDao().allVisible().map { it.sha256 })
    }

    @Test
    fun aPictureIsShownToEveryoneOnlyIfThePersonWasTold() = runBlocking<Unit> {
        val file = File(context.cacheDir, "told.png").apply { writeText("picture") }
        // While everyone shares, as backend/app/accounts/server_library.py.
        answer = { request ->
            when {
                request.path == "/api/uploads" -> json("""{"token":"token"}""")
                """"library":"mine"""" in request.body.readUtf8() ->
                    json("""{"detail":{"code":"must_share","message":"Everyone shares here."}}""", 403)
                else -> json("""{"id":1,"sha256":"$NEW"}""")
            }
        }
        library.enqueueNewPost("told", file, emptyList(), "safe", null, toldEveryoneSees = false)
        SyncPush(db, api).push()
        val refused = library.observeProblems().first().single().change
        assertEquals("Everyone shares here." to true, refused.problem to refused.stopped)

        library.tryAgain(refused, toldEveryoneSees = true)
        SyncPush(db, api).push()
        assertEquals(0, db.outboxDao().count())
    }

    @Test
    fun aSlowLinkIsAskedForUntilItIsDone() = runBlocking<Unit> {
        val outcomes = ArrayDeque(
            listOf("""{"done":false}""", """{"done":true,"answer":{"token":"token","filename":"cat.png"}}""")
        )
        answer = { request ->
            when (request.path) {
                "/api/uploads/from-url" -> json("""{"import":{"id":"import-1"}}""", 202)
                "/api/uploads/imports/import-1" -> json(outcomes.removeFirst())
                else -> json("""{"id":1,"sha256":"$NEW"}""")
            }
        }
        val links = LinkImport(api, Asking(pause = {}))

        val result = links.submitUrlPost("https://example.com/cat.png", listOf("cat"), "safe", toldEveryoneSees = false)

        assertEquals(1, result.added)
        assertEquals("POST /api/posts", asked.last())

        outcomes += """{"done":true,"refusal":{"status":400,"detail":"There is no picture at this address."}}"""
        val refused = runCatching { links.submitUrlPost("https://example.com/cat.png", emptyList(), "safe", false) }
        assertEquals("There is no picture at this address.", refused.exceptionOrNull()?.message)
    }

    @Test
    fun theGalleryTellsOfASyncFromAnotherScreen() = runBlocking<Unit> {
        val settings = AppSettings(context)
        val gallery = GalleryViewModel(context.applicationContext as Application)
        try {
            settings.lastSyncedAt = 1
            withTimeout(10_000) { gallery.state.first { it.lastSyncedAt == 1L } }
            settings.lastSyncedAt = 2 // as SyncManager.sync() does
            withTimeout(10_000) { gallery.state.first { it.lastSyncedAt == 2L } }
        } finally {
            settings.lastSyncedAt = 0
        }
    }

    private fun change(sha256: String, more: String) =
        """{"type":"post","op":"upsert","key":"$sha256","data":{"id":1,"sha256":"$sha256",$more}}"""

    private fun json(body: String, status: Int = 200) =
        MockResponse().setResponseCode(status).setHeader("Content-Type", "application/json").setBody(body)

    private fun post(sha256: String) = PostEntity(
        sha256 = sha256, serverId = 1, filename = null, extension = ".png", fileSize = 1, width = null, height = null,
        duration = null, safety = "safe", source = null, createdAt = null, updatedAt = null, deletedAt = null, tags = "",
        isFavorited = false, thumbUrl = "", contentUrl = "",
    )

    private companion object {
        val OLD = "a".repeat(64)
        val NEW = "b".repeat(64)
    }
}
