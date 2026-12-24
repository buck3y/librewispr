package sotto.android.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.text.format.DateFormat
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import sotto.android.Glyphs
import sotto.android.MainActivity
import sotto.android.app
import sotto.android.appName
import sotto.core.Recording
import sotto.core.Said
import java.time.Instant
import java.time.ZoneId
import java.util.Date

// Recordings that were made on a computer, to read here. Nothing in them is loaded from the internet, whatever the notes contain.

private fun clock(seconds: Double): String {
    val s = seconds.toInt()
    return if (s >= 3600) "%d:%02d:%02d".format(s / 3600, s / 60 % 60, s % 60) else "%d:%02d".format(s / 60, s % 60)
}

private fun whenAndWhere(activity: MainActivity, r: Recording) = listOf(
    "${dayName(Instant.ofEpochMilli(r.at).atZone(ZoneId.systemDefault()).toLocalDate())}, ${DateFormat.getTimeFormat(activity).format(Date(r.at))}", clock(r.length), r.from,
).filter(String::isNotEmpty).joinToString(", ")

@Composable
private fun Private() = Row(Modifier.clip(RoundedCornerShape(9.dp)).background(look.hover).padding(9.dp, 4.dp), Arrangement.spacedBy(5.dp), Alignment.CenterVertically) {
    Glyph(Glyphs.LOCK, look.soft, 13.dp, 2f)
    Text("Private", size = 12, weight = FontWeight.SemiBold, color = look.soft)
}

@Composable
fun RecordingRow(activity: MainActivity, r: Recording, onOpen: () -> Unit) = Column(
    Modifier.widthIn(max = 640.dp).fillMaxWidth().padding(top = 10.dp).clip(RoundedCornerShape(14.dp)).clickable(onClickLabel = "Read", onClick = onOpen).padding(12.dp, 10.dp), Arrangement.spacedBy(3.dp),
) {
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(r.name, Modifier.weight(1f, fill = false), 17, FontWeight.SemiBold, maxLines = 2)
        if (r.private) Private()
    }
    Text(whenAndWhere(activity, r), size = 13, color = look.faint)
    if (r.preview.isNotEmpty()) Text(r.preview, size = 14, color = look.soft, maxLines = 2)
}

@Composable
fun RecordingPage(activity: MainActivity, id: Long, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    val app = activity.app
    val all = stored(activity, null as List<Recording>?) { app.store.recordings() } ?: return
    val r = all.firstOrNull { it.id == id }
    if (r == null) return Page("Recording") { // it was deleted on the other device just now
        Note("This recording isn't here any more.")
        Btn("Back", Modifier.padding(top = 20.dp), onClick = onBack)
    }
    val said = stored(activity, null as List<Said>?, id) { app.store.transcript(id) }
    var notes by rememberSaveable(id) { mutableStateOf(true) }
    val reading = notes && r.written.isNotEmpty()
    val blocks = remember(r.written) { blocks(r.written) }
    SelectionContainer {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(22.dp, 0.dp, 22.dp, 32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            item {
                Column(Modifier.widthIn(max = 640.dp).fillMaxWidth().statusBarsPadding().padding(top = 26.dp, bottom = 14.dp), Arrangement.spacedBy(12.dp)) {
                    Btn("All recordings", onClick = onBack)
                    Title(r.name, Modifier.padding(top = 4.dp))
                    Note(whenAndWhere(activity, r), size = 14)
                    if (r.private) Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Private()
                        Note("${activity.appName} gives this to no agent, on any device.", size = 13)
                    }
                    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
                        if (r.written.isNotEmpty()) Segments(listOf(true to "Notes", false to "Transcript"), notes) { notes = it }
                        Btn("Copy") {
                            val text = if (reading) r.written else said.orEmpty().filterNot { it.slide }.joinToString("\n\n") { if (it.who.isEmpty()) it.text else "${it.who}: ${it.text}" }
                            activity.getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText(r.name, text))
                        }
                    }
                }
            }
            if (reading) items(blocks) { Written(it) }
            else items(said.orEmpty()) { Spoken(it) }
        }
    }
}

@Composable
private fun Spoken(s: Said) = Row(Modifier.widthIn(max = 640.dp).fillMaxWidth().padding(vertical = 8.dp), Arrangement.spacedBy(14.dp)) {
    Text(clock(s.at), Modifier.width(52.dp).padding(top = 3.dp), 12, color = look.faint)
    if (s.slide) Column(Modifier.weight(1f).clip(RoundedCornerShape(12.dp)).background(look.hover).padding(12.dp), Arrangement.spacedBy(3.dp)) {
        Text("On the slide", size = 12, weight = FontWeight.SemiBold, color = look.faint)
        Text(s.text, size = 14, color = look.soft)
    } else Column(Modifier.weight(1f)) {
        if (s.who.isNotEmpty()) Text(s.who, size = 14, weight = FontWeight.SemiBold)
        Text(s.text, size = 16)
    }
}

