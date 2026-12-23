package com.nekobooru.app.data

import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.SyncStateEntity
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import java.io.IOException

/** An account on a server. [serverKey] is the server's, the same at every address; null when it does not tell one. */
data class Account(val server: String, val serverKey: String?, val id: Int, val name: String)

/** The library on this phone is another account's: [holder], as far as known. Its [unsent] changes are nowhere else. */
data class OtherLibrary(val holder: String?, val mayBeTheSame: Boolean, val unsent: Int)

/** A login the server took; nothing uses it before [SignIn.accept]. */
data class NewSignIn(val account: Account, val token: String, val other: OtherLibrary?)

/** Nothing can be synced before the person has done something in the settings; [message] says what. */
class SignInNeeded(message: String) : Exception(message)

/**
 * Who the server takes this phone for, and whose library is on it. The two are always
 * the same: the queue of one account never goes to another, nor to another server.
 */
class SignIn(private val settings: AppSettings, db: NekoDatabase) {
    private val syncDao = db.syncStateDao()
    private val postDao = db.postDao()
    private val outboxDao = db.outboxDao()
    private val asking = Asking()

    suspend fun ask(server: String, username: String, password: String): NewSignIn {
        val answer = asking.once {
            ApiFactory.create(server).tokenLogin(TokenLoginRequestDto(username, password, label = "Android"))
        }
        try {
            val account = Account(ApiFactory.normalizeBaseUrl(server), keyOf(server), answer.id, answer.username)
            return NewSignIn(account, answer.token, otherThan(account))
        } catch (e: Throwable) { // cancelled, too
            endToken(server, answer.token)
            throw e
        }
    }

    /** Instead of [accept]. */
    fun decline(new: NewSignIn) = endToken(new.account.server, new.token)

    /** From now on the library here is this account's; after [SyncManager.startOver], if it was another's. */
    suspend fun accept(new: NewSignIn) {
        remember(new.account)
        replaceLogin { settings.signIn(new.account.server, new.token, new.account.name) }
    }

    suspend fun signOut() {
        val state = syncDao.get() ?: SyncStateEntity()
        // An app up to 4.7.0 had it, and this one has not synced yet: the last moment to write down whose it is.
        if (state.accountName == null && settings.signedInAt != null) {
            syncDao.setState(state.copy(server = settings.signedInAt, accountName = settings.accountUsername))
        }
        replaceLogin { settings.signOut() }
    }

    /** The token of the login that is over ends at the address it was given at. */
    private fun replaceLogin(change: () -> Unit) {
        val server = settings.signedInAt
        val token = settings.tokenThere
        change()
        if (server != null && token != null) endToken(server, token)
    }

    /** Nobody waits for it: when the server is out of reach, or does not know how, the token stays valid there. */
    private fun endToken(server: String, token: String) {
        afterwards.launch { runCatching { ApiFactory.create(server, token).endToken() } }
    }

    /** Before anything is sent or fetched: that it is for the account whose library is here. */
    suspend fun confirm(): NekoBooruApi {
        val signedInAt = settings.signedInAt ?: throw SignInNeeded("Log in under Settings first.")
        val state = syncDao.get() ?: SyncStateEntity()
        if (settings.apiToken == null) {
            // Another address. The token goes there only if it is the same server.
            if (state.serverKey == null || keyOf(settings.serverUrl) != state.serverKey) {
                throw SignInNeeded(
                    "You are logged in at $signedInAt, and ${settings.serverUrl} is not known to be the same server. " +
                        "Log in there under Settings, or put the old address back."
                )
            }
            settings.serverHasMoved()
        }
        val api = ApiFactory.create(settings.serverUrl, settings.apiToken)
        val me = try {
            asking.once { api.me() }
        } catch (e: Refused) {
            throw if (e.status == 401) SignInNeeded("The server does not know this login any more. Log in again under Settings.") else e
        }
        val server = ApiFactory.normalizeBaseUrl(settings.serverUrl)
        val account = Account(server, state.serverKey ?: keyOf(server), me.id, me.username)
        // An app up to 4.7.0 did not write down whose library it had. It was that of who is still logged in.
        val other = if (state.accountName == null) null else otherThan(account)
        if (other != null) {
            throw SignInNeeded("The library on this phone is that of ${other.holder}. Log in again under Settings.")
        }
        remember(account)
        settings.everyoneSees = me.serverLibrary?.mustAdd == true
        return api
    }

    private suspend fun remember(account: Account) {
        val state = syncDao.get() ?: SyncStateEntity()
        val now = state.copy(
            server = account.server, serverKey = account.serverKey ?: state.serverKey,
            accountId = account.id, accountName = account.name,
        )
        if (now != state) syncDao.setState(now)
    }

    private suspend fun otherThan(account: Account): OtherLibrary? {
        val state = syncDao.get() ?: SyncStateEntity()
        val unsent = outboxDao.count()
        if (state.accountName == null) {
            val empty = unsent == 0 && postDao.count() == 0
            return if (empty) null else OtherLibrary(null, mayBeTheSame = true, unsent)
        }
        val other = OtherLibrary("${state.accountName} at ${state.server}", mayBeTheSame = false, unsent)
        val sameAddress = state.server == account.server
        return when {
            state.accountName != account.name || state.accountId.let { it != null && it != account.id } -> other
            state.serverKey == null || account.serverKey == null -> if (sameAddress) null else other.copy(mayBeTheSame = true)
            state.serverKey == account.serverKey -> null
            // Another server, unless it has lost its key.
            else -> other.copy(mayBeTheSame = sameAddress)
        }
    }

    private suspend fun keyOf(server: String): String? = try {
        ApiFactory.create(server).server().publicKey
    } catch (e: CancellationException) {
        throw e
    } catch (e: IOException) {
        throw e
    } catch (e: Exception) {
        null // it does not know the question
    }

    private companion object {
        /** Goes on when the screen that asked is closed. */
        val afterwards = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    }
}
