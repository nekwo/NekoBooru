package com.nekobooru.app.sync

import android.app.job.JobScheduler
import android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET
import android.net.NetworkCapabilities.NET_CAPABILITY_NOT_VPN
import android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SyncSchedulerTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext

    /** Android waits with a job until there is a network that has everything asked for. */
    @Test
    @SdkSuppress(minSdkVersion = 28)
    fun aNetworkWithoutInternetIsGoodEnough() {
        SyncScheduler.ensureScheduled(context)
        SyncScheduler.requestOneShot(context)

        val jobs = context.getSystemService(JobScheduler::class.java).allPendingJobs
        val wanted = listOf(NET_CAPABILITY_INTERNET, NET_CAPABILITY_VALIDATED, NET_CAPABILITY_NOT_VPN)
        assertEquals(setOf(listOf(true, false, false)), jobs.map { job -> wanted.map { job.requiredNetwork!!.hasCapability(it) } }.toSet())
    }
}