// --- the notes, which are Markdown as far as sotto/writer.py writes it ----------------------------------------------------------

/** [Kind.TABLE] and [Kind.CODE] keep their lines as they are. */
internal class Block(val kind: Kind, val text: String) {
    enum class Kind { HEADING, LABEL, ITEM, TODO, DONE, TABLE, CODE, TEXT }
}

internal fun blocks(written: String): List<Block> {
    val out = ArrayList<Block>()
    val same = ArrayList<String>() // lines of a table or of code
    var code = false
    fun end(kind: Block.Kind) {
        if (same.isNotEmpty()) out += Block(kind, same.joinToString("\n"))
        same.clear()
    }
    for (line in written.replace(Regex("<br */?>", RegexOption.IGNORE_CASE), " ").lines()) { // models put these into tables
        val t = line.trim()
        if (t.startsWith("```")) {
            end(if (code) Block.Kind.CODE else Block.Kind.TABLE)
            code = !code
            continue
        }
        if (code) {
            same += line
            continue
        }
        if (t.startsWith("|")) {
            if (!t.all { it in "|-: " }) same += t.trim('|').split("|").joinToString("   ") { it.trim() }
            continue
        }
        end(Block.Kind.TABLE)
        val item = Regex("(?:[-*+]|\\d+[.)])\\s+(.*)").matchEntire(t)?.groupValues?.get(1)
        out += when {
            t.isEmpty() -> continue
            t.startsWith("#") -> Block(Block.Kind.HEADING, t.trimStart('#').trim())
            t.length > 4 && t.startsWith("**") && t.endsWith("**") && "**" !in t.substring(2, t.length - 2) -> Block(Block.Kind.LABEL, t.trim('*').trimEnd(':'))
            item != null && item.startsWith("[ ]") -> Block(Block.Kind.TODO, item.drop(3).trim())
            item != null && item.lowercase().startsWith("[x]") -> Block(Block.Kind.DONE, item.drop(3).trim())
            item != null -> Block(Block.Kind.ITEM, item)
            else -> Block(Block.Kind.TEXT, t)
        }
    }
    end(if (code) Block.Kind.CODE else Block.Kind.TABLE)
    return out
}

/** Bold and code. Of a link or a picture, only the words. */
internal fun styled(text: String): AnnotatedString = buildAnnotatedString {
    val plain = Regex("!?\\[([^\\]]*)]\\([^)]*\\)").replace(text, "$1")
    var at = 0
    for (m in Regex("\\*\\*(.+?)\\*\\*|`([^`]+)`").findAll(plain)) {
        append(plain.substring(at, m.range.first))
        if (m.groupValues[1].isNotEmpty()) withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(m.groupValues[1]) }
        else withStyle(SpanStyle(fontFamily = FontFamily.Monospace)) { append(m.groupValues[2]) }
        at = m.range.last + 1
    }
    append(plain.substring(at))
}

@Composable
private fun Written(b: Block) = Box(Modifier.widthIn(max = 640.dp).fillMaxWidth()) {
    val style = TextStyle(look.ink, 16.sp, fontFamily = look.sans, lineHeight = 23.sp)
    when (b.kind) {
        Block.Kind.HEADING -> Title(styled(b.text).text, Modifier.padding(top = 20.dp, bottom = 6.dp), 24)
        Block.Kind.LABEL -> Caption(b.text, Modifier.padding(top = 18.dp, bottom = 4.dp))
        Block.Kind.TEXT -> BasicText(styled(b.text), Modifier.padding(vertical = 5.dp), style)
        Block.Kind.TABLE, Block.Kind.CODE -> Box(Modifier.padding(vertical = 8.dp).fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(look.hover).horizontalScroll(rememberScrollState()).padding(14.dp)) {
            BasicText(if (b.kind == Block.Kind.CODE) AnnotatedString(b.text) else styled(b.text), style = style.copy(fontSize = 14.sp, fontFamily = if (b.kind == Block.Kind.CODE) FontFamily.Monospace else look.sans))
        }
        else -> Row(Modifier.padding(vertical = 4.dp), Arrangement.spacedBy(10.dp)) {
            BasicText(when (b.kind) { Block.Kind.TODO -> "\u2610"; Block.Kind.DONE -> "\u2611"; else -> "\u2022" }, style = style.copy(color = look.faint))
            BasicText(styled(b.text), style = style)
        }
    }
    Spacer(Modifier.height(1.dp))
}
