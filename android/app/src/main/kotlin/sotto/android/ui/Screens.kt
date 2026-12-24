package sotto.android.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.produceState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import sotto.android.Glyphs
import sotto.android.MainActivity
import sotto.android.app
import sotto.android.appName
import sotto.core.Model
import sotto.core.Models

enum class Tab(val label: String, val glyph: String) {
    HOME("Home", Glyphs.HOME), WORDS("Dictionary", Glyphs.BOOK), SNIPPETS("Snippets", Glyphs.ZAP), MODELS("Models", Glyphs.CPU), SETTINGS("Settings", Glyphs.SLIDERS)
}

@Composable
fun Screens(activity: MainActivity) {
    val prefs = activity.app.prefs
    // The keyboard is chosen in a system window that doesn't tell anyone when it is done.
    LaunchedEffect(Unit) {
        while (true) {
            activity.look()
            delay(500)
        }
    }
    Box(Modifier.fillMaxSize().background(look.paper).windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))) {
        if (prefs.setUp) Main(activity) else Setup(activity) { prefs.setUp = true }
        // Pages scroll under the clock without running into it.
        Spacer(Modifier.fillMaxWidth().background(look.paper).statusBarsPadding())
        if (!prefs.setUp) Spacer(Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(look.paper).navigationBarsPadding())
    }
}

/** Pages behind a button in Settings. */
enum class Sub { DEVICES, STYLE, LICENCES }

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Main(activity: MainActivity) {
    var tab by rememberSaveable { mutableStateOf(Tab.HOME) }
    var sub by rememberSaveable { mutableStateOf<Sub?>(null) }
    val kept = rememberSaveableStateHolder()
    LaunchedEffect(activity.app.shared) { if (activity.app.shared.isNotEmpty()) tab = Tab.WORDS }
    BackHandler(tab != Tab.HOME || sub != null) { if (sub != null) sub = null else tab = Tab.HOME }
    Column(Modifier.fillMaxSize()) {
        Box(Modifier.weight(1f).fillMaxWidth(), Alignment.TopCenter) {
            kept.SaveableStateProvider(sub?.name ?: tab.name) {
                when {
                    sub == Sub.LICENCES -> LicencesPage { sub = null }
                    sub == Sub.DEVICES -> DevicesPage(activity) { sub = null }
                    sub == Sub.STYLE -> StylePage(activity) { sub = null }
                    tab == Tab.HOME -> HomePage(activity) { tab = Tab.MODELS }
                    tab == Tab.WORDS -> WordsPage(activity)
                    tab == Tab.SNIPPETS -> SnippetsPage(activity)
                    tab == Tab.MODELS -> ModelsPage(activity)
                    else -> SettingsPage(activity) { sub = it }
                }
            }
        }
        if (!WindowInsets.isImeVisible) Tabs(tab) { sub = null; tab = it }
    }
}

@Composable
private fun Tabs(now: Tab, onPick: (Tab) -> Unit) = Column(Modifier.background(look.base)) {
    Box(Modifier.fillMaxWidth().height(1.dp).background(look.line))
    Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(8.dp, 6.dp)) {
        for (t in Tab.entries) {
            val on = t == now
            Column(
                Modifier.weight(1f).selectable(on, role = Role.Tab) { onPick(t) }.padding(vertical = 6.dp),
                Arrangement.spacedBy(3.dp), Alignment.CenterHorizontally,
            ) {
                Box(Modifier.clip(CircleShape).background(if (on) look.lavender else look.base).padding(horizontal = 18.dp, vertical = 5.dp)) {
                    Glyph(t.glyph, if (on) look.lavenderInk else look.soft, 21.dp)
                }
                Text(t.label, size = 12, weight = if (on) FontWeight.SemiBold else FontWeight.Medium, color = if (on) look.ink else look.soft, maxLines = 1)
            }
        }
    }
}

/** A scrolling page with a serif title. */
@Composable
fun Page(title: String, subtitle: String = "", scroll: ScrollState = rememberScrollState(), content: @Composable ColumnScope.() -> Unit) = Column(
    Modifier.fillMaxSize().verticalScroll(scroll).imePadding().statusBarsPadding().padding(22.dp, 26.dp, 22.dp, 32.dp),
    horizontalAlignment = Alignment.CenterHorizontally,
) {
    Column(Modifier.widthIn(max = 640.dp).fillMaxWidth()) {
        Title(title)
        if (subtitle.isNotEmpty()) Note(subtitle, Modifier.padding(top = 6.dp), 15)
        Spacer(Modifier.height(24.dp))
        content()
    }
}

