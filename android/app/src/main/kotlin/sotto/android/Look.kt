package sotto.android

import android.content.Context
import android.content.res.Configuration
import android.graphics.Path
import android.graphics.Typeface
import androidx.core.graphics.PathParser

/** The desktop app's colours, from sotto/ui/Sotto/Theme.qml. */
class Palette(
    val dark: Boolean,
    val base: Int, val paper: Int, val raised: Int, val control: Int, val well: Int, val hover: Int, val line: Int,
    val ink: Int, val soft: Int, val faint: Int, val lavender: Int, val good: Int, val bad: Int,
) {
    val lavenderInk = INK
    val green = 0xFF0F4A43.toInt()
    val onGreen = CREAM
    val onGreenSoft = 0xFFC9DDD6.toInt()

    companion object {
        const val INK = 0xFF1A1A1A.toInt()
        const val CREAM = 0xFFFDFCF0.toInt()
        /** The recording pill, and its stop button. */
        const val PILL = 0xFF161614.toInt()
        const val STOP = 0xFFD8513A.toInt()

        private fun c(rgb: Int) = rgb or 0xFF000000.toInt()

        val light = Palette(
            false, base = c(0xF7F5E4), paper = c(0xFFFEF6), raised = c(0xFFFFFF), control = c(0xFFFFFF), well = c(0xFFFFFF), hover = c(0xF3F0DE), line = c(0xE8E5D3),
            ink = c(0x1A1A1A), soft = c(0x5F5D52), faint = c(0x717062), lavender = c(0xE6CFFB), good = c(0x227455), bad = c(0xB93F28),
        )
        val dark = Palette(
            true, base = c(0x161613), paper = c(0x1E1E1A), raised = c(0x292923), control = c(0x3A3A31), well = c(0x191916), hover = c(0x30302A), line = c(0x3E3E35),
            ink = c(0xF4F2E3), soft = c(0xB8B6A6), faint = c(0x9C9A8B), lavender = c(0xC9A9EE), good = c(0x6CC3A0), bad = c(0xF08A72),
        )

        fun of(theme: String, config: Configuration) = when (theme) {
            "light" -> light
            "dark" -> dark
            else -> if (config.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES) dark else light
        }
    }
}

/** Figtree, from the desktop app's folder. */
object Fonts {
    private val made = HashMap<String, Typeface>()
    fun of(context: Context, file: String): Typeface = made.getOrPut(file) { Typeface.createFromAsset(context.assets, file) }
    fun medium(context: Context) = of(context, "Figtree-Medium.ttf")
    fun semiBold(context: Context) = of(context, "Figtree-SemiBold.ttf")
}

/** Line icons on a 24 by 24 grid, mostly from sotto/ui/Sotto/Icon.qml. */
object Glyphs {
    const val X = "M18 6 6 18M6 6l12 12"
    const val CHECK = "M20 6 9 17l-5-5"
    const val PLUS = "M5 12h14M12 5v14"
    const val SEARCH = "M21 21l-4.3-4.3M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16z"
    const val HOME = "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"
    const val BOOK = "M4 19V5a2 2 0 0 1 2-2h14v18H6a2 2 0 0 1 0-4h14M9 7.5h6"
    const val ZAP = "M13 2 4 14h7l-1 8 9-12h-7z"
    const val SLIDERS = "M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"
    const val CPU = "M6 6h12v12H6zM10 10h4v4h-4zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"
    const val PEN = "M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4"
    const val COPY = "M9 9h11v11H9zM5 15H4V4h11v1"
    const val TRASH = "M3 6h18M8 6V4h8v2M19 6l-1 15H6L5 6"
    const val MIC = "M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v1a7 7 0 0 1-14 0v-1M12 18v4"
    const val LOCK = "M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4"
    const val BACK = "M19 12H5M11 6l-6 6 6 6"
    const val KEYS = "M2 6h20v12H2zM6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"
    const val DELETE = "M8 5h13v14H8l-6-7zM12 9.5l5 5M17 9.5l-5 5"
    const val ENTER = "M20 5v7a3 3 0 0 1-3 3H4M9 10l-5 5 5 5"
    const val SEND = "M12 20V4M5 11l7-7 7 7"
    const val NEXT = "M5 12h14M13 6l6 6-6 6"
    const val SPACE = "M4 10v4h16v-4"

    private val made = HashMap<String, Path>()
    fun path(glyph: String): Path = made.getOrPut(glyph) { PathParser.createPathFromPathData(glyph) }
}
