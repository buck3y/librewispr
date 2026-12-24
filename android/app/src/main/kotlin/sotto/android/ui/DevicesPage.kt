package sotto.android.ui

import android.Manifest
import android.content.pm.PackageManager
import android.text.format.DateFormat
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.clearText
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import sotto.android.Devices.Stage
import sotto.android.MainActivity
import sotto.android.ScanActivity
import sotto.android.app
import sotto.android.appName
import java.time.Instant
import java.time.ZoneId
import java.util.Date

private val PLAIN = KeyboardOptions(KeyboardCapitalization.None, autoCorrectEnabled = false, imeAction = ImeAction.Next)

/** Settings > Devices: the same words, snippets and styles on all of someone's devices. The same words as in the desktop app's SyncSection.qml. */
@Composable
fun DevicesPage(activity: MainActivity, onBack: () -> Unit) = Page("Devices") {
    val app = activity.app
    val s = app.devices.state
    val name = activity.appName
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Notices(activity)
        if (s.error.isNotEmpty()) Note(s.error, size = 15, color = look.bad)
        if (s.blocked) AllowHome(activity)
        when {
            s.stage != Stage.NONE -> Meeting(activity)
            s.on -> Synced(activity)
            else -> {
                Note(
                    "Use the same words, snippets and styles on all your devices, through a server of your own. Everything is locked before it leaves this device, and the server never gets the key. " +
                        "Sync is new and hasn't been independently audited.", size = 15,
                )
                Note("It starts on a computer: set it up there, in $name's Settings, under Devices. Then this phone can join.", size = 15)
                Join(activity)
            }
        }
    }
    Btn("Back", Modifier.padding(top = 24.dp), onClick = onBack)
}

/** What the user should know about their devices, here and on the Home page. */
@Composable
fun Notices(activity: MainActivity) {
    val devices = activity.app.devices
    val s = devices.state
    for (text in s.notices) Banner(text, "OK") { devices.noticed() }
    if (s.removed) Card {
        Text("The server says that this phone was removed from your devices", size = 17, weight = FontWeight.SemiBold)
        Note("Take away what came from the others? What you said or added here stays either way. If nobody removed this phone, keep everything, and ask whoever runs the server.")
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Btn("Take away", primary = true, enabled = !s.busy) { devices.afterRemoval(takeAway = true) }
            Btn("Keep everything", enabled = !s.busy) { devices.afterRemoval(takeAway = false) }
        }
    }
}

/** Since Android 17, an app has to ask before it talks to anything in the house. */
@Composable
private fun AllowHome(activity: MainActivity) {
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok -> if (ok) activity.app.devices.tryAgain() }
    Note("Your server is in your home. Android will ask about \"nearby devices\", and that is what it means.")
    Btn("Allow it", primary = true) { ask.launch(Manifest.permission.ACCESS_LOCAL_NETWORK) }
}

@Composable
private fun Join(activity: MainActivity) = Card {
    val app = activity.app
    val s = app.devices.state
    val link = rememberTextFieldState()
    val code = rememberTextFieldState()
    val own = rememberTextFieldState()
    var typing by rememberSaveable { mutableStateOf(false) }
    val isLink = link.text.trim().startsWith("sotto:")
    fun join(from: String) = app.devices.join(from.trim(), link.text.trim().toString(), code.text.trim().toString(), own.text.trim().toString())
    val scan = rememberLauncherForActivityResult(ScanActivity.Scan()) { if (it != null) join(it) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok -> if (ok) scan.launch(Unit) else typing = true }
    Text("Join my other devices", size = 17, weight = FontWeight.SemiBold)
    Note("On a device that already syncs, open Settings and choose \"Connect another device\". Scan the code that it shows here" + if (typing) ", or paste the link below it, or type the address and the code." else ".")
    if (typing) {
        Field(link, "Link or address", options = PLAIN)
        if (!isLink) Field(code, "Code", options = PLAIN)
    }
    Field(own, "Name of this device: ${app.devices.ownName}", options = KeyboardOptions(KeyboardCapitalization.Words, imeAction = ImeAction.Done))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (typing) Btn(if (s.busy) "One moment" else "Join", primary = true, enabled = !s.busy && link.text.isNotBlank() && (isLink || code.text.isNotBlank())) { join(if (isLink) link.text.toString() else "") }
        Btn(if (s.busy && !typing) "One moment" else "Scan the code", primary = !typing, enabled = !s.busy) {
            if (activity.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) scan.launch(Unit) else camera.launch(Manifest.permission.CAMERA)
        }
        if (!typing) Btn("Type it instead") { typing = true }
    }
}

/** On the way in: wait for the other device, compare the number, wait for the other "yes". */
@Composable
private fun Meeting(activity: MainActivity) = Card {
    val app = activity.app
    val s = app.devices.state
    when {
        s.stage == Stage.WAITING -> Note("Looking for the other device", size = 15)
        s.stage == Stage.CHECK && !s.agreed -> {
            Note("Do both devices show this number?", size = 15)
            Title(s.number, Modifier.semantics { contentDescription = "Number: ${s.number}" }, 46)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Btn("Yes, the same", primary = true, enabled = !s.busy) { app.devices.answer(true) }
                Btn("No", danger = true) { app.devices.answer(false) }
            }
        }
        else -> Note("Now say yes on the other device", size = 15)
    }
    if (s.stage != Stage.CHECK || s.agreed) Btn("Cancel") { app.devices.answer(false) }
}

