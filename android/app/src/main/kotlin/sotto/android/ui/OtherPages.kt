package sotto.android.ui

import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.clearText
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.foundation.text.input.setTextAndPlaceCursorAtEnd
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import sotto.android.BuildConfig
import sotto.android.Glyphs
import sotto.android.MainActivity
import sotto.android.app
import sotto.android.appName
import sotto.core.Snippet
import sotto.core.Word

// --- dictionary --------------------------------------------------------------------------------------------------------

@Composable
fun WordsPage(activity: MainActivity) {
    val scroll = rememberScrollState()
    Page("Dictionary", "Your names and terms. ${activity.appName} fixes anything that sounds like one of them, and picks up new ones as you talk.", scroll) { Words(activity, scroll) }
}

@Composable
private fun ColumnScope.Words(activity: MainActivity, scroll: ScrollState) {
    val app = activity.app
    val words = stored(activity, null as List<Word>?) { app.store.words() }
    val word = rememberTextFieldState()
    val sounds = rememberTextFieldState()
    var bringing by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(activity.app.shared) { if (activity.app.shared.isNotEmpty()) bringing = true }
    LaunchedEffect(bringing) { if (bringing) scroll.animateScrollTo(0) }
    if (bringing) {
        Bring(activity, true) { bringing = it }
        Spacer(Modifier.height(22.dp))
    }
    val add = {
        val w = word.text.toString()
        val s = sounds.text.toString()
        if (w.isNotBlank()) {
            app.background.execute { app.store.addWord(w, s) }
            word.clearText()
            sounds.clearText()
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Field(word, "Word or name", options = KeyboardOptions(KeyboardCapitalization.None, autoCorrectEnabled = false, imeAction = ImeAction.Next))
        Field(
            sounds, "Misheard as (optional, comma separated)", options = KeyboardOptions(KeyboardCapitalization.None, autoCorrectEnabled = false, imeAction = ImeAction.Done),
            onDone = add,
        )
        Btn("Add word", Modifier.align(Alignment.End), primary = true, enabled = word.text.isNotBlank(), onClick = add)
    }
    if (words != null && words.isEmpty()) Note("Add your family's names, the places you go and the words of your trade: whatever a stranger would misspell.", Modifier.padding(top = 18.dp))
    for ((source, title) in listOf("you" to "Added by you", "fixed" to "Learned from your corrections", "notes" to "Learned from your notes", "used" to "Learned from how you talk")) {
        val some = words.orEmpty().filter { it.source == source }
        if (some.isEmpty()) continue
        Caption(title, Modifier.padding(top = 26.dp, bottom = 4.dp))
        for (w in some) Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            Text(w.word, size = 16)
            Note(w.sounds, Modifier.weight(1f))
            if (w.uses > 0) Note(if (w.uses == 1) "said once" else "said ${w.uses} times", size = 13, color = look.faint)
            IconBtn(Glyphs.TRASH, "Delete ${w.word}", look.faint) { app.background.execute { app.store.deleteWord(w) } }
        }
    }
    if (!bringing) Bring(activity, false) { bringing = it }
}

/** Words and snippets from another app, and the user's own to take along. While it is [open], it is at the top of the page. */
@Composable
private fun Bring(activity: MainActivity, open: Boolean, onOpen: (Boolean) -> Unit) {
    val app = activity.app
    val list = rememberTextFieldState()
    var said by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(activity.app.shared, open) {
        if (!open || activity.app.shared.isEmpty()) return@LaunchedEffect
        list.setTextAndPlaceCursorAtEnd(activity.app.shared)
        activity.app.shared = ""
    }
    val choose = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { it?.let { file -> app.background.execute { activity.read(file) } } }
    val save = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/csv")) { to ->
        if (to != null) app.background.execute {
            val ok = runCatching { activity.contentResolver.openOutputStream(to, "wt")!!.use { it.write(app.store.list().toByteArray()) } }.isSuccess
            activity.runOnUiThread { said = if (ok) "Saved" else "Couldn't save there" }
        }
    }
    val text = list.text.toString()
    val found by produceState("", text) { value = withContext(Dispatchers.Default) { sotto.core.bring(text).takeIf { it.any }?.toString().orEmpty() } }
    Card(Modifier.padding(top = if (open) 0.dp else 26.dp)) {
        Text("Bring your words from another app", size = 16, weight = FontWeight.SemiBold)
        Note("Paste a list, choose a CSV, or share a file to ${activity.appName}, in any layout. Words go here, and longer replacements become snippets. Yours can leave the same way.")
        if (said.isNotEmpty()) Note(said, color = look.good)
        if (!open) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Btn("Bring a list") { onOpen(true) }
            Btn("Save mine") { save.launch("${activity.appName.lowercase()}-words.csv") }
        } else {
            Field(list, "Priya\nKubernetes\nbtw -> by the way", minLines = 4, maxLines = 8, options = KeyboardOptions(KeyboardCapitalization.None, autoCorrectEnabled = false))
            if (text.isNotBlank()) Note(if (found.isEmpty()) "No words in this yet" else "Found $found")
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Btn("Add them", primary = true, enabled = found.isNotEmpty()) {
                    app.background.execute { app.store.bring(text) }
                    onOpen(false)
                }
                Btn("Choose a file") { choose.launch(arrayOf("text/*", "application/csv", "application/vnd.ms-excel", "application/octet-stream")) }
                Btn("Cancel") { onOpen(false) }
            }
        }
    }
}

