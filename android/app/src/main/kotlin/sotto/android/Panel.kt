package sotto.android

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.view.WindowInsets
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import sotto.core.BANDS
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

/**
 * What the keyboard looks like: a line of text or the waveform, one large button to talk, and a few keys.
 * Plain views, because inside an input method they are steadier than Compose.
 */
@SuppressLint("ViewConstructor", "SetTextI18n")
class Panel(context: Context, val colours: Palette, private val keys: Keys) : FrameLayout(context) {
    interface Keys {
        fun talkDown()
        fun talkUp()
        fun talkToggle()
        fun stop()
        fun cancel()
        fun act()
        fun space()
        fun enter()
        fun backspace(wholeWord: Boolean)
        fun otherKeyboard()
        fun chooseKeyboard()
        fun openApp()
        val vibrates: Boolean
    }

    private val short = resources.configuration.screenHeightDp < 480 // a phone on its side
    private val wave = Wave(context, colours)
    private val says = TextView(context).apply {
        id = R.id.panel_says
        typeface = Fonts.medium(context)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
        setTextColor(colours.soft)
        gravity = Gravity.CENTER
        maxLines = 2
        ellipsize = TextUtils.TruncateAt.END
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
    }
    private val clock = TextView(context).apply {
        typeface = Fonts.medium(context)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
        setTextColor(colours.soft)
        fontFeatureSettings = "tnum"
        gravity = Gravity.CENTER
    }
    private val chip = Key(context, "", null, colours, colours.lavender, colours.lavenderInk).apply {
        id = R.id.panel_action
        edge = 0
        setOnClickListener { tick(); keys.act() }
    }
    private val settings = Key(context, "Open ${context.appName}", Glyphs.SLIDERS, colours, 0, colours.faint).apply {
        edge = 0
        setOnClickListener { keys.openApp() }
    }
    private val cancel = Key(context, "Cancel", Glyphs.X, colours, colours.control, colours.ink, round = true).apply {
        id = R.id.panel_cancel
        setOnClickListener { tick(); keys.cancel() }
    }
    private val stop = Key(context, "Stop and insert", null, colours, Palette.STOP, 0xFFFFFFFF.toInt(), round = true, square = true).apply {
        id = R.id.panel_stop
        edge = 0
        setOnClickListener { tick(); keys.stop() }
    }
    private val talk = Key(context, "Hold to talk", Glyphs.MIC, colours, colours.lavender, colours.lavenderInk, round = true, label = true).apply {
        id = R.id.panel_talk
        edge = 0
    }
    private val space = Key(context, "Space", Glyphs.SPACE, colours, colours.control, colours.soft).apply {
        id = R.id.panel_space
        setOnClickListener { tick(); keys.space() }
    }
    private val backspace = Key(context, "Backspace", Glyphs.DELETE, colours, colours.control, colours.ink).apply { id = R.id.panel_backspace }
    private val enter = Key(context, "Enter", Glyphs.ENTER, colours, colours.control, colours.ink).apply {
        id = R.id.panel_enter
        setOnClickListener { tick(); keys.enter() }
    }
    private val other = Key(context, "Previous keyboard", Glyphs.KEYS, colours, colours.control, colours.ink).apply {
        id = R.id.panel_other
        setOnClickListener { tick(); keys.otherKeyboard() }
        setOnLongClickListener { keys.chooseKeyboard(); true }
    }

