package com.nekobooru.app.ui

import android.app.Application
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.nekobooru.app.data.ApiFactory
import com.nekobooru.app.data.AppSettings
import com.nekobooru.app.data.ConnectionTester
import com.nekobooru.app.data.NewSignIn
import com.nekobooru.app.data.OfflinePolicy
import com.nekobooru.app.data.Refused
import com.nekobooru.app.data.RetentionManager
import com.nekobooru.app.data.SignIn
import com.nekobooru.app.data.SignInNeeded
import com.nekobooru.app.data.SyncManager
import com.nekobooru.app.data.ThemeMode
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.sync.SyncScheduler
import com.nekobooru.app.ui.SettingsAnswer.About
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** What a button of the settings page answered; [about] is where on the page it shows. */
data class SettingsAnswer(val about: About, val text: String) {
    enum class About { CONNECTION, ACCOUNT, STORAGE, SYNC }
}

data class SettingsUiState(
    val serverUrl: String = AppSettings.DEFAULT_SERVER_URL,
    val accountUsername: String? = null,
    val signedInAt: String? = null,
    val loginUsername: String = "",
    val loginPassword: String = "",
    val loggingIn: Boolean = false,
    val offlinePolicy: OfflinePolicy = OfflinePolicy.RECENT_100,
    val themeMode: ThemeMode = ThemeMode.SYSTEM,
    val storageLabel: String = "App storage (private)",
    val cachedOriginals: Int = 0,
    val syncing: Boolean = false,
    val testing: Boolean = false,
    val migrating: Boolean = false,
    val lastSyncedAt: Long = 0,
    val answer: SettingsAnswer? = null,
    /** A login that waits for an answer: the library on this phone is another one's. */
    val undecided: NewSignIn? = null,
) {
    /** At the address above. */
    val loggedIn: Boolean get() = signedInAt == ApiFactory.normalizeBaseUrl(serverUrl)
}

class SettingsViewModel(app: Application) : AndroidViewModel(app) {
    private val settings = AppSettings(app)
    private val db = NekoDatabase.get(app)
    private val postDao = db.postDao()
    private val signIn = SignIn(settings, db)

    private val _state = MutableStateFlow(
        SettingsUiState(
            serverUrl = settings.serverUrl,
            accountUsername = settings.accountUsername,
            signedInAt = settings.signedInAt,
            offlinePolicy = settings.offlinePolicy,
            themeMode = settings.themeMode,
            storageLabel = storageLabel(),
        )
    )
    val state: StateFlow<SettingsUiState> = _state.asStateFlow()

    init {
        refreshCachedCount()
        viewModelScope.launch {
            settings.observeLastSyncedAt().collect { _state.value = _state.value.copy(lastSyncedAt = it) }
        }
    }

    /** Set (or clear, with null) the user storage folder; mirror into it next pass. */
    fun onStorageFolderChange(treeUri: String?) {
        settings.exportTreeUri = treeUri
        _state.value = _state.value.copy(storageLabel = storageLabel())
        SyncScheduler.requestOneShot(getApplication())
    }

    /** Move existing app-private originals into the chosen folder. */
    fun migrateToFolder() {
        _state.value = _state.value.copy(migrating = true, answer = null)
        viewModelScope.launch {
            val moved = RetentionManager(getApplication()).migrateToExportFolder()
            refreshCachedCount()
            _state.value = _state.value.copy(
                migrating = false,
                answer = SettingsAnswer(About.STORAGE, "Moved $moved file(s) into the folder"),
            )
        }
    }

    private fun storageLabel(): String {
        val uri = settings.exportTreeUri ?: return "App storage (private)"
        val name = runCatching {
            DocumentFile.fromTreeUri(getApplication(), Uri.parse(uri))?.name
        }.getOrNull()
        return name ?: "Custom folder"
    }

    fun onThemeChange(mode: ThemeMode) {
        _state.value = _state.value.copy(themeMode = mode)
        settings.themeMode = mode
        AppThemeState.mode.value = mode   // apply immediately app-wide
    }

    fun onServerUrlChange(url: String) {
        _state.value = _state.value.copy(serverUrl = url)
        settings.serverUrl = url
    }

    /** Change how much is mirrored offline; kicks a background pass to apply it. */
    fun onOfflinePolicyChange(policy: OfflinePolicy) {
        _state.value = _state.value.copy(offlinePolicy = policy)
        settings.offlinePolicy = policy
        // Download newly-needed originals (or evict) in the background.
        SyncScheduler.requestOneShot(getApplication())
    }

