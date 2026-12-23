package com.nekobooru.app.data

import android.content.Context
import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.SyncStateEntity
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList

/** One account's queue never goes to another account or server, and is not lost without asking. */
@RunWith(AndroidJUnit4::class)
class SignInTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val prefs = context.getSharedPreferences("nekobooru", Context.MODE_PRIVATE)
    private val settings = AppSettings(context)
    private val db = Room.inMemoryDatabaseBuilder(context, NekoDatabase::class.java).build()
    private val library = SyncRepository(db)
    private val signIn = SignIn(settings, db)
    private val home = Server("home-key")
    private val servers = mutableListOf(home)

    @Before
    fun start() {
        prefs.edit().clear().commit()
        settings.serverUrl = home.address
    }

    @After
    fun stop() {
        prefs.edit().clear().commit()
        servers.forEach { it.shutdown() }
        db.close()
    }

    @Test
    fun anotherAccountStartsWithAnEmptyLibrary() = runBlocking<Unit> {
        signIn.accept(signIn.ask(home.address, "ann", "password"))
        val file = File(MediaPaths.pendingDir(context).apply { mkdirs() }, "new.png").apply { writeText("picture") }
        library.enqueueNewPost("new", file, listOf("anns"), "safe", null, toldEveryoneSees = false)
        db.syncStateDao().setState(db.syncStateDao().get()!!.copy(cursor = 8))

        val ben = signIn.ask(home.address, "ben", "password")
        assertEquals(OtherLibrary("ann at ${home.address}", mayBeTheSame = false, unsent = 1), ben.other)
        // Nothing has happened to hers yet.
        assertEquals("ann" to 1, settings.accountUsername to db.outboxDao().count())

        SyncManager.startOver(context, db)
        signIn.accept(ben)
        SyncManager.sync(context, db = db).getOrThrow()
        assertEquals(listOf(0, 0), listOf(db.postDao().count(), db.outboxDao().count()))
        assertEquals(false, file.exists())
        assertEquals(listOf("GET /api/auth/me ben", "GET /api/sync/changes?since=0 ben"), home.asked("ben"))
    }

    @Test
    fun theSameServerAtANewAddressGoesOnAndAnotherOneGetsNothing() = runBlocking<Unit> {
        signIn.accept(signIn.ask(home.address, "ann", "password"))
        library.enqueueFavorite("a".repeat(64), true)

        for (stranger in listOf(Server("other-key"), Server(null)).also { servers += it }) {
            settings.serverUrl = stranger.address
            assertTrue(SyncManager.sync(context, db = db).exceptionOrNull() is SignInNeeded)
            assertEquals(emptyList<String>(), stranger.asked("ann"))
        }
        assertEquals(1, db.outboxDao().count())

        val moved = Server("home-key").also { servers += it }
        settings.serverUrl = moved.address
        SyncManager.sync(context, db = db).getOrThrow()
        assertTrue("POST /api/sync/push ann" in moved.asked("ann"))
        assertEquals(0, db.outboxDao().count())
    }

    @Test
    fun anAppFromBeforeGoesOnAndAsksOnceNobodyIsLoggedIn() = runBlocking<Unit> {
        // As 4.7.0 left it: logged in, and nothing says whose library it is.
        prefs.edit().putString("api_token", "ann").putString("account_username", "ann").commit()
        db.syncStateDao().setState(SyncStateEntity(cursor = 0))
        library.enqueueFavorite("a".repeat(64), true)

        settings.signOut() // before the update
        val unknown = signIn.ask(home.address, "ben", "password").other
        assertEquals(OtherLibrary(null, mayBeTheSame = true, unsent = 1), unknown)

        prefs.edit().putString("api_token", "ann").putString("account_username", "ann").commit()
        signIn.signOut()
        val hers = OtherLibrary("ann at ${home.address}", mayBeTheSame = false, unsent = 1)
        assertEquals(listOf(hers, null), listOf("ben", "ann").map { signIn.ask(home.address, it, "password").other })

        prefs.edit().putString("api_token", "ann").putString("account_username", "ann").commit()
        SyncManager.sync(context, db = db).getOrThrow()
        assertEquals(0, db.outboxDao().count())
        assertEquals(1, db.syncStateDao().get()?.accountId)
    }

    @Test
    fun aLoginThatIsOverEndsItsTokenAndNoOther() = runBlocking<Unit> {
        signIn.accept(signIn.ask(home.address, "ann", "password"))
        library.enqueueFavorite("a".repeat(64), true)
        signIn.decline(signIn.ask(home.address, "ben", "password"))
        home.waitFor("DELETE /api/auth/token ben")
        assertEquals(listOf("Android", "Android"), home.labels) // in the list of the account's tokens
        assertEquals(emptyList<String>(), home.asked("ann"))

        // Logged in elsewhere: the token before ends where it was given, and only there.
        val elsewhere = Server("other-key").also { servers += it }
        settings.serverUrl = elsewhere.address
        val ben = signIn.ask(elsewhere.address, "ben", "password")
        assertEquals(emptyList<String>(), home.asked("ann"))
        signIn.accept(ben)
        home.waitFor("DELETE /api/auth/token ann")

        // So it does when another address has been typed before logging out.
        settings.serverUrl = home.address
        signIn.signOut()
        elsewhere.waitFor("DELETE /api/auth/token ben")
        assertEquals(listOf(1, 0), listOf(home.asked("ben").size, elsewhere.asked("ann").size))
        assertEquals(1, db.outboxDao().count())

        // A server that is gone does not keep anybody logged in.
        settings.signIn("http://127.0.0.1:1/", "ann", "ann")
        signIn.signOut()
        assertEquals(null, settings.signedInAt)
    }

    /** A NekoBooru with ann and ben; the token of each is their name. */
    private inner class Server(private val key: String?) {
        private val server = MockWebServer()
        private val requests = CopyOnWriteArrayList<String>()
        val labels = CopyOnWriteArrayList<String?>()
        val address: String

        init {
            server.dispatcher = object : Dispatcher() {
                override fun dispatch(request: RecordedRequest): MockResponse {
                    val who = request.getHeader("Authorization")?.removePrefix("Bearer ")
                    requests += "${request.method} ${request.path!!.substringBefore("&")} $who"
                    val id = if (who == "ann") 1 else 2
                    return when (request.path!!.substringBefore("?")) {
                        "/api/public/v1/server" -> if (key == null) MockResponse().setResponseCode(404) else json("""{"publicKey":"$key"}""")
                        "/api/auth/token-login" -> {
                            val body = request.body.readUtf8()
                            val name = if ("ann" in body) "ann" else "ben"
                            labels += Regex(""""label":"([^"]*)"""").find(body)?.groupValues?.get(1)
                            json("""{"id":${if (name == "ann") 1 else 2},"username":"$name","token":"$name"}""")
                        }
                        "/api/auth/me" -> json("""{"id":$id,"username":"$who"}""")
                        "/api/sync/push" -> json("""{"results":[{"status":"favorited"}]}""")
                        else -> json("""{"cursor":0,"hasMore":false,"changes":[]}""")
                    }
                }
            }
            server.start()
            address = server.url("/").toString()
        }

        fun shutdown() = server.shutdown()

        suspend fun waitFor(request: String) = withTimeout(10_000) { while (request !in requests) delay(20) }

        fun asked(who: String) = requests.filter { it.endsWith(" $who") }

        private fun json(body: String) = MockResponse().setHeader("Content-Type", "application/json").setBody(body)
    }
}