    init {
        setBackgroundColor(colours.base)
        val column = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), dp(6), dp(12), dp(10))
        }
        val middle = LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(says, LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
            addView(chip, LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, dp(40)).apply { marginStart = dp(12) })
        }
        column.addView(
            FrameLayout(context).apply {
                addView(middle, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
                addView(wave, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT).apply { marginStart = dp(56); marginEnd = dp(56) })
                addView(settings, LayoutParams(dp(48), dp(48), Gravity.START or Gravity.CENTER_VERTICAL))
                addView(clock, LayoutParams(dp(56), dp(48), Gravity.END or Gravity.CENTER_VERTICAL))
            },
            LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, dp(if (short) 48 else 64)),
        )
        val side = dp(if (short) 52 else 60)
        column.addView(
            LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(cancel, LinearLayout.LayoutParams(side, side))
                addView(talk, LinearLayout.LayoutParams(0, dp(if (short) 56 else 88), 1f).apply { marginStart = dp(12); marginEnd = dp(12) })
                addView(stop, LinearLayout.LayoutParams(side, side))
            },
            LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT),
        )
        column.addView(
            LinearLayout(context).apply {
                addView(other, LinearLayout.LayoutParams(0, dp(48), 1.1f))
                for ((key, wide) in listOf(space to 3.6f, backspace to 1.1f, enter to 1.1f)) {
                    addView(key, LinearLayout.LayoutParams(0, dp(48), wide).apply { marginStart = dp(8) })
                }
            },
            LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { topMargin = dp(if (short) 8 else 16) },
        )
        // On a tablet it stays within reach.
        addView(column, LayoutParams(minOf(resources.displayMetrics.widthPixels, dp(600)), LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL))
        talk()
        repeating()
    }

    private fun dp(n: Int) = Math.round(n * resources.displayMetrics.density)

    private fun tick() {
        if (keys.vibrates) performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        requestApplyInsets()
    }

    /** Below the keys is the system's bar for going back and changing keyboards. */
    override fun onApplyWindowInsets(insets: WindowInsets): WindowInsets {
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
            setPadding(bars.left, 0, bars.right, bars.bottom)
        } else {
            @Suppress("DEPRECATION")
            setPadding(insets.systemWindowInsetLeft, 0, insets.systemWindowInsetRight, insets.systemWindowInsetBottom)
        }
        post(::requestLayout) // when the window first opens, Android is in the middle of a layout, and forgets this one
        return insets
    }

    // --- touch ----------------------------------------------------------------------------------------------------

    /** Hold to talk and let go, or tap for hands-free. While holding, slide onto the cross to throw it away. */
    @SuppressLint("ClickableViewAccessibility") // performClick is what the toggle below is for
    private fun talk() {
        var over = false
        fun overCancel(e: MotionEvent): Boolean {
            val from = IntArray(2).also(talk::getLocationInWindow)
            val to = IntArray(2).also(cancel::getLocationInWindow)
            val x = from[0] + e.x - to[0]
            val y = from[1] + e.y - to[1]
            return cancel.visibility == VISIBLE && x in -dp(8).toFloat()..cancel.width + dp(8).toFloat() && y in -dp(16).toFloat()..cancel.height + dp(16).toFloat()
        }
        talk.setOnTouchListener { v, e ->
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    v.isPressed = true
                    over = false
                    tick()
                    keys.talkDown()
                }
                MotionEvent.ACTION_MOVE -> {
                    val now = overCancel(e)
                    if (now != over) {
                        over = now
                        cancel.isPressed = now
                        tick()
                    }
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    v.isPressed = false
                    cancel.isPressed = false
                    if (over) keys.cancel() else keys.talkUp()
                    tick()
                }
            }
            true
        }
        talk.setOnClickListener { keys.talkToggle() } // from a screen reader
    }

    /** One letter for a tap. Held down it goes on, and after a while by whole words. */
    @SuppressLint("ClickableViewAccessibility")
    private fun repeating() {
        var times = 0
        val again = object : Runnable {
            override fun run() {
                times++
                keys.backspace(wholeWord = times > 18)
                backspace.postDelayed(this, if (times > 18) 180 else 60)
            }
        }
        backspace.setOnTouchListener { v, e ->
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    v.isPressed = true
                    times = 0
                    tick()
                    keys.backspace(wholeWord = false)
                    v.postDelayed(again, 420)
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    v.isPressed = false
                    v.removeCallbacks(again)
                }
            }
            true
        }
        backspace.setOnClickListener { keys.backspace(wholeWord = false) }
    }

    // --- what to show -----------------------------------------------------------------------------------------------

    fun enterGlyph(glyph: String) {
        enter.glyph = glyph
        enter.contentDescription = when (glyph) {
            Glyphs.SEARCH -> "Search"
            Glyphs.SEND -> "Send"
            Glyphs.NEXT -> "Next"
            Glyphs.CHECK -> "Done"
            else -> "Enter"
        }
    }

    fun level(bands: FloatArray) = wave.level(bands)

    fun show(d: Dictation, secret: Boolean) {
        val mode = if (secret) Dictation.Mode.IDLE else d.mode
        val recording = mode == Dictation.Mode.RECORDING
        val line = when {
            secret -> "${context.appName} doesn't listen in password fields"
            mode == Dictation.Mode.NOTICE -> d.notice
            recording && d.quiet -> "I can't hear you. Is the microphone on?"
            mode == Dictation.Mode.IDLE -> "Hold to talk, or tap for hands-free"
            else -> ""
        }
        wave.mode(if (line.isNotEmpty()) Wave.OFF else if (recording) Wave.LIVE else Wave.THINKING)
        if (says.text.toString() != line) says.text = line
        says.visibility = if (line.isEmpty()) GONE else VISIBLE
        says.setTextColor(if (mode == Dictation.Mode.NOTICE || recording) colours.ink else colours.soft)
        val button = if (mode == Dictation.Mode.NOTICE) d.action else ""
        chip.text = button
        chip.contentDescription = button
        chip.visibility = if (button.isEmpty()) GONE else VISIBLE
        settings.visibility = if (mode == Dictation.Mode.IDLE) VISIBLE else INVISIBLE
        // A line on its own goes in the middle. With a button it starts on the left, and the button sits at the end.
        says.gravity = if (button.isEmpty()) Gravity.CENTER else Gravity.CENTER_VERTICAL or Gravity.START
        val edge = dp(if (button.isEmpty()) 48 else 6)
        says.setPaddingRelative(edge, 0, if (button.isEmpty()) edge else 0, 0)
        clock.text = if (recording && d.free) d.seconds.toInt().let { "%d:%02d".format(it / 60, it % 60) } else ""

        cancel.visibility = if (recording) VISIBLE else INVISIBLE
        stop.visibility = if (recording && d.free) VISIBLE else INVISIBLE
        talk.isEnabled = !secret
        talk.glyph = if (secret) Glyphs.LOCK else if (recording) null else Glyphs.MIC
        talk.fill = if (secret) colours.hover else if (recording) Palette.PILL else colours.lavender
        talk.edge = if (recording && colours.dark) 0x3DFDFCF0 else 0
        talk.tint = if (secret) colours.faint else if (recording) Palette.CREAM else colours.lavenderInk
        talk.text = if (secret) "Off" else if (!recording) "Hold to talk" else if (d.free) "Tap to stop" else "Let go to type"
        talk.contentDescription = if (recording) "Stop and insert" else "Talk"
        keepScreenOn = recording // or a long thought ends when the screen goes dark
    }
}