    /** Probe the server and report a precise diagnosis (does not change data). */
    fun testConnection() {
        _state.value = _state.value.copy(testing = true, answer = null)
        viewModelScope.launch {
            // At a new address this finds out whether the account can go on there.
            val refused = if (settings.signedInAt == null) null else runCatching { signIn.confirm() }.exceptionOrNull()
            val result = (refused as? SignInNeeded)?.message
                ?: ConnectionTester.test(_state.value.serverUrl, settings.apiToken)
            _state.value = _state.value.copy(
                testing = false, answer = SettingsAnswer(About.CONNECTION, result), signedInAt = settings.signedInAt,
            )
        }
    }

    fun onLoginUsernameChange(username: String) {
        _state.value = _state.value.copy(loginUsername = username)
    }

    fun onLoginPasswordChange(password: String) {
        _state.value = _state.value.copy(loginPassword = password)
    }

    /**
     * Log in against the configured server and store the token it returns.
     * Every endpoint (including sync and media) requires this now - there's
     * no session cookie fallback here, unlike the web UI, since a mobile app
     * has no cookie jar shared with a browser.
     */
    fun login() {
        val cur = _state.value
        if (cur.loggingIn) return // tapped twice: each would get a token
        val username = cur.loginUsername.trim()
        if (username.isEmpty() || cur.loginPassword.isEmpty()) {
            _state.value = cur.copy(answer = SettingsAnswer(About.ACCOUNT, "Enter your username and password."))
            return
        }
        _state.value = cur.copy(loggingIn = true, answer = null)
        viewModelScope.launch {
            try {
                val new = signIn.ask(cur.serverUrl, username, cur.loginPassword)
                if (new.other == null) accept(new) else _state.value = _state.value.copy(loggingIn = false, undecided = new)
            } catch (e: Exception) {
                _state.value = _state.value.copy(
                    loggingIn = false, answer = SettingsAnswer(About.ACCOUNT, "Could not log in: ${loginErrorMessage(e)}"),
                )
            }
        }
    }

    private suspend fun accept(new: NewSignIn) {
        signIn.accept(new)
        _state.value = _state.value.copy(
            serverUrl = settings.serverUrl,
            accountUsername = settings.accountUsername,
            signedInAt = settings.signedInAt,
            loggingIn = false,
            loginPassword = "",
            answer = null, // the page says who is logged in
        )
    }

    /** The answer to [SettingsUiState.undecided]: go on with the library that is here, or [startOver] with an empty one. */
    fun goOn(startOver: Boolean) {
        val new = _state.value.undecided ?: return
        _state.value = _state.value.copy(loggingIn = true, undecided = null)
        viewModelScope.launch {
            if (startOver) SyncManager.startOver(getApplication())
            accept(new)
            refreshCachedCount()
        }
    }

    fun cancelLogin() {
        val new = _state.value.undecided ?: return // answered already, and its token may be in use
        signIn.decline(new)
        _state.value = _state.value.copy(
            undecided = null, loginPassword = "",
            answer = SettingsAnswer(About.ACCOUNT, "Not logged in. Nothing was changed."),
        )
    }

    /** The app was closed with the question open. */
    override fun onCleared() {
        _state.value.undecided?.let(signIn::decline)
    }

    fun logout() {
        viewModelScope.launch {
            signIn.signOut()
            val unsent = db.outboxDao().count()
            val kept = if (unsent == 0) "" else " Changes that wait to be sent: $unsent. They go once you log in again."
            _state.value = _state.value.copy(
                accountUsername = null, signedInAt = null, answer = SettingsAnswer(About.ACCOUNT, "Logged out.$kept"),
            )
        }
    }

    private fun loginErrorMessage(e: Exception): String = when {
        e is Refused && e.status == 401 -> "invalid username or password"
        e is Refused && e.status == 403 -> "that account has been deactivated"
        else -> e.message ?: e.javaClass.simpleName
    }

    /**
     * Manual "Sync now": runs the quick interactive pass (push/pull + thumbnails)
     * and enqueues the background worker to mirror originals per the policy.
     */
    fun syncNow() {
        _state.value = _state.value.copy(syncing = true, answer = null)
        viewModelScope.launch {
            val result = SyncManager.sync(getApplication())
            _state.value = _state.value.copy(
                syncing = false,
                signedInAt = settings.signedInAt,
                answer = SettingsAnswer(About.SYNC, result.fold({ "Synced" }, { it.message ?: "Sync failed" })),
            )
            refreshCachedCount()
            SyncScheduler.ensureScheduled(getApplication())
            SyncScheduler.requestOneShot(getApplication())   // mirror originals in the background
        }
    }

    private fun refreshCachedCount() {
        viewModelScope.launch {
            val count = postDao.cachedOriginalCount() // first: what the state is meanwhile must not be lost
            _state.value = _state.value.copy(cachedOriginals = count)
        }
    }
}
