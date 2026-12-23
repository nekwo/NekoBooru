package com.nekobooru.app.ui

import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nekobooru.app.data.NewSignIn
import com.nekobooru.app.data.OfflinePolicy
import com.nekobooru.app.data.ThemeMode
import com.nekobooru.app.ui.SettingsAnswer.About
import java.text.DateFormat
import java.util.Date

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(vm: SettingsViewModel, onBack: () -> Unit) {
    val state by vm.state.collectAsStateWithLifecycle()
    val context = LocalContext.current

    state.undecided?.let { OtherLibraryDialog(it, onGoOn = vm::goOn, onCancel = vm::cancelLogin) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Settings") },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
                    }
                },
            )
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            OutlinedTextField(
                value = state.serverUrl,
                onValueChange = vm::onServerUrlChange,
                label = { Text("Server URL") },
                placeholder = { Text("http://192.168.0.2:8772") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Answer(state.answer, About.CONNECTION)
            OutlinedButton(onClick = vm::testConnection, enabled = !state.testing) {
                if (state.testing) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(end = 8.dp),
                        strokeWidth = 2.dp,
                    )
                }
                Text("Test connection")
            }

            HorizontalDivider()

            Text("Account", style = MaterialTheme.typography.titleMedium)
            if (state.loggedIn) {
                Text(
                    "Logged in as ${state.accountUsername}.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                OutlinedButton(onClick = vm::logout) { Text("Log out") }
            } else {
                Text(
                    if (state.signedInAt == null) "Log in with your NekoBooru account so the app can pull and add content " +
                        "on your behalf."
                    else "You are logged in as ${state.accountUsername} at ${state.signedInAt}. If that server has the " +
                        "address above now, tap Test connection to go on there. Otherwise log in to the other one.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedTextField(
                    value = state.loginUsername,
                    onValueChange = vm::onLoginUsernameChange,
                    label = { Text("Username") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = state.loginPassword,
                    onValueChange = vm::onLoginPasswordChange,
                    label = { Text("Password") },
                    singleLine = true,
                    visualTransformation = PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth(),
                )
                Answer(state.answer, About.ACCOUNT)
                Button(onClick = vm::login, enabled = !state.loggingIn) {
                    if (state.loggingIn) {
                        CircularProgressIndicator(
                            modifier = Modifier.padding(end = 8.dp),
                            strokeWidth = 2.dp,
                        )
                    }
                    Text("Log in")
                }
            }

            HorizontalDivider()

            Text("Theme", style = MaterialTheme.typography.titleMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ThemeMode.entries.forEach { mode ->
                    FilterChip(
                        selected = state.themeMode == mode,
                        onClick = { vm.onThemeChange(mode) },
                        label = { Text(mode.name.lowercase().replaceFirstChar { it.uppercase() }) },
                    )
                }
            }

            HorizontalDivider()

            Text("Offline collection", style = MaterialTheme.typography.titleMedium)
            Text(
                "Thumbnails for every synced post are always cached for offline browsing. " +
                    "This sets how many posts' full-resolution files are mirrored to the " +
                    "device (newest first). Originals download in the background.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            OfflinePolicy.entries.forEach { policy ->
                RetentionOption(
                    selected = state.offlinePolicy == policy,
                    title = policy.label,
                    subtitle = if (policy == OfflinePolicy.EVERYTHING)
                        "Mirror the whole media library, however large."
                    else "Keep the ${policy.limit} newest posts' full files offline.",
                    onClick = { vm.onOfflinePolicyChange(policy) },
                )
            }
            Text(
                "Originals saved on this device: ${state.cachedOriginals}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            HorizontalDivider()

            Text("Storage folder", style = MaterialTheme.typography.titleMedium)
            Text(
                "Choose a folder to store original files in. They'll live there as normal " +
                    "files any app or file manager can open. Leave as app storage to keep them " +
                    "private. Changing this applies to newly-downloaded originals.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            val folderPicker = rememberLauncherForActivityResult(
                ActivityResultContracts.OpenDocumentTree()
            ) { uri ->
                if (uri != null) {
                    context.contentResolver.takePersistableUriPermission(
                        uri,
                        Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                    )
                    vm.onStorageFolderChange(uri.toString())
                }
            }
            Text("Current: ${state.storageLabel}", style = MaterialTheme.typography.bodyMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { folderPicker.launch(null) }) { Text("Choose folder…") }
                if (state.storageLabel != "App storage (private)") {
                    TextButton(onClick = { vm.onStorageFolderChange(null) }) { Text("Use app storage") }
                }
            }
            Answer(state.answer, About.STORAGE)
            if (state.storageLabel != "App storage (private)") {
                OutlinedButton(onClick = vm::migrateToFolder, enabled = !state.migrating) {
                    if (state.migrating) {
                        CircularProgressIndicator(
                            modifier = Modifier.padding(end = 8.dp).size(18.dp),
                            strokeWidth = 2.dp,
                        )
                    }
                    Text("Move existing files into this folder")
                }
            }

            HorizontalDivider()

            Answer(state.answer, About.SYNC)
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Button(onClick = vm::syncNow, enabled = !state.syncing) {
                    if (state.syncing) {
                        CircularProgressIndicator(
                            modifier = Modifier.padding(end = 8.dp),
                            strokeWidth = 2.dp,
                        )
                    }
                    Text("Sync now")
                }
                Text(lastSyncedText(state.lastSyncedAt), style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

/** Goes above the button that was tapped: it moves the button down and takes its place, so it is in view. */
@Composable
private fun Answer(answer: SettingsAnswer?, about: About) {
    if (answer?.about == about) Text(answer.text, color = MaterialTheme.colorScheme.primary)
}

/** Before the library on this phone, and what was not sent yet, makes way for another account's. */
@Composable
private fun OtherLibraryDialog(new: NewSignIn, onGoOn: (startOver: Boolean) -> Unit, onCancel: () -> Unit) {
    val other = new.other ?: return
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text(if (other.mayBeTheSame) "Is this the same library?" else "Another library") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("This phone has the library of ${other.holder ?: "an account that is not known any more"}.")
                val now = "${new.account.name} at ${new.account.server}"
                Text(if (now == other.holder) "The server at this address is not the same as before." else "You are logging in as $now.")
                Text(
                    if (other.unsent == 0) "Every change made here was sent. Starting with an empty library removes only the copies on this phone, those in the storage folder too."
                    else "Changes made here that were not sent yet: ${other.unsent}. Starting with an empty library loses them. " +
                        "To keep them, cancel, and log in to the old one to sync first.",
                    color = if (other.unsent == 0) Color.Unspecified else MaterialTheme.colorScheme.error,
                )
            }
        },
        confirmButton = {
            Column(horizontalAlignment = Alignment.End) {
                if (other.mayBeTheSame) TextButton(onClick = { onGoOn(false) }) { Text("It is the same, go on") }
                TextButton(onClick = { onGoOn(true) }) { Text("Start with an empty library") }
                TextButton(onClick = onCancel) { Text("Cancel") }
            }
        },
    )
}

@Composable
private fun RetentionOption(
    selected: Boolean,
    title: String,
    subtitle: String,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .selectable(selected = selected, onClick = onClick),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        RadioButton(selected = selected, onClick = onClick)
        Column {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            Text(
                subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

private fun lastSyncedText(ts: Long): String {
    if (ts <= 0) return "Never synced"
    val fmt = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT)
    return "Last synced ${fmt.format(Date(ts))}"
}