/** A key: a rounded shape with an icon, words, or both. A Button to screen readers. */
@SuppressLint("ViewConstructor")
class Key(
    context: Context,
    name: String,
    glyph: String?,
    private val colours: Palette,
    fill: Int,
    tint: Int,
    private val round: Boolean = false,
    /** A small square: stop. */
    private val square: Boolean = false,
    private val label: Boolean = false,
) : View(context) {
    var glyph = glyph
        set(value) { if (field != value) { field = value; invalidate() } }
    var fill = fill
        set(value) { if (field != value) { field = value; invalidate() } }
    var tint = tint
        set(value) { if (field != value) { field = value; invalidate() } }
    var edge = colours.line
        set(value) { if (field != value) { field = value; invalidate() } }
    var text = if (label) name else ""
        set(value) { if (field != value) { field = value; requestLayout(); invalidate() } }

    private val density = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
        strokeWidth = 1.8f
    }
    private val words = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        typeface = Fonts.semiBold(context)
        textSize = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, if (label) 18f else 14f, resources.displayMetrics)
    }
    private val box = RectF()

    init {
        contentDescription = name
        isClickable = true
        isFocusable = true
    }

    override fun getAccessibilityClassName(): CharSequence = Button::class.java.name

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        info.isEnabled = isEnabled
    }

    override fun onMeasure(w: Int, h: Int) {
        val wanted = (words.measureText(text) + 28 * density).toInt()
        setMeasuredDimension(resolveSize(wanted, w), resolveSize((40 * density).toInt(), h))
    }

    override fun drawableStateChanged() {
        super.drawableStateChanged()
        val small = if (isPressed) 0.96f else 1f
        if (scaleX != small) animate().scaleX(small).scaleY(small).setDuration(90).start()
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        val radius = if (round || text.isNotEmpty()) height / 2f else 12 * density
        val half = density / 2
        box.set(half, half, width - half, height - half)
        if (fill != 0) {
            paint.style = Paint.Style.FILL
            paint.color = fill
            canvas.drawRoundRect(box, radius, radius, paint)
            if (isPressed) {
                paint.color = if (colours.dark) 0x1AFFFFFF else 0x0F000000
                canvas.drawRoundRect(box, radius, radius, paint)
            }
        }
        if (edge != 0 || isFocused) {
            paint.style = Paint.Style.STROKE
            paint.strokeWidth = if (isFocused) 2 * density else density
            paint.color = if (isFocused) colours.ink else edge
            canvas.drawRoundRect(box, radius, radius, paint)
        }
        val icon = (if (label) 26 else 22) * density
        val gap = if (glyph != null && text.isNotEmpty()) 10 * density else 0f
        val total = (if (glyph != null) icon else 0f) + gap + words.measureText(text)
        var x = (width - total) / 2
        glyph?.let {
            line.color = tint
            canvas.save()
            canvas.translate(x, (height - icon) / 2)
            canvas.scale(icon / 24, icon / 24)
            canvas.drawPath(Glyphs.path(it), line)
            canvas.restore()
            x += icon + gap
        }
        if (text.isNotEmpty()) {
            words.color = tint
            canvas.drawText(text, x, height / 2f - (words.ascent() + words.descent()) / 2, words)
        }
        if (square) {
            paint.style = Paint.Style.FILL
            paint.color = tint
            val s = 9 * density
            canvas.drawRoundRect(width / 2f - s, height / 2f - s, width / 2f + s, height / 2f + s, 4 * density, 4 * density, paint)
        }
    }
}