/** Something from the database, looked up again whenever it changes. */
@Composable
fun <T> stored(activity: MainActivity, start: T, vararg keys: Any?, read: () -> T): T {
    val version = activity.app.store.version
    return produceState(start, version, *keys) {
        value = withContext(activity.app.background.asCoroutineDispatcher()) { read() }
    }.value
}

// --- models ------------------------------------------------------------------------------------------------------------

@Composable
fun ModelsPage(activity: MainActivity) = Page("Models", "They run on this phone, so what you say never leaves it.") {
    val name = activity.appName
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Title("Listening", size = 25)
        for (m in Models.all) ModelCard(activity, m, best = m == activity.app.recommended)
        Title("Finishing the text", Modifier.padding(top = 18.dp), 25)
        if (activity.app.canWrite) {
            Note("\"Friday, no wait, Thursday\" becomes \"Thursday\". Without this model, $name drops ums and writes numbers by rule, but it can't take your corrections in.")
            ModelCard(activity, Models.writer, best = true)
            if (activity.app.writer.struggling) Note("This phone was too slow for it the last few times, so the rules finished your text instead.", color = look.bad)
        } else {
            Note("Taking in spoken corrections needs a phone with 6 GB of memory or more. On this one, $name drops ums and writes numbers by rule.")
        }
    }
    Note("They come from Hugging Face and GitHub, only when you tap Download. Use Wi-Fi if you pay for mobile data.", Modifier.padding(4.dp, 18.dp), 13, look.faint)
}

@Composable
fun ModelCard(activity: MainActivity, m: Model, best: Boolean) {
    val app = activity.app
    val job = app.downloads.jobs[m.id]
    val busy = job != null && job.error.isEmpty()
    var changes by rememberSaveable { mutableStateOf(0) }
    // Looks at the disk, so again whenever a download starts, fails or ends.
    val writes = m == Models.writer
    val state by produceState(Triple(false, false, false), busy, job?.error, changes, app.prefs.model, app.prefs.writer) {
        value = withContext(Dispatchers.IO) { Triple(app.models.installed(m), app.models.hasPartial(m), if (writes) app.prefs.writer && app.models.installed(m) else app.model() == m) }
    }
    val (installed, partial, chosen) = state
    Card(chosen = chosen) {
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                Text(m.label, size = 17, weight = FontWeight.SemiBold)
                if (chosen) Text("In use", size = 14, weight = FontWeight.SemiBold, color = look.good)
                else if (best && !installed) Text("Best for this phone", size = 13, weight = FontWeight.SemiBold, color = look.good)
            }
            Note("${m.detail} ${m.mb}\u00a0MB.")
        }
        if (job != null && busy) {
            Progress(job.progress)
            Note(if (job.stage == "Starting") job.stage else "${job.stage} ${(job.progress * 100).toInt()}%", size = 13)
        }
        if (job != null && !busy) Note(job.error, size = 13, color = look.bad)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            when {
                busy -> Btn("Pause") { app.downloads.pause(m) }
                !installed -> Btn(if (partial) "Carry on" else "Download", primary = best) { activity.download(m) }
                !chosen -> Btn("Use") { if (writes) app.prefs.writer = true else app.prefs.model = m.id }
            }
            if (!busy && (installed || partial)) {
                Btn("Delete", danger = true) {
                    app.background.execute {
                        (if (writes) app.writer else app.recognizer).stop()
                        app.models.remove(m)
                        app.models.removePartial(m)
                        app.downloads.jobs -= m.id
                        activity.runOnUiThread { changes++ }
                    }
                }
            }
        }
    }
}

