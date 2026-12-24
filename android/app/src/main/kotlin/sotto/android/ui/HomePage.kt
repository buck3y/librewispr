package sotto.android.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.text.format.DateFormat
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.input.rememberTextFieldState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import sotto.android.Glyphs
import sotto.android.MainActivity
import sotto.android.Typist
import sotto.android.app
import sotto.android.appName
import sotto.core.Entry
import sotto.core.Recording
import sotto.core.Totals
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Date
import java.util.Locale
import kotlin.math.max
import kotlin.math.roundToInt

internal fun dayName(day: LocalDate): String {
    val today = LocalDate.now()
    return when (day) {
        today -> "Today"
        today.minusDays(1) -> "Yesterday"
        else -> day.format(DateTimeFormatter.ofPattern(if (day.year == today.year) "MMMM d" else "MMMM d, yyyy", Locale.ENGLISH))
    }
}

/** What was said here, and what came from other devices: dictations, and recordings to read. */
@Composable
fun HomePage(activity: MainActivity, onModels: () -> Unit) {
    var recording by rememberSaveable { mutableStateOf(0L) }
    var recordings by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(recordings) { activity.app.devices.open(10_000) } // whoever comes here wants to see what's new
    if (recording != 0L) RecordingPage(activity, recording) { recording = 0 } else Dictations(activity, recordings, { recordings = it }, { recording = it }, onModels)
}

@Composable
private fun Dictations(activity: MainActivity, recordings: Boolean, onRecordings: (Boolean) -> Unit, onRecording: (Long) -> Unit, onModels: () -> Unit) {
    val app = activity.app
    val ready = activity.ready
    val name = activity.appName
    val search = rememberTextFieldState()
    val query = search.text.toString()
    val entries = stored(activity, null as List<Entry>?, query) { app.store.history(query) }
    val recorded = stored(activity, null as List<Recording>?, query) { app.store.recordings(query) }
    val both = app.devices.state.recordings || query.isNotEmpty() && recordings || !recorded.isNullOrEmpty()
    val reading = both && recordings
    val totals = stored(activity, null as Totals?) { app.store.totals() }
    val hasModel = stored(activity, true, app.prefs.model, app.downloads.jobs.size) { app.model() != null }
    var open by rememberSaveable { mutableStateOf(0L) }
    var fixing by remember { mutableStateOf<Entry?>(null) }

    LazyColumn(
        Modifier.fillMaxSize().imePadding(), horizontalAlignment = Alignment.CenterHorizontally,
        contentPadding = PaddingValues(start = 22.dp, end = 22.dp, bottom = 32.dp),
    ) {
        item {
            Column(Modifier.widthIn(max = 640.dp).fillMaxWidth().statusBarsPadding().padding(top = 26.dp), Arrangement.spacedBy(16.dp)) {
                Title(when (LocalTime.now().hour) { in 5..11 -> "Good morning"; in 12..17 -> "Good afternoon"; else -> "Good evening" })
                Notices(activity)
                when {
                    !ready.microphone -> Banner("$name may not use the microphone yet.", "Allow") { activity.allowMicrophone() }
                    !ready.enabled -> Banner("The $name keyboard is off.", "Turn on") { activity.enableKeyboard() }
                    !hasModel -> Banner("$name needs a speech model to listen with.", "Get one", onModels)
                }
                Hero(name)
                if (totals != null && totals.words > 0) Note("${"%,d".format(totals.words)} words so far" + if (totals.perMinute > 0) ", at ${totals.perMinute} a minute" else "", size = 14)
                if (both) Segments(listOf(false to "Dictations", true to "Recordings"), recordings, onRecordings)
                if (query.isNotEmpty() || !(if (reading) recorded else entries).isNullOrEmpty()) Field(search, if (reading) "Search your recordings" else "Search what you've said", icon = Glyphs.SEARCH)
            }
        }
        if (reading) {
            if (recorded != null && recorded.isEmpty()) item {
                Column(Modifier.padding(top = 44.dp), Arrangement.spacedBy(6.dp), Alignment.CenterHorizontally) {
                    Title(if (query.isEmpty()) "Nothing here yet" else "Not found", size = 25)
                    if (query.isEmpty()) Note("What you record on a computer that has recordings switched on, under Devices, will show up here to read.")
                }
            }
            items(recorded.orEmpty(), key = { "r${it.id}" }) { RecordingRow(activity, it) { onRecording(it.id) } }
            return@LazyColumn
        }
        if (entries != null && entries.isEmpty()) item {
            Column(Modifier.padding(top = 44.dp), Arrangement.spacedBy(6.dp), Alignment.CenterHorizontally) {
                Title(if (query.isEmpty()) "Nothing here yet" else "Not found", size = 25)
                if (query.isEmpty()) Note(if (app.devices.state.history) "What you dictate will show up here and on your other devices." else if (app.prefs.history) "What you dictate will show up here, on this phone only." else "History is off. You can turn it on in Settings.")
            }
        }
        val zone = ZoneId.systemDefault()
        for ((day, some) in entries.orEmpty().groupBy { Instant.ofEpochMilli(it.at).atZone(zone).toLocalDate() }) {
            item(key = day.toString()) { Caption(dayName(day), Modifier.widthIn(max = 640.dp).fillMaxWidth().padding(top = 26.dp, bottom = 6.dp)) }
            items(some, key = { it.id }) { e ->
                Said(activity, e, open == e.id, onOpen = { open = if (open == e.id) 0 else e.id }, onFix = { fixing = e })
            }
        }
    }
    fixing?.let { e -> FixDialog(activity, e) { fixing = null } }
}