/** The waveform of sotto/ui/Sotto/Bars.qml: low voices in the middle, consonants at the edges. While thinking, a slow wave. */
@SuppressLint("ViewConstructor")
class Wave(context: Context, private val colours: Palette) : View(context) {
    private val density = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private var mode = OFF
    private var goal = FloatArray(BANDS)
    private val now = FloatArray(BANDS)
    private var drawn = 0L

    init {
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        visibility = INVISIBLE
    }

    fun mode(new: Int) {
        if (new == mode) return
        mode = new
        goal = FloatArray(BANDS)
        visibility = if (new == OFF) INVISIBLE else VISIBLE
        invalidate()
    }

    fun level(bands: FloatArray) {
        goal = bands
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        val at = System.nanoTime() / 1_000_000
        val ease = ((at - drawn) / 60f).coerceIn(0f, 1f)
        drawn = at
        val clock = at % 1100 / 1100.0 * 2 * PI
        val count = BANDS * 2 - 1
        val wide = 5 * density
        val step = 10 * density
        val tall = height * 0.78f
        var moving = mode == THINKING
        for (i in 0 until BANDS) {
            if (abs(goal[i] - now[i]) > 0.004f) moving = true
            now[i] += (goal[i] - now[i]) * ease
        }
        for (i in 0 until count) {
            val band = abs(i - (count - 1) / 2)
            val level = if (mode == THINKING) (0.16 + 0.16 * sin(clock - i * 0.62)).toFloat() else now[band] * (1 - band * 0.055f)
            // Lavender is too pale to stand on the light background.
            paint.color = if (mode == LIVE) colours.ink else if (colours.dark) colours.lavender else 0xFF7A5AA6.toInt()
            paint.alpha = if (mode == THINKING) (255 * (0.45f + level * 1.7f)).toInt().coerceIn(0, 255) else 255
            val h = wide + (tall - wide) * level.coerceIn(0f, 1f)
            val x = width / 2f + (i - (count - 1) / 2) * step
            canvas.drawRoundRect(x - wide / 2, (height - h) / 2, x + wide / 2, (height + h) / 2, wide / 2, wide / 2, paint)
        }
        if (moving) postInvalidateOnAnimation()
    }

    companion object {
        const val OFF = 0
        const val LIVE = 1
        const val THINKING = 2
    }
}
