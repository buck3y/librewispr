package sotto.android.ui

import android.content.res.AssetManager
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.KeyboardActionHandler
import androidx.compose.foundation.text.input.TextFieldDecorator
import androidx.compose.foundation.text.input.TextFieldLineLimits
import androidx.compose.foundation.text.input.TextFieldState
import androidx.compose.foundation.text.selection.LocalTextSelectionColors
import androidx.compose.foundation.text.selection.TextSelectionColors
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asComposePath
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import sotto.android.Glyphs
import sotto.android.Palette

/** The desktop app's look: its colours, its two typefaces, and its handful of controls from sotto/ui/Sotto. */
class Look(val colours: Palette, assets: AssetManager) {
    val sans = FontFamily(
        Font("Figtree-Regular.ttf", assets, FontWeight.Normal), Font("Figtree-Medium.ttf", assets, FontWeight.Medium),
        Font("Figtree-SemiBold.ttf", assets, FontWeight.SemiBold), Font("Figtree-Bold.ttf", assets, FontWeight.Bold),
    )
    val serif = FontFamily(Font("EBGaramond-Regular.ttf", assets, FontWeight.Normal), Font("EBGaramond-Italic.ttf", assets, FontWeight.Normal, FontStyle.Italic))
    val base = Color(colours.base)
    val paper = Color(colours.paper)
    val raised = Color(colours.raised)
    val control = Color(colours.control)
    val well = Color(colours.well)
    val hover = Color(colours.hover)
    val line = Color(colours.line)
    val ink = Color(colours.ink)
    val soft = Color(colours.soft)
    val faint = Color(colours.faint)
    val lavender = Color(colours.lavender)
    val lavenderInk = Color(colours.lavenderInk)
    val good = Color(colours.good)
    val bad = Color(colours.bad)
    val green = Color(colours.green)
    val accent = if (colours.dark) good else green
}

val LocalLook = staticCompositionLocalOf<Look> { error("no look") }
val look @Composable get() = LocalLook.current

@Composable
fun Text(
    text: String,
    modifier: Modifier = Modifier,
    size: Int = 15,
    weight: FontWeight = FontWeight.Normal,
    color: Color = look.ink,
    align: TextAlign = TextAlign.Unspecified,
    maxLines: Int = Int.MAX_VALUE,
    italic: Boolean = false,
) = BasicText(
    text, modifier, maxLines = maxLines, overflow = TextOverflow.Ellipsis,
    style = TextStyle(color, size.sp, weight, fontFamily = look.sans, lineHeight = (size * 1.4).sp, textAlign = align, fontStyle = if (italic) FontStyle.Italic else null),
)

/** Something to explain, in the softer colour. */
@Composable
fun Note(text: String, modifier: Modifier = Modifier, size: Int = 14, color: Color = look.soft, align: TextAlign = TextAlign.Unspecified) =
    Text(text, modifier, size, color = color, align = align)

@Composable
fun Title(text: String, modifier: Modifier = Modifier, size: Int = 34, color: Color = look.ink, align: TextAlign = TextAlign.Unspecified) =
    BasicText(text, modifier.semantics { heading() }, style = TextStyle(color, size.sp, fontFamily = look.serif, lineHeight = (size * 1.12).sp, textAlign = align))

@Composable
fun Caption(text: String, modifier: Modifier = Modifier) = Text(text, modifier.semantics { heading() }, 13, FontWeight.SemiBold, look.faint)

@Composable
fun Glyph(path: String, color: Color, size: Dp = 20.dp, stroke: Float = 1.8f) {
    val shape = remember(path) { Glyphs.path(path).asComposePath() }
    Canvas(Modifier.size(size)) {
        scale(this.size.width / 24f, Offset.Zero) { drawPath(shape, color, style = Stroke(stroke, cap = StrokeCap.Round, join = StrokeJoin.Round)) }
    }
}

@Composable
fun Btn(text: String, modifier: Modifier = Modifier, primary: Boolean = false, danger: Boolean = false, enabled: Boolean = true, onClick: () -> Unit) {
    val shape = RoundedCornerShape(13.dp)
    Box(
        modifier.alpha(if (enabled) 1f else 0.4f).clip(shape).background(if (primary) look.lavender else look.control)
            .border(1.dp, if (primary) Color.Transparent else look.line, shape)
            .clickable(enabled, role = Role.Button, onClick = onClick).defaultMinSize(minHeight = 44.dp).padding(horizontal = 18.dp, vertical = 10.dp),
        Alignment.Center,
    ) { Text(text, size = 15, weight = FontWeight.SemiBold, color = if (primary) look.lavenderInk else if (danger) look.bad else look.ink, align = TextAlign.Center) }
}

@Composable
fun IconBtn(glyph: String, says: String, color: Color = look.soft, onClick: () -> Unit) = Box(
    Modifier.size(44.dp).clip(RoundedCornerShape(11.dp)).clickable(role = Role.Button, onClick = onClick).semantics { contentDescription = says },
    Alignment.Center,
) { Glyph(glyph, color, 19.dp) }

@Composable
fun Card(modifier: Modifier = Modifier, chosen: Boolean = false, content: @Composable ColumnScope.() -> Unit) {
    val shape = RoundedCornerShape(18.dp)
    Column(
        modifier.fillMaxWidth().clip(shape).background(look.raised).border(if (chosen) 2.dp else 1.dp, if (chosen) look.ink else look.line, shape).padding(18.dp),
        Arrangement.spacedBy(12.dp), content = content,
    )
}

