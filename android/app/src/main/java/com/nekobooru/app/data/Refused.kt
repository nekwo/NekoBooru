package com.nekobooru.app.data

import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import retrofit2.HttpException
import java.io.FileNotFoundException
import java.io.IOException

/** The server said no. [message] is its reason, in words for the person; [code] is for the app to go by. */
class Refused(
    val status: Int,
    detail: JsonElement?,
    retryAfterSeconds: Long? = null,
    cause: Throwable? = null,
) : Exception(wordsOf(detail) ?: "The server refused this (HTTP $status).", cause) {
    val about: JsonObject? = detail as? JsonObject
    val code: String? = about.text("code")
    private val waitMs: Long? = (retryAfterSeconds ?: about.text("retryAfter")?.toLongOrNull())?.times(1000)

    /** It will say no for as long as an admin does not change their mind. */
    val forGood: Boolean get() = code == "deleted_by_admin" || code == "file_blocked"

    /** Nobody looked at the request: the server is out of reach, or something in front of it gave up. */
    val notReached: Boolean get() = status == 408 || status in 502..504 || status > 519

    /** Whether the same request may well work in a moment, and after how long at the least. */
    fun passesAfter(ms: Long): Long? = when {
        notReached || code == "wrong_offset" || code == "upload_used" -> ms
        status == 429 && waitMs != null -> maxOf(ms, minOf(waitMs, 60_000))
        else -> null
    }

    companion object {
        fun of(e: HttpException): Refused {
            val body = runCatching {
                ApiFactory.json.parseToJsonElement(e.response()?.errorBody()?.string().orEmpty()).jsonObject
            }.getOrNull()
            return Refused(e.code(), body?.get("detail"), e.response()?.headers()?.get("Retry-After")?.toLongOrNull(), e)
        }
    }
}

/** Whether it failed for want of a connection, or of an answer in time. */
val Throwable.isOutOfReach: Boolean
    get() = this is IOException || (this is Refused && notReached) || (this is HttpException && Refused.of(this).notReached)

private fun JsonObject?.text(key: String): String? = (this?.get(key) as? JsonPrimitive)?.contentOrNull

private fun wordsOf(detail: JsonElement?): String? = when (detail) {
    is JsonPrimitive -> detail.contentOrNull
    is JsonObject -> detail.text("message")
    is JsonArray -> (detail.firstOrNull() as? JsonObject).text("msg")
    null -> null
}?.takeIf { it.isNotBlank() }

/** Asking the server, with [Refused] for its refusals and an IOException when it is out of reach. */
class Asking(private val pause: suspend (Long) -> Unit = { delay(it) }) {

    suspend fun <T> once(ask: suspend () -> T): T = try {
        ask()
    } catch (e: HttpException) {
        throw Refused.of(e)
    }

    /** Asks again while that may help, for about a minute. [ask] is told whether this is another try. */
    suspend fun <T> patiently(ask: suspend (again: Boolean) -> T): T {
        for ((tries, wait) in WAITS_MS.withIndex()) {
            val atLeast = try {
                return once { ask(tries > 0) }
            } catch (e: Refused) {
                e.passesAfter(wait) ?: throw e
            } catch (e: FileNotFoundException) {
                throw e // a file of this phone
            } catch (e: IOException) {
                wait
            }
            pause(atLeast)
        }
        return once { ask(true) }
    }

    /** Until [look] has an answer. */
    suspend fun <T : Any> until(look: suspend () -> T?): T {
        while (true) {
            pause(LOOK_AGAIN_MS)
            patiently { look() }?.let { return it }
        }
    }

    private companion object {
        val WAITS_MS = longArrayOf(2000, 5000, 15_000, 30_000).toList()
        const val LOOK_AGAIN_MS = 1500L
    }
}
