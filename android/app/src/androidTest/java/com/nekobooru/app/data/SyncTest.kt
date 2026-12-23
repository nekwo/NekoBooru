package com.nekobooru.app.data

import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PostEntity
import com.nekobooru.app.data.db.SyncStateEntity
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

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
