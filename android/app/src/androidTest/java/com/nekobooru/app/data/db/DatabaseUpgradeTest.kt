package com.nekobooru.app.data.db

import android.database.sqlite.SQLiteDatabase
import androidx.room.testing.MigrationTestHelper
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/** An app update keeps what is on the phone, above all the changes the server has not heard of yet. */
@RunWith(AndroidJUnit4::class)
class DatabaseUpgradeTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()

    @get:Rule
    val released = MigrationTestHelper(instrumentation, NekoDatabase::class.java)

    @Test
    fun changesNotYetSyncedSurviveAnUpdate() = runBlocking<Unit> {
        released.createDatabase(NAME, 4).use { old ->
            old.insert("pending_changes", SQLiteDatabase.CONFLICT_ABORT, values(
                "type" to "post", "op" to "upsert", "clientId" to "new", "localMediaPath" to "/pending/new.png",
                "tags" to "cat", "safety" to "safe", "createdAt" to 1L,
            ))
            old.insert("pending_changes", SQLiteDatabase.CONFLICT_ABORT, values(
                "type" to "post", "op" to "upsert", "clientId" to "edit", "sha256" to "aa",
                "tags" to "dog", "safety" to "unsafe", "createdAt" to 2L,
            ))
            old.insert("posts", SQLiteDatabase.CONFLICT_ABORT, values(
                "sha256" to "aa", "serverId" to 1L, "fileSize" to 5L, "safety" to "unsafe", "tags" to "dog",
                "isFavorited" to 1L, "thumbUrl" to "/thumb", "contentUrl" to "/file", "dirty" to 1L, "deleted" to 0L,
                "localOriginalPath" to "/originals/aa.png", "lastAccessedAt" to 7L,
            ))
            old.insert("sync_state", SQLiteDatabase.CONFLICT_ABORT, values("id" to 0L, "cursor" to 8L))
            old.insert("pools", SQLiteDatabase.CONFLICT_ABORT, values(
                "uuid" to "pool", "name" to "Pets", "postSha256sCsv" to "aa", "dirty" to 1L, "deleted" to 0L,
            ))
        }

        val db = NekoDatabase.open(instrumentation.targetContext, NAME)
        try {
            // Nobody was told that everyone may see the new one, so it is not for the server library.
            assertEquals(
                listOf(listOf("new", "/pending/new.png", "mine"), listOf("edit", null, null)),
                db.outboxDao().all().map { listOf(it.clientId, it.localMediaPath, it.library) },
            )
            val post = db.postDao().observeVisible().first().single()
            assertEquals(listOf("dog", "unsafe", "/originals/aa.png"), listOf(post.tags, post.safety, post.localOriginalPath))
            assertEquals(listOf("aa"), db.poolDao().getByUuid("pool")?.postSha256s)
            // The next sync asks for everything, for what this version keeps of a post besides.
            assertEquals(0L, db.syncStateDao().get()?.cursor)
        } finally {
            db.close()
        }
    }

    private fun values(vararg columns: Pair<String, Any>) = android.content.ContentValues().apply {
        for ((column, value) in columns) if (value is Long) put(column, value) else put(column, value as String)
    }

    private companion object {
        const val NAME = "upgrade-test.db"
    }
}