// --- snippets ----------------------------------------------------------------------------------------------------------

@Composable
fun SnippetsPage(activity: MainActivity) = Page("Snippets", "Say a short phrase and get the long version: a link, an address, a message you send all the time.") {
    val app = activity.app
    val mine = stored(activity, null as List<Snippet>?) { app.store.snippets() }
    val trigger = rememberTextFieldState()
    val body = rememberTextFieldState()
    var editing by rememberSaveable { mutableStateOf(0L) }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Field(trigger, "When I say, for example \"my calendar link\"", options = KeyboardOptions(KeyboardCapitalization.None, imeAction = ImeAction.Next))
        Field(body, "Type this", minLines = 3, maxLines = 8)
        Row(Modifier.align(Alignment.End), Arrangement.spacedBy(8.dp)) {
            if (editing != 0L) Btn("Cancel") { trigger.clearText(); body.clearText(); editing = 0 }
            Btn("Save snippet", primary = true, enabled = trigger.text.isNotBlank() && body.text.isNotBlank()) {
                val (t, b, id) = Triple(trigger.text.toString(), body.text.toString(), editing)
                app.background.execute { app.store.saveSnippet(t, b, id) }
                trigger.clearText()
                body.clearText()
                editing = 0
            }
        }
    }
    for (s in mine.orEmpty()) Row(Modifier.fillMaxWidth().padding(top = 14.dp), Arrangement.spacedBy(4.dp), Alignment.CenterVertically) {
        Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
            Text(s.trigger, size = 16, weight = FontWeight.SemiBold)
            Text(s.text, size = 14, color = look.soft, maxLines = 3)
        }
        IconBtn(Glyphs.PEN, "Edit ${s.trigger}", look.faint) {
            trigger.setTextAndPlaceCursorAtEnd(s.trigger)
            body.setTextAndPlaceCursorAtEnd(s.text)
            editing = s.id
        }
        IconBtn(Glyphs.TRASH, "Delete ${s.trigger}", look.faint) { app.background.execute { app.store.deleteSnippet(s.id) } }
    }
}

// --- settings ----------------------------------------------------------------------------------------------------------

@Composable
fun SettingsPage(activity: MainActivity, onOpen: (Sub) -> Unit) = Page("Settings") {
    val app = activity.app
    val prefs = app.prefs
    val name = activity.appName
    var sure by remember { mutableStateOf(false) }

    Heading("Keyboard")
    SettingRow("The $name keyboard", if (!activity.ready.enabled) "It is off." else if (activity.ready.chosen) "On, and in use now." else "On. Switch to it with the keyboard button at the bottom of the screen.") {
        if (!activity.ready.enabled) Btn("Turn on", primary = true) { activity.enableKeyboard() } else Btn("Switch") { activity.chooseKeyboard() }
    }
    if (!activity.ready.microphone) SettingRow("Microphone", "$name may not use it yet.") { Btn("Allow", primary = true) { activity.allowMicrophone() } }
    ToggleRow("Go back afterwards", "Return to your other keyboard once the text is in.", prefs.goBack) { prefs.goBack = it }
    ToggleRow("Stop after a pause", "When another keyboard's microphone key opens $name. Off: it listens until you tap.", prefs.stopAtPause) { prefs.stopAtPause = it }
    ToggleRow("Vibrate", "A light tap when you press a key.", prefs.vibrate, last = true) { prefs.vibrate = it }

    Heading("Text")
    ToggleRow("Clean-up", "Drops \"um\" and repeated words, and writes numbers the way you'd type them, in English. Other languages stay as they are.", prefs.tidy) { prefs.tidy = it }
    if (prefs.tidy && activity.app.canWrite) ToggleRow("Take in corrections", "\"Friday, no wait, Thursday\" becomes \"Thursday\". Uses the clean-up model from the Models page, and takes a moment longer.", prefs.writer) { prefs.writer = it }
    ToggleRow("Learn from what I say", "Unusual words you use three times go into your dictionary.", prefs.learn) { prefs.learn = it }

    SettingRow("Style", "How your words are written in each kind of app.", last = true) { Btn("Choose") { onOpen(Sub.STYLE) } }

    Heading("Devices")
    val devices = app.devices.state
    SettingRow(
        "Your other devices", when {
            !devices.on -> "Use the same words, snippets and styles on all of them, and your history if you like."
            devices.error.isNotEmpty() -> devices.error
            else -> "Synced with ${devices.devices.filterNot { it.here }.joinToString { it.name }.ifEmpty { "nobody yet" }}."
        }, last = true,
    ) { Btn(if (devices.on) "Open" else "Connect") { onOpen(Sub.DEVICES) } }

    Heading("History")
    ToggleRow("Keep a history", (if (devices.history) "On this phone and your other devices." else "On this phone only.") + " If a dictation fails, its sound is kept too, so you can try again.", prefs.history) { prefs.history = it }
    SettingRow("Delete after", below = true) {
        Segments(listOf(0 to "Never", 30 to "30 days", 7 to "7 days"), prefs.keepDays) {
            prefs.keepDays = it
            app.background.execute { app.store.prune(it) }
        }
    }
    SettingRow("Delete all history", "Your dictionary stays.", last = true) { Btn("Delete", danger = true) { sure = true } }

    Heading("Appearance")
    Segments(listOf("system" to "Like the phone", "light" to "Light", "dark" to "Dark"), prefs.theme) { prefs.theme = it }

    Heading("Privacy")
    Note(
        "Your voice becomes text on this phone. There is no account, and nothing is measured or reported. $name uses the internet only to download a model when you ask for one, to look for a new version if you turn that on, " +
            "and to sync with your other devices if you connect them: through a server that you choose, and locked so that the server can't read it. Without that, nothing you say or write ever leaves this phone. " +
            "The microphone is on only while you dictate, and never in password fields. Your history is left out of Android's backups.",
        size = 15,
    )

    Heading("About")
    if (prefs.updates && prefs.newer.isNotEmpty() && prefs.newer != BuildConfig.VERSION_NAME) SettingRow("$name ${prefs.newer} is out", "You have ${BuildConfig.VERSION_NAME}.") {
        Btn("Get it", primary = true) { activity.startActivity(Intent(Intent.ACTION_VIEW, prefs.newerPage.toUri())) }
    }
    SettingRow("$name ${BuildConfig.VERSION_NAME}", "Free software, under the GNU General Public License, version 3 or later.") { Btn("Licences") { onOpen(Sub.LICENCES) } }
    ToggleRow("Tell me about new versions", "Asks GitHub once a day, when you open this app. Off, $name never looks.", prefs.updates) {
        prefs.updates = it
        app.updates.look()
    }
    SettingRow("Set-up", "Go through the first steps again.", last = true) { Btn("Start") { prefs.setUp = false } }

    if (sure) Sheet({ sure = false }) {
        Title("Delete all history?", size = 26)
        Note("Everything you've dictated is deleted from this phone, with the sound of failed dictations. This can't be undone.")
        Row(Modifier.align(Alignment.End), Arrangement.spacedBy(8.dp)) {
            Btn("Cancel") { sure = false }
            Btn("Delete", danger = true) {
                app.background.execute { app.store.forget() }
                sure = false
            }
        }
    }
}

