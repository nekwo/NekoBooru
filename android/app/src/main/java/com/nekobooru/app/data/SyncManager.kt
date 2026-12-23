package com.nekobooru.app.data

import android.content.Context
import com.nekobooru.app.data.db.NekoDatabase
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.util.concurrent.ConcurrentHashMap

/**
 * One entry point for a full sync cycle: push queued offline changes, pull
 * server changes, stamp the last-synced time, then apply the retention policy.
 * Shared by the manual "Sync" button, per-edit best-effort syncs, and the
 * background [com.nekobooru.app.sync.SyncJob].
 */
object SyncManager {
    private val pushing = Mutex()
    private val pulling = Mutex()
    private val underWay = ConcurrentHashMap.newKeySet<Job>()

    /**
     * Run a full sync against the configured server. Returns a [Result]; on
     * failure the queued changes simply stay in the outbox for next time.
     *
     * [downloadOriginals] controls the heavy offline-mirror step: false for the
     * interactive "Sync" button (fast: push/pull + thumbnails), true for the
     * background [com.nekobooru.app.sync.SyncJob] (also downloads originals).
     */
    suspend fun sync(
        context: Context,
        downloadOriginals: Boolean = false,
        db: NekoDatabase = NekoDatabase.get(context),
    ): Result<Unit> = runCatching {
        val work = Job(currentCoroutineContext()[Job])
        underWay += work
        try {
            withContext(work) { syncNow(context.applicationContext, downloadOriginals, db) }
        } finally {
            underWay -= work
            work.cancel()
        }
    }

    private suspend fun syncNow(appContext: Context, downloadOriginals: Boolean, db: NekoDatabase) {
        val settings = AppSettings(appContext)
        val api = SignIn(settings, db).confirm()
        // Two at once would send the same file twice. A screen does not wait for a large one
        // that is on its way: what it queued is taken along, or by the next run in the background.
        if (downloadOriginals) pushing.lock()
        if (downloadOriginals || pushing.tryLock()) {
            try {
                SyncPush(db, api).push()
            } finally {
                pushing.unlock()
            }
        }
        val kept = RetentionManager(appContext, db)
        // One at a time: half way through asking for everything, a post can look deleted that is not.
        pulling.withLock {
            SyncPull(db, api).pull()
            runCatching { kept.removeDeleted() }
        }
        settings.lastSyncedAt = System.currentTimeMillis()
        // Offline caching is best-effort and must not fail the sync.
        runCatching {
            kept.run(settings.serverUrl, settings.offlinePolicy, downloadOriginals)
        }
    }

    /** Empty this phone for another account's library: the posts, their files, and the changes not sent yet. */
    suspend fun startOver(context: Context, db: NekoDatabase = NekoDatabase.get(context)) {
        for (work in underWay.toList()) {
            work.cancel(CancellationException("Stopped, because this phone starts over with another library."))
            work.join()
        }
        pushing.withLock {
            pulling.withLock {
                RetentionManager(context, db).forgetEverything()
                withContext(Dispatchers.IO) { db.clearAllTables() }
                AppSettings(context).lastSyncedAt = 0
            }
        }
    }
}
