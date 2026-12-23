package com.nekobooru.app.data

import android.content.Context
import com.nekobooru.app.data.db.NekoDatabase
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/**
 * One entry point for a full sync cycle: push queued offline changes, pull
 * server changes, stamp the last-synced time, then apply the retention policy.
 * Shared by the manual "Sync" button, per-edit best-effort syncs, and the
 * background [SyncWorker].
 */
object SyncManager {
    private val pushing = Mutex()
    private val pulling = Mutex()

    /**
     * Run a full sync against the configured server. Returns a [Result]; on
     * failure the queued changes simply stay in the outbox for next time.
     *
     * [downloadOriginals] controls the heavy offline-mirror step: false for the
     * interactive "Sync" button (fast: push/pull + thumbnails), true for the
     * background [com.nekobooru.app.sync.SyncWorker] (also downloads originals).
     */
    suspend fun sync(context: Context, downloadOriginals: Boolean = false): Result<Unit> {
        val appContext = context.applicationContext
        val settings = AppSettings(appContext)
        val db = NekoDatabase.get(appContext)
        val url = settings.serverUrl
        return runCatching {
            val api = ApiFactory.create(url, settings.apiToken)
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
            val kept = RetentionManager(appContext)
            // One at a time: half way through asking for everything, a post can look deleted that is not.
            pulling.withLock {
                SyncPull(db, api).pull()
                runCatching { kept.removeDeleted() }
            }
            settings.lastSyncedAt = System.currentTimeMillis()
            // Offline caching is best-effort and must not fail the sync.
            runCatching {
                kept.run(url, settings.offlinePolicy, downloadOriginals)
            }
        }
    }
}
