package com.nekobooru.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.nekobooru.app.data.RefusedChange
import com.nekobooru.app.data.db.PendingChangeEntity

/** Every change that the server did not take, also of what is not shown any more. */
@Composable
fun RefusedChangesDialog(
    refused: List<RefusedChange>,
    everyoneSees: Boolean,
    onTryAgain: (PendingChangeEntity) -> Unit,
    onDiscard: (PendingChangeEntity) -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Not taken by the server") },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                refused.forEachIndexed { i, it ->
                    if (i > 0) HorizontalDivider()
                    RefusedNotice(it, everyoneSees, onTryAgain, onDiscard)
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}

/** Why the server did not take a change, and what can be done about it. */
@Composable
fun RefusedNotice(
    refused: RefusedChange,
    everyoneSees: Boolean,
    onTryAgain: (PendingChangeEntity) -> Unit,
    onDiscard: (PendingChangeEntity) -> Unit,
) {
    val change = refused.change
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(listOfNotNull(whatOf(change), refused.name).joinToString(": "), style = MaterialTheme.typography.titleSmall)
        Text("Not taken: ${change.problem}", color = MaterialTheme.colorScheme.error)
        Text(
            (if (change.isNewPost) "It" else "This change") + " is only on this phone${if (change.stopped) ", and is not sent again by itself." else " so far. The next sync tries again."}",
        )
        if (change.stopped && change.isNewPost && everyoneSees) EveryoneSeesNotice()
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (change.stopped) OutlinedButton(onClick = { onTryAgain(change) }) { Text("Try again") }
            OutlinedButton(onClick = { onDiscard(change) }) {
                Text(if (change.isNewPost) "Remove from this phone" else "Take it back")
            }
        }
    }
}

private fun whatOf(change: PendingChangeEntity): String = when {
    change.isNewPost -> "New post"
    change.type == "favorite" -> if (change.op == "upsert") "New favorite" else "No longer a favorite"
    change.type == "pool" -> if (change.op == "upsert") "Pool" else "Deleted pool"
    else -> if (change.op == "upsert") "Tags and rating" else "Deleted post"
}