@Composable
private fun Hero(name: String) = Row(
    Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(look.green).padding(22.dp),
    Arrangement.spacedBy(12.dp), Alignment.CenterVertically,
) {
    Column(Modifier.weight(1f), Arrangement.spacedBy(8.dp)) {
        BasicText(
            buildAnnotatedString {
                append("Hold ")
                withStyle(SpanStyle(fontStyle = FontStyle.Italic)) { append("Talk") }
                append(" and say it")
            },
            Modifier.semantics { heading() },
            style = TextStyle(Color(look.colours.onGreen), 30.sp, fontFamily = look.serif, lineHeight = 33.sp),
        )
        Note("In any app, switch to the $name keyboard. Let go and clean text lands at your cursor. Tap instead for hands-free.", color = Color(look.colours.onGreenSoft))
    }
    Bars(look.lavender, levels = listOf(0.3f, 0.7f, 0.95f, 0.5f, 0.2f), wide = 6.dp, tall = 64.dp)
}

@Composable
private fun Said(activity: MainActivity, e: Entry, open: Boolean, onOpen: () -> Unit, onFix: () -> Unit) {
    val app = activity.app
    var heard by remember(e.id) { mutableStateOf(false) }
    var trying by remember(e.id, e.failed) { mutableStateOf(false) }
    val time = DateFormat.getTimeFormat(activity).format(Date(e.at))
    Column(
        Modifier.widthIn(max = 640.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(if (open) look.hover else Color.Transparent)
            .then(if (e.failed.isEmpty()) Modifier.clickable(onClickLabel = if (open) "Close" else "More", onClick = onOpen) else Modifier),
    ) {
        Row(Modifier.padding(start = 12.dp, top = 10.dp, bottom = if (open) 0.dp else 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
                Text(if (e.from.isEmpty()) time else "$time, ${e.from}", size = 12, color = look.faint)
                if (e.failed.isNotEmpty()) Text("${e.failed}. Your ${max(1, e.seconds.roundToInt())} seconds are saved.", size = 16, color = look.bad)
                else Text(if (heard) e.raw else e.text, size = 16, color = if (heard) look.soft else look.ink, italic = heard)
            }
            if (e.failed.isEmpty()) IconBtn(Glyphs.COPY, "Copy", look.faint) {
                activity.getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText(activity.appName, if (heard) e.raw else e.text))
            }
        }
        val delete = { app.background.execute { app.store.forget(e.id) } }
        if (e.failed.isNotEmpty()) Row(Modifier.padding(start = 12.dp, bottom = 12.dp), Arrangement.spacedBy(8.dp)) {
            Btn(if (trying) "Trying" else "Try again", primary = true, enabled = !trying) {
                trying = true
                Thread({
                    Typist(app).retry(e.id)
                    activity.runOnUiThread { trying = false }
                }, "sotto-retry").start()
            }
            Btn("Delete", danger = true) { delete() }
        } else AnimatedVisibility(open) {
            FlowRow(Modifier.padding(12.dp, 10.dp, 12.dp, 14.dp), Arrangement.spacedBy(8.dp), Arrangement.spacedBy(8.dp)) {
                Btn("Fix a word", onClick = onFix)
                if (e.raw != e.text) Btn(if (heard) "Show clean text" else "Show what was heard") { heard = !heard }
                Btn("Delete", danger = true) { delete() }
            }
        }
    }
}

@Composable
private fun FixDialog(activity: MainActivity, e: Entry, onClose: () -> Unit) {
    val state = rememberTextFieldState(e.text)
    val text = state.text.trim().toString()
    val app = activity.app
    Sheet(onClose) {
        Title("Fix a word", size = 26)
        Note(if (app.prefs.learn) "Names and terms you put right here are remembered for next time." else "Learning is off, so this changes only this text.")
        Field(state, "", minLines = 3, maxLines = 10)
        Row(Modifier.align(Alignment.End), Arrangement.spacedBy(8.dp)) {
            Btn("Cancel", onClick = onClose)
            Btn("Save", primary = true, enabled = text.isNotBlank()) {
                app.background.execute { app.store.fix(e.id, text, app.prefs.learn) }
                onClose()
            }
        }
    }
}

/** A window over the page. */
@Composable
fun Sheet(onClose: () -> Unit, content: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit) =
    androidx.compose.ui.window.Dialog(onClose) {
        Box(Modifier.clip(RoundedCornerShape(22.dp)).background(look.paper).padding(22.dp)) {
            Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(14.dp), content = content)
        }
    }