@Composable
private fun ColumnScope.Synced(activity: MainActivity) {
    val app = activity.app
    val s = app.devices.state
    var more by rememberSaveable { mutableStateOf(false) }
    Column {
        for (d in s.devices) key(d.id) {
            val seen = if (d.here) s.last else d.seen
            SettingRow(d.name + if (d.here) " (this one)" else "", if (seen > 0) "Last synced: ${whenWas(activity, seen)}" else "Hasn't synced yet") {
                if (d.here) Btn("Sync now", enabled = !s.busy) { app.devices.syncNow() } else Sure("Remove", "Really remove", !s.busy) { app.devices.remove(d.id) }
            }
        }
        if (s.devices.isEmpty()) SettingRow("This phone", "Hasn't synced yet") { Btn("Sync now", enabled = !s.busy) { app.devices.syncNow() } }
        SettingRow("Words, snippets and styles", "With what ${activity.appName} has learned. Other settings never leave this device.") { Note("Always") }
        ToggleRow("History", "What you dictate here goes to your devices that have this on too. Deleting something then deletes it on all of them.", s.history) { app.devices.switch("history", it) }
        ToggleRow("Recordings", "Text and notes, to read here. The sound and the pictures of slides stay on the device that recorded them.", s.recordings) { app.devices.switch("recordings", it) }
        ToggleRow("Only on Wi-Fi in the background", "${activity.appName} looks for news once an hour while it's closed, and whenever you open it or its keyboard. Off: also with mobile data.", app.prefs.syncOnWifi) {
            app.prefs.syncOnWifi = it
            app.devices.schedule(again = true)
        }
        SettingRow("Server", s.server, last = !more) { Btn(if (more) "Less" else "More") { more = !more } }
        if (more) {
            val moved = rememberTextFieldState()
            Column(Modifier.padding(vertical = 14.dp), Arrangement.spacedBy(10.dp)) {
                Text("The server has moved", size = 16, weight = FontWeight.Medium)
                Note("Your account has to be on the new one already.", size = 13)
                Field(moved, "New address", options = PLAIN)
                Btn("Change", enabled = !s.busy && moved.text.isNotBlank()) {
                    app.devices.move(moved.text.toString())
                    moved.clearText()
                }
            }
            SettingRow("Stop on this device", "What came from your other devices goes from this phone. What you said or added here stays.", last = true) { Sure("Stop", "Really stop", !s.busy) { app.devices.stop() } }
        }
        Note("Sync is new and hasn't been independently audited. It's locked on your devices, and the server can see when and roughly how much, but not what.", Modifier.padding(top = 14.dp), 13, look.faint)
    }
}

/** Something that can't be taken back asks once more. */
@Composable
private fun Sure(first: String, then: String, enabled: Boolean, onSure: () -> Unit) {
    var sure by remember { mutableStateOf(false) }
    Btn(if (sure) then else first, danger = true, enabled = enabled) {
        if (sure) onSure()
        sure = !sure
    }
}

private fun whenWas(activity: MainActivity, at: Long): String {
    if (System.currentTimeMillis() / 1000 - at < 90) return "just now"
    return "${dayName(Instant.ofEpochSecond(at).atZone(ZoneId.systemDefault()).toLocalDate())}, ${DateFormat.getTimeFormat(activity).format(Date(at * 1000))}"
}

// --- styles --------------------------------------------------------------------------------------------------------------

private val KINDS = listOf(
    Triple("chat", "Personal chat", "WhatsApp, Signal, Telegram, Messages"),
    Triple("work", "Work chat", "Slack, Teams, Google Chat"),
    Triple("email", "Email", "Gmail, Outlook, Proton Mail"),
    Triple("prompts", "Terminal and AI", "Termux, Claude, ChatGPT"),
    Triple("other", "Everything else", "Documents, notes and any other app"),
)

/** The same choices as on the desktop's Style page. */
@Composable
fun StylePage(activity: MainActivity, onBack: () -> Unit) = Page("Style", "Choose how your words are written in each kind of app.") {
    val app = activity.app
    val styles = stored(activity, emptyList()) { app.store.styles() }.associateBy { it.category }
    for ((n, kind) in KINDS.withIndex()) {
        val (id, title, apps) = kind
        SettingRow(title, "Used in $apps", last = n == KINDS.size - 1, below = true) {
            Segments(listOf("formal" to "Formal", "casual" to "Casual", "very_casual" to "very casual"), styles[id]?.style.orEmpty()) { app.background.execute { app.store.setStyle(id, it) } }
        }
    }
    Note("Casual has lighter punctuation, and very casual has no capitals. " + if (app.canWrite) "Basic clean-up writes all three the same: they need the clean-up model from the Models page." else "They need a clean-up model, which takes a phone with 6 GB of memory. On this one, all three are written the same.", Modifier.padding(top = 8.dp))
    Spacer(Modifier.height(8.dp).fillMaxWidth())
    Btn("Back", Modifier.padding(top = 16.dp), onClick = onBack)
}
