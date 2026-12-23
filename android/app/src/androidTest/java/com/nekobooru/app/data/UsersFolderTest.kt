package com.nekobooru.app.data

import android.content.ContentResolver
import android.content.Context
import android.content.ContextWrapper
import android.content.pm.PackageManager
import android.content.pm.ProviderInfo
import android.database.MatrixCursor
import android.net.Uri
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.DocumentsProvider
import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PostEntity
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.io.FileNotFoundException

/** The originals in the folder the user chose are whole ones, and what else is there is left alone. */
@RunWith(AndroidJUnit4::class)
class UsersFolderTest {
    private val app = InstrumentationRegistry.getInstrumentation().targetContext
    private val dir = File(app.cacheDir, "users-folder").apply { deleteRecursively(); mkdirs() }
    private val folder = Folder(dir)
    private val context = object : ContextWrapper(app) {
        override fun getApplicationContext(): Context = this
        override fun getContentResolver(): ContentResolver = ContentResolver.wrap(folder)
        override fun checkCallingOrSelfUriPermission(uri: Uri, flags: Int) = PackageManager.PERMISSION_GRANTED
    }
    private val db = Room.inMemoryDatabaseBuilder(app, NekoDatabase::class.java).build()
    private val server = MockWebServer()

    init {
        folder.attachInfo(app, ProviderInfo().apply {
            authority = AUTHORITY
            exported = true
            grantUriPermissions = true
            readPermission = "android.permission.MANAGE_DOCUMENTS"
            writePermission = readPermission
        })
        AppSettings(app).exportTreeUri = DocumentsContract.buildTreeDocumentUri(AUTHORITY, ROOT).toString()
    }

    @After
    fun stop() {
        AppSettings(app).exportTreeUri = null
        MediaPaths.originalsDir(app).deleteRecursively()
        server.shutdown()
        db.close()
    }

    @Test
    fun aDownloadThatBreaksOffLeavesNothing() = runBlocking<Unit> {
        start()
        server.enqueue(picture().setSocketPolicy(SocketPolicy.DISCONNECT_DURING_RESPONSE_BODY))
        sync()
        assertEquals(emptyMap<String, Int>(), found())

        server.enqueue(picture())
        folder.onWrite = { throw FileNotFoundException("full") }
        sync()
        assertEquals(emptyMap<String, Int>(), found())
        // The person can still open it, and move it once the folder takes it.
        assertEquals(1, db.postDao().cachedOriginalCount())
        folder.onWrite = {}
        assertEquals(1, RetentionManager(context, db).migrateToExportFolder())
        assertEquals(mapOf("cat.png" to SIZE), found())
    }

    @Test
    fun aCopyCutOffByTheEndOfTheAppIsReplaced() = runBlocking<Unit> {
        start()
        server.enqueue(picture())
        sync()
        File(dir, "cat.png").delete() // by the person; the next one gets the same address
        val end = { throw Error("the app is killed") }
        folder.onWrite = end
        server.enqueue(picture())
        runCatching { sync() }
        assertEquals(mapOf("cat.png" to SIZE / 2), found())
        // Once more, and before the app is back the person puts a picture of their own in its place.
        server.enqueue(picture())
        runCatching { sync() }
        assertEquals(mapOf("cat.png" to SIZE / 2), found())
        File(dir, "cat.png").writeText("mine")

        folder.onWrite = {}
        server.enqueue(picture())
        sync()
        assertEquals(mapOf("cat.png" to 4, "cat.png (1)" to SIZE), found())
    }

    private suspend fun start() {
        server.start()
        db.postDao().upsertOne(
            PostEntity(
                sha256 = "c".repeat(64), serverId = 1, filename = "cat.png", extension = ".png", fileSize = SIZE.toLong(),
                width = null, height = null, duration = null, safety = "safe", source = null, createdAt = null,
                updatedAt = null, deletedAt = null, tags = "", isFavorited = false, thumbUrl = "", contentUrl = "/cat.png",
            )
        )
    }

    private suspend fun sync() =
        RetentionManager(context, db).run(server.url("/").toString(), OfflinePolicy.EVERYTHING, downloadOriginals = true)

    private fun picture() = MockResponse().setBody("x".repeat(SIZE))

    private fun found() = dir.listFiles()!!.associate { it.name to it.length().toInt() }

    /** Half of every file is written before [onWrite], which can stop it there. */
    private class Folder(private val dir: File) : DocumentsProvider() {
        var onWrite: () -> Unit = {}

        override fun onCreate() = true
        override fun queryRoots(projection: Array<String>?) = MatrixCursor(arrayOf("root_id"))
        override fun queryChildDocuments(id: String, projection: Array<String>?, order: String?) = MatrixCursor(COLUMNS)
        override fun isChildDocument(parent: String, id: String) = true

        override fun queryDocument(id: String, projection: Array<String>?) = MatrixCursor(projection ?: COLUMNS).apply {
            if (id != ROOT && !File(dir, id).exists()) throw FileNotFoundException(id)
            val type = if (id == ROOT) Document.MIME_TYPE_DIR else "image/png"
            newRow().add(Document.COLUMN_DOCUMENT_ID, id).add(Document.COLUMN_MIME_TYPE, type)
                .add(Document.COLUMN_FLAGS, Document.FLAG_DIR_SUPPORTS_CREATE or Document.FLAG_SUPPORTS_DELETE)
        }

        override fun createDocument(parent: String, type: String, name: String): String {
            val free = if (File(dir, name).exists()) "$name (1)" else name
            File(dir, free).createNewFile()
            return free
        }

        override fun openDocument(id: String, mode: String, signal: CancellationSignal?): ParcelFileDescriptor {
            val file = File(dir, id)
            if ("w" in mode) {
                file.writeText("x".repeat(SIZE / 2))
                onWrite()
            }
            return ParcelFileDescriptor.open(file, ParcelFileDescriptor.parseMode(mode))
        }

        override fun deleteDocument(id: String) {
            File(dir, id).delete()
        }
    }

    private companion object {
        const val AUTHORITY = "com.nekobooru.app.test.folder"
        const val ROOT = "root"
        const val SIZE = 200_000
        val COLUMNS = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_MIME_TYPE, Document.COLUMN_FLAGS)
    }
}
