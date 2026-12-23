package com.nekobooru.app.sync

import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.content.ComponentName
import android.content.Context
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import java.util.concurrent.TimeUnit

/**
 * Schedules background sync. A periodic job is the primary auto-sync trigger
 * (replacing the manual button as the main path, though the button stays); a
 * one-shot request flushes queued offline changes as soon as there is a network.
 *
 * The server may well be in a home network without internet. What Android calls
 * "connected", and WorkManager with it, is a network on which it has reached the
 * internet, so the system's own scheduler is asked for any network. It can be asked
 * that from Android 9 on. Android 8 can only be asked for the internet or for
 * nothing: there the job starts anyway, and ends at once when there is no network.
 */
object SyncScheduler {
    private const val PERIODIC_JOB = 87721
    private const val ONE_SHOT_JOB = 87722

    private val anyNetwork = NetworkRequest.Builder()
        .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) // is meant to reach it, not that it does
        .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN) // the way home from outside
        .build()
    private val knowsAnyNetwork = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P

    /** Idempotently schedule the periodic sync. Safe to call on every app start. */
    fun ensureScheduled(context: Context) {
        val jobs = context.getSystemService(JobScheduler::class.java)
        // WorkManager's, which this app used up to 4.7.0.
        jobs.allPendingJobs.filter { it.service.className.startsWith("androidx.work.") }.forEach { jobs.cancel(it.id) }
        if (jobs.getPendingJob(PERIODIC_JOB) != null) return
        jobs.schedule(job(context, PERIODIC_JOB, retryAfterSeconds = 30).setPeriodic(TimeUnit.HOURS.toMillis(3)).build())
    }

    /** Request a one-shot sync (e.g. after a local change) once there is a network, in place of the last request. */
    fun requestOneShot(context: Context) {
        val request = job(context, ONE_SHOT_JOB, retryAfterSeconds = if (knowsAnyNetwork) 15 else 300)
        context.getSystemService(JobScheduler::class.java).schedule(request.setMinimumLatency(0).build())
    }

    private fun job(context: Context, id: Int, retryAfterSeconds: Long) =
        JobInfo.Builder(id, ComponentName(context, SyncJob::class.java))
            .setPersisted(true)
            .setBackoffCriteria(TimeUnit.SECONDS.toMillis(retryAfterSeconds), JobInfo.BACKOFF_POLICY_EXPONENTIAL)
            .apply { if (knowsAnyNetwork) setRequiredNetwork(anyNetwork) }
}
