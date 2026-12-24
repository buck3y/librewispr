package sotto.android.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.clearText
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import sotto.android.BuildConfig
import sotto.android.Glyphs
import sotto.android.MainActivity
import sotto.android.Word
import sotto.android.app
import sotto.android.appName

// --- dictionary --------------------------------------------------------------------------------------------------------

@Composable
fun WordsPage(activity: MainActivity) = Page("Dictionary", "Your names and terms. ${activity.appName} fixes anything that sounds like one of them, and picks up new ones as you talk.") {
    val app = activity.app
    val words = stored(activity, null as List<Word>?) { app.store.words() }
    val word = rememberTextFieldState()
    val sounds = rememberTextFieldState()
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
    for ((source, title) in listOf("you" to "Added by you", "fixed" to "Learned from your corrections", "used" to "Learned from how you talk")) {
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
}

// --- settings ----------------------------------------------------------------------------------------------------------

@Composable
fun SettingsPage(activity: MainActivity, onLicences: () -> Unit) = Page("Settings") {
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
    ToggleRow("Vibrate", "A light tap when you press a key.", prefs.vibrate, last = true) { prefs.vibrate = it }

    Heading("Text")
    ToggleRow("Basic clean-up", "Drops \"um\" and repeated words in English. Other languages stay as they are.", prefs.tidy) { prefs.tidy = it }
    ToggleRow("Learn from what I say", "Unusual words you use three times go into your dictionary.", prefs.learn, last = true) { prefs.learn = it }

    Heading("History")
    ToggleRow("Keep a history", "On this phone only. If a dictation fails, its sound is kept too, so you can try again.", prefs.history) { prefs.history = it }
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
        "Your voice becomes text on this phone. There is no account, and nothing is measured or reported. $name uses the internet only to download a speech model when you ask for one. " +
            "The microphone is on only while you dictate, and never in password fields. Your history is left out of Android's backups.",
        size = 15,
    )

    Heading("About")
    SettingRow("$name ${BuildConfig.VERSION_NAME}", "Free software, under the GNU General Public License, version 3 or later.") { Btn("Licences", onClick = onLicences) }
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
    Triple("This app", "GPL-3.0-or-later. Source: github.com/buck3y/sotto", "licences/GPL-3.0.txt"),
    Triple("sherpa-onnx", "The k2-fsa project. Apache-2.0. Runs the speech models.", "licences/Apache-2.0.txt"),
    Triple("ONNX Runtime", "Microsoft. MIT. Part of sherpa-onnx.", "licences/MIT-onnxruntime.txt"),
    Triple("Kotlin and Jetpack Compose", "JetBrains and Google. Apache-2.0, as above.", ""),
    Triple("Parakeet", "NVIDIA. CC BY 4.0 and NVIDIA Open Model License. Downloaded separately, converted for sherpa-onnx.", ""),
    Triple("Ribbon 1", "OpenWhispr. Downloaded separately.", ""),
    Triple("Word list", "wordfreq by Robyn Speer. CC BY-SA 4.0.", ""),
    Triple("EB Garamond", "SIL Open Font License 1.1.", "OFL-EBGaramond.txt"),
    Triple("Figtree", "SIL Open Font License 1.1.", "OFL-Figtree.txt"),
    Triple("Icons", "After Lucide. ISC.", ""),
)