// --- set-up ------------------------------------------------------------------------------------------------------------

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Setup(activity: MainActivity, onDone: () -> Unit) {
    val app = activity.app
    val name = activity.appName
    val ready = activity.ready
    val job = app.downloads.jobs.values.firstOrNull { it.error.isEmpty() }
    val hasModel by produceState(false, app.downloads.jobs.size, app.prefs.model) { value = withContext(Dispatchers.IO) { app.model() != null } }
    val hasWriter by produceState(false, app.downloads.jobs.size) { value = withContext(Dispatchers.IO) { app.writer.installed } }
    var later by rememberSaveable { mutableStateOf(false) }
    val last = if (app.canWrite) 5 else 4
    var others by rememberSaveable { mutableStateOf(false) }
    val tried = rememberTextFieldState()
    val next = when {
        !ready.microphone -> 1
        !ready.enabled -> 2
        !hasModel -> 3
        app.canWrite && !hasWriter && !later -> 4
        else -> last
    }
    val scroll = rememberScrollState()
    if (next == last && WindowInsets.isImeVisible) LaunchedEffect(Unit) {
        snapshotFlow { scroll.maxValue }.collect { scroll.animateScrollTo(it) } // the whole box above the keyboard
    }
    Column(
        Modifier.fillMaxSize().verticalScroll(scroll).imePadding().statusBarsPadding().navigationBarsPadding().padding(22.dp, 32.dp, 22.dp, 28.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(Modifier.widthIn(max = 640.dp).fillMaxWidth(), Arrangement.spacedBy(12.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                Bars(look.ink, levels = listOf(0.2f, 0.62f, 1f, 0.5f, 0.12f), wide = 3.dp, tall = 26.dp)
                Title(name, size = 28)
            }
            Title("Talk, and it types", Modifier.padding(top = 10.dp), 38)
            Note("$name is a keyboard you talk to. It works in every app, and nothing you say leaves this phone.", Modifier.padding(bottom = 10.dp), 16)

            Step(1, next, "Allow the microphone", "It is on only while you dictate.") {
                Btn("Allow", primary = true) { activity.allowMicrophone() }
            }
            Step(2, next, "Turn on the keyboard", "Android warns that a keyboard could collect what you type. It says that about every keyboard. $name keeps your words on this phone.") {
                Btn("Open keyboard settings", primary = true) { activity.enableKeyboard() }
            }
            Step(3, next, "Get a speech model", "It does the listening, on the phone itself. Afterwards $name works without a connection.") {
                if (!others) {
                    ModelCard(activity, app.recommended, best = true)
                    if (job == null) Btn("Show the others") { others = true }
                } else {
                    for (m in Models.all) ModelCard(activity, m, best = m == app.recommended)
                }
            }
            if (app.canWrite) Step(4, next, "Get finished text", "\"Friday, no wait, Thursday\" becomes \"Thursday\". This second model takes in your corrections. You can also do this later, on the Models page.") {
                ModelCard(activity, Models.writer, best = true)
                Btn(if (job != null) "Go on while it downloads" else "Skip this") { later = true }
            }
            Step(if (app.canWrite) 5 else 4, next, "Try it", if (ready.chosen) "Tap the box, hold the button on the keyboard, and say something." else "Choose $name as your keyboard, then tap the box and talk.") {
                if (!ready.chosen) Btn("Choose $name", primary = true) { activity.chooseKeyboard() }
                Field(tried, "Your words will appear here", minLines = 3, maxLines = 8)
                if (tried.text.isNotBlank()) Text("That's all there is to it.", size = 15, weight = FontWeight.SemiBold, color = look.good)
                Btn("Done", primary = ready.chosen, onClick = onDone)
            }
            if (next < last) Row(Modifier.fillMaxWidth(), Arrangement.Center) { Btn("Do this later", onClick = onDone) }
        }
    }
}

@Composable
private fun Step(n: Int, next: Int, title: String, detail: String, content: @Composable ColumnScope.() -> Unit) {
    val here = remember { BringIntoViewRequester() }
    if (n == next && n > 1) LaunchedEffect(Unit) { // on a small phone, its button would be out of sight
        delay(100)
        here.bringIntoView()
    }
    Card(Modifier.bringIntoViewRequester(here), chosen = n == next) { StepIn(n, next, title, detail, content) }
}

@Composable
private fun ColumnScope.StepIn(n: Int, next: Int, title: String, detail: String, content: @Composable ColumnScope.() -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(30.dp).clip(CircleShape).background(if (n < next) look.accent else if (n == next) look.lavender else look.hover), Alignment.Center) {
            if (n < next) Glyph(Glyphs.CHECK, if (look.colours.dark) look.lavenderInk else look.raised, 16.dp, 2.6f)
            else Text("$n", size = 14, weight = FontWeight.SemiBold, color = if (n == next) look.lavenderInk else look.soft)
        }
        Text(title, Modifier.weight(1f), 17, FontWeight.SemiBold, if (n > next) look.soft else look.ink)
    }
    if (n == next) {
        Note(detail)
        content()
    }
}