/** Something that needs attention, on lavender. */
@Composable
fun Banner(text: String, button: String, onClick: () -> Unit) = Row(
    Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(look.lavender).padding(18.dp, 14.dp, 14.dp, 14.dp),
    Arrangement.spacedBy(14.dp), Alignment.CenterVertically,
) {
    Text(text, Modifier.weight(1f), 14, color = look.lavenderInk)
    Btn(button, onClick = onClick)
}

@Composable
fun Field(
    state: TextFieldState,
    hint: String,
    modifier: Modifier = Modifier,
    icon: String? = null,
    minLines: Int = 1,
    maxLines: Int = 1,
    options: KeyboardOptions = KeyboardOptions.Default,
    onDone: (() -> Unit)? = null,
) {
    var focused by remember { mutableStateOf(false) }
    val edge by animateColorAsState(if (focused) look.ink else look.line, label = "edge")
    val shape = RoundedCornerShape(13.dp)
    val style = TextStyle(look.ink, 16.sp, fontFamily = look.sans, lineHeight = 23.sp)
    BasicTextField(
        state, modifier.fillMaxWidth().onFocusChanged { focused = it.isFocused }, textStyle = style, cursorBrush = SolidColor(look.ink),
        lineLimits = if (maxLines == 1) TextFieldLineLimits.SingleLine else TextFieldLineLimits.MultiLine(minLines, maxLines),
        keyboardOptions = options, onKeyboardAction = onDone?.let { done -> KeyboardActionHandler { done() } },
        decorator = TextFieldDecorator { inside ->
            Row(
                Modifier.clip(shape).background(look.well).border(1.dp, edge, shape).defaultMinSize(minHeight = 48.dp).padding(horizontal = 14.dp, vertical = 12.dp),
                Arrangement.spacedBy(10.dp), if (minLines > 1) Alignment.Top else Alignment.CenterVertically,
            ) {
                if (icon != null) Glyph(icon, look.faint, 18.dp)
                Box(Modifier.weight(1f)) {
                    if (state.text.isEmpty()) BasicText(hint, style = style.copy(color = look.faint))
                    inside()
                }
            }
        },
    )
}

@Composable
private fun Knob(on: Boolean) {
    val at by animateDpAsState(if (on) 23.dp else 3.dp, label = "knob")
    val ground by animateColorAsState(if (on) look.accent else look.line, label = "ground")
    Box(Modifier.size(48.dp, 28.dp).clip(CircleShape).background(ground)) { Box(Modifier.offset(at, 3.dp).size(22.dp).clip(CircleShape).background(Color.White)) }
}

/** One setting: its name, what it does, and its control. */
@Composable
fun SettingRow(title: String, detail: String = "", last: Boolean = false, below: Boolean = false, modifier: Modifier = Modifier, control: @Composable RowScope.() -> Unit) = Column(modifier.fillMaxWidth()) {
    Row(Modifier.padding(vertical = 14.dp), Arrangement.spacedBy(18.dp), Alignment.CenterVertically) {
        Column(Modifier.weight(1f), Arrangement.spacedBy(3.dp)) {
            Text(title, size = 16, weight = FontWeight.Medium)
            if (detail.isNotEmpty()) Note(detail, size = 13)
        }
        if (!below) control()
    }
    if (below) Row(Modifier.padding(bottom = 16.dp), content = control)
    if (!last) Box(Modifier.fillMaxWidth().height(1.dp).background(look.line))
}

/** The whole row turns it on and off. */
@Composable
fun ToggleRow(title: String, detail: String, on: Boolean, last: Boolean = false, onChange: (Boolean) -> Unit) =
    SettingRow(title, detail, last, modifier = Modifier.toggleable(on, role = Role.Switch, onValueChange = onChange)) { Knob(on) }

@Composable
fun <T> Segments(options: List<Pair<T, String>>, value: T, onPick: (T) -> Unit) = Row(Modifier.clip(RoundedCornerShape(14.dp)).background(look.hover).padding(4.dp)) {
    for ((v, label) in options) {
        val on = v == value
        val shape = RoundedCornerShape(11.dp)
        Box(
            Modifier.clip(shape).background(if (on) look.control else Color.Transparent).border(1.dp, if (on) look.line else Color.Transparent, shape)
                .selectable(on, role = Role.RadioButton) { onPick(v) }.defaultMinSize(minHeight = 40.dp).padding(horizontal = 16.dp),
            Alignment.Center,
        ) { Text(label, size = 14, weight = if (on) FontWeight.SemiBold else FontWeight.Medium, color = if (on) look.ink else look.soft) }
    }
}

@Composable
fun Progress(value: Float) = Box(Modifier.fillMaxWidth().height(6.dp).clip(CircleShape).background(look.line)) {
    Box(Modifier.fillMaxWidth(value.coerceIn(0.02f, 1f)).fillMaxHeight().clip(CircleShape).background(look.accent))
}

/** The mark: five bars. */
@Composable
fun Bars(color: Color, modifier: Modifier = Modifier, levels: List<Float> = listOf(0.16f, 0.5f, 0.36f, 0.78f, 0.6f, 0.92f, 0.6f, 0.78f, 0.36f, 0.5f, 0.16f), wide: Dp = 6.dp, tall: Dp = 74.dp) =
    Row(modifier.height(tall), Arrangement.spacedBy(wide), Alignment.CenterVertically) {
        for (l in levels) Box(Modifier.width(wide).height(wide + (tall - wide) * l).clip(CircleShape).background(color))
    }

@Composable
fun Themed(l: Look, content: @Composable () -> Unit) = CompositionLocalProvider(
    LocalLook provides l,
    LocalTextSelectionColors provides TextSelectionColors(handleColor = l.accent, backgroundColor = l.lavender.copy(alpha = 0.6f)),
    content = content,
)
