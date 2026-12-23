package com.nekobooru.app.sync

import android.app.job.JobParameters
import android.app.job.JobService
import android.net.ConnectivityManager
import com.nekobooru.app.data.SyncManager
import com.nekobooru.app.data.isOutOfReach
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * Background sync job: push queued offline changes, pull server changes, and
 * apply the retention policy (all via [SyncManager]). Retried on network errors
 * so offline edits flush automatically once the server is reachable again.
 */
class SyncJob : JobService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val running = mutableMapOf<Int, Job>()

    override fun onStartJob(params: JobParameters): Boolean {
        // Android 8 starts it without a network too, see SyncScheduler.
        if (getSystemService(ConnectivityManager::class.java).activeNetwork == null) {
            jobFinished(params, true)
            return true
        }
        running[params.jobId] = scope.launch {
            // Background pass mirrors originals offline per the policy (can be large).
            val result = SyncManager.sync(applicationContext, downloadOriginals = true)
            jobFinished(params, result.exceptionOrNull()?.isOutOfReach == true)
        }
        return true
    }

    /** It took too long, the network is gone, or another one takes its place. */
    override fun onStopJob(params: JobParameters): Boolean {
        running.remove(params.jobId)?.cancel()
        return true
    }
}
