package com.nekobooru.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.nekobooru.app.data.AppSettings
import com.nekobooru.app.data.RefusedChange
import com.nekobooru.app.data.SyncManager
import com.nekobooru.app.data.SyncRepository
import com.nekobooru.app.data.db.NekoDatabase
import com.nekobooru.app.data.db.PendingChangeEntity
import com.nekobooru.app.data.db.PostEntity
import com.nekobooru.app.data.searchLibrary
import com.nekobooru.app.sync.SyncScheduler
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

data class GalleryUiState(
    val query: String = "",
    val visibleSafety: Set<String> = com.nekobooru.app.data.Safety.ALL,
    val posts: List<PostEntity> = emptyList(),
    /** The changes that the server did not take. */
    val refused: List<RefusedChange> = emptyList(),
    val loading: Boolean = false,
    val error: String? = null,
    val lastSyncedAt: Long = 0,
)

class GalleryViewModel(app: Application) : AndroidViewModel(app) {
    private val settings = AppSettings(app)
    private val repo = SyncRepository(NekoDatabase.get(app))

    private val query = MutableStateFlow("")
    private val safety = MutableStateFlow(settings.visibleSafety)
    private val loading = MutableStateFlow(false)
    private val error = MutableStateFlow<String?>(null)

    private val filters = combine(query, safety) { q, s -> q to s }

    // The offline cache; pools are only read by the pool: filter.
    private val library = combine(
        repo.postDao.observeVisible(), repo.poolDao.observeVisible(), repo.observeProblems(), ::Triple,
    )

    // UI is backed by Room, so the gallery works offline and updates live.
    val state: StateFlow<GalleryUiState> = combine(
        filters, loading, error, settings.observeLastSyncedAt(), library,
    ) { (q, saf), isLoading, err, synced, (posts, pools, problems) ->
        GalleryUiState(
            query = q,
            visibleSafety = saf,
            posts = searchLibrary(posts.filter { it.safety in saf }, pools, q),
            refused = problems,
            loading = isLoading,
            error = err,
            lastSyncedAt = synced,
        )
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), GalleryUiState())

    val serverUrl: String get() = settings.serverUrl
    val everyoneSees: Boolean get() = settings.everyoneSees

    // All distinct tags from the offline cache, ordered by frequency (for
    // autocomplete). Recomputed only when the cached posts change.
    private val allTags: StateFlow<List<String>> = repo.observeAllTags()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    /** Tag suggestions for the term currently being typed (after the last space). */
    val suggestions: StateFlow<List<String>> = combine(query, allTags) { q, tags ->
        val lastTok = q.substringAfterLast(' ')
        val neg = lastTok.startsWith("-")
        val term = (if (neg) lastTok.drop(1) else lastTok).trim().lowercase()
        if (term.isEmpty()) return@combine emptyList()
        val alreadyTyped = q.lowercase().split(Regex("\\s+"))
            .map { it.removePrefix("-") }.toSet()
        tags.asSequence()
            .filter { it.lowercase().contains(term) && it.lowercase() !in alreadyTyped }
            .sortedByDescending { it.lowercase().startsWith(term) } // prefix matches first
            .take(12)
            .toList()
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    /** Complete the current term with [tag] and leave a trailing space for the next. */
    fun applySuggestion(tag: String) {
        val q = query.value
        val cut = q.lastIndexOf(' ')
        val prefix = if (cut >= 0) q.substring(0, cut + 1) else ""
        val neg = q.substringAfterLast(' ').startsWith("-")
        query.value = prefix + (if (neg) "-" else "") + tag + " "
    }

    // Remembered gallery scroll position so returning from a post restores it
    // (the VM survives navigation; the composable's grid state does not).
    var scrollIndex = 0
    var scrollOffset = 0

    fun onQueryChange(q: String) { query.value = q }

    /** Toggle whether a safety level (safe/sketchy/unsafe) is shown; persisted. */
    fun toggleSafety(level: String) {
        val next = safety.value.toMutableSet().apply { if (!add(level)) remove(level) }
        safety.value = next
        settings.visibleSafety = next
    }

    fun tryAgain(refused: PendingChangeEntity) {
        viewModelScope.launch {
            repo.tryAgain(refused, everyoneSees)
            sync()
        }
    }

    fun discard(refused: PendingChangeEntity) {
        viewModelScope.launch {
            repo.discard(refused)
            sync()
        }
    }

    /** Push queued offline changes, pull updates, and refresh the cache. */
    fun sync() {
        loading.value = true
        error.value = null
        viewModelScope.launch {
            SyncManager.sync(getApplication())
                .onFailure { error.value = it.message ?: "Failed to reach server" }
            loading.value = false
            // Mirror originals offline in the background per the policy.
            SyncScheduler.requestOneShot(getApplication())
        }
    }
}