@Composable
private fun Heading(text: String) = Title(text, Modifier.padding(top = 26.dp, bottom = 6.dp), 25)

@Composable
fun LicencesPage(onBack: () -> Unit) = Page("Licences", "What this app is made of, with thanks.") {
    val assets = androidx.compose.ui.platform.LocalContext.current.assets
    var open by rememberSaveable { mutableStateOf("") }
    for ((what, who, file) in LICENCES) {
        SettingRow(what, who) { if (file.isNotEmpty()) Btn(if (open == file) "Close" else "Read") { open = if (open == file) "" else file } }
        if (file.isNotEmpty() && open == file) {
            val text = remember(file) { assets.open(file).bufferedReader().readText() }
            Note(text, Modifier.padding(vertical = 12.dp), 12)
        }
    }
    Btn("Back", Modifier.padding(top = 20.dp), onClick = onBack)
}

private val LICENCES = listOf(
    Triple("This app", "GPL-3.0-or-later. Source: github.com/${BuildConfig.REPOSITORY}", "licences/GPL-3.0.txt"),
    Triple("sherpa-onnx", "The k2-fsa project. Apache-2.0. Runs the speech models.", "licences/Apache-2.0.txt"),
    Triple("libsodium", "Frank Denis and contributors. ISC. Locks what syncs.", "licences/ISC-libsodium.txt"),
    Triple("ZXing", "The ZXing authors. Apache-2.0, as above. Reads QR codes.", ""),
    Triple("llama.cpp", "Georgi Gerganov and contributors. MIT. Runs the clean-up model.", "licences/MIT-llama.cpp.txt"),
    Triple("ONNX Runtime", "Microsoft. MIT. Part of sherpa-onnx.", "licences/MIT-onnxruntime.txt"),
    Triple("Kotlin and Jetpack Compose", "JetBrains and Google. Apache-2.0, as above.", ""),
    Triple("Parakeet", "NVIDIA. CC BY 4.0 and NVIDIA Open Model License. Downloaded separately, converted for sherpa-onnx.", ""),
    Triple("Ribbon 1", "OpenWhispr. Downloaded separately.", ""),
    Triple("Text Edit", "OpenWhispr. AGPL-3.0. Downloaded separately.", ""),
    Triple("Word list", "wordfreq by Robyn Speer. CC BY-SA 4.0.", ""),
    Triple("EB Garamond", "SIL Open Font License 1.1.", "OFL-EBGaramond.txt"),
    Triple("Figtree", "SIL Open Font License 1.1.", "OFL-Figtree.txt"),
    Triple("Icons", "After Lucide. ISC.", ""),
)
