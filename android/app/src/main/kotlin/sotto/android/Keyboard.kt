package sotto.android

import android.content.Intent
import android.content.res.Configuration
import android.icu.text.BreakIterator
import android.inputmethodservice.InputMethodService
import android.os.Build
import android.text.InputType
import android.view.KeyEvent
import android.view.View
import android.view.Window
import android.view.WindowInsetsController
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.view.inputmethod.InputMethodSubtype
import sotto.core.fitted

/** The voice keyboard. It shows [Panel], and puts what [Dictation] produces where the cursor is. */
class Keyboard : InputMethodService(), Place, Panel.Keys {
    private val dictation get() = app.dictation
    private var panel: Panel? = null
    /** Chosen a moment ago. Another keyboard's microphone key wants us to listen at once, but only that first time. */
    private var fresh = true
    override var field = Field("", 0, 0, secret = false, private = false)
        private set

    override fun onCreate() {
        super.onCreate()
        dictation.place = this
        window.window?.apply {
            // On its side, a phone would leave a gap next to the camera. The panel keeps its keys clear of it.
            attributes = attributes.apply { layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES }
            if (Build.VERSION.SDK_INT >= 29) isNavigationBarContrastEnforced = false
        }
    }

    override fun onDestroy() {
        dictation.leave()
        if (dictation.place == this) dictation.place = null
        super.onDestroy()
    }

    override fun onCreateInputView(): View {
        val colours = Palette.of(app.prefs.theme, resources.configuration)
        window.window?.let { systemButtons(it, colours) }
        return Panel(this, colours, this).also { panel = it }
    }

    /** The system draws its buttons for going back and changing keyboards on top of ours. */
    @Suppress("DEPRECATION") // the new ways don't exist on older phones, where the old ones still work
    private fun systemButtons(window: Window, colours: Palette) {
        if (Build.VERSION.SDK_INT >= 30) {
            val light = WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            window.insetsController?.setSystemBarsAppearance(if (colours.dark) 0 else light, light)
        } else {
            window.navigationBarColor = colours.base
            window.decorView.systemUiVisibility = if (colours.dark) 0 else View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        }
    }

    /** With a hardware keyboard attached, Android would hide this one. But it isn't for typing. */
    override fun onEvaluateInputViewShown(): Boolean {
        super.onEvaluateInputViewShown()
        return true
    }

    override fun onEvaluateFullscreenMode() = false

    override fun onStartInput(info: EditorInfo, restarting: Boolean) {
        super.onStartInput(info, restarting)
        val new = fieldOf(info)
        if (!new.same(field) || new.secret) dictation.leave()
        field = new
    }

    override fun onStartInputView(info: EditorInfo, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        val colours = Palette.of(app.prefs.theme, resources.configuration)
        if (panel?.colours != colours) setInputView(onCreateInputView()) // the theme was changed in the app
        panel?.enterGlyph(enterGlyph(info))
        if (!field.secret) {
            // Get the models ready while the finger is on its way to the button.
            app.model()?.let { m -> Thread({ app.recognizer.warm(m) }, "sotto-load").start() }
            dictation.warm()
            dictation.arrive()
        }
        show()
        greet()
        app.devices.open(60_000)
    }

    /** Which of the two we are is in res/xml/keyboard.xml. */
    private val asVoiceInput get() = getSystemService(InputMethodManager::class.java).currentInputMethodSubtype?.mode == "voice"

    private fun greet() {
        if (fresh && asVoiceInput) dictation.visit()
        fresh = false
    }

    override fun onCurrentInputMethodSubtypeChanged(newSubtype: InputMethodSubtype?) {
        super.onCurrentInputMethodSubtypeChanged(newSubtype)
        fresh = true
        if (isInputViewShown) greet()
    }

    override fun onFinishInputView(finishingInput: Boolean) {
        super.onFinishInputView(finishingInput)
        dictation.leave()
    }

    override fun onWindowHidden() {
        super.onWindowHidden()
        dictation.leave()
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig) // makes a new panel
        show()
    }

    // --- Place -----------------------------------------------------------------------------------------------------

    override fun insert(text: String): String? {
        val ic = currentInputConnection ?: return null
        val whole = fitted(text, ic.getTextBeforeCursor(2, 0), ic.getTextAfterCursor(1, 0))
        return whole.takeIf { ic.commitText(it, 1) }
    }

    override fun takeBack(inserted: String): Boolean {
        val ic = currentInputConnection ?: return false
        if (ic.getTextBeforeCursor(inserted.length, 0)?.toString() != inserted) return false
        return ic.deleteSurroundingText(inserted.length, 0)
    }

    override fun show() {
        panel?.show(dictation, field.secret)
    }

    override fun level(bands: FloatArray) {
        panel?.level(bands)
    }

    override fun done() {
        if (app.prefs.goBack) goBack()
    }

    override fun goBack() {
        // What was typed is still on its way to the app, and is lost if the keyboard goes before it is there. The app answers in order.
        currentInputConnection?.getTextBeforeCursor(1, 0)
        otherKeyboard()
    }

    override fun openApp() {
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    // --- Panel.Keys ------------------------------------------------------------------------------------------------

    override fun talkDown() = dictation.press()
    override fun talkUp() = dictation.release()
    override fun talkToggle() = dictation.toggle()
    override fun stop() = dictation.stop()
    override fun cancel() = dictation.cancel()
    override fun act() = dictation.act()
    override val vibrates get() = app.prefs.vibrate

    override fun space() {
        currentInputConnection?.commitText(" ", 1)
    }

    override fun enter() {
        val info = currentInputEditorInfo ?: return
        // Text boxes with several lines want a new line, others want their button pressed.
        if (info.inputType == InputType.TYPE_NULL) sendDownUpKeyEvents(KeyEvent.KEYCODE_ENTER)
        else if (!sendDefaultEditorAction(true)) currentInputConnection?.commitText("\n", 1)
    }

    override fun backspace(wholeWord: Boolean) {
        val ic = currentInputConnection ?: return
        if (currentInputEditorInfo?.inputType == InputType.TYPE_NULL) return sendDownUpKeyEvents(KeyEvent.KEYCODE_DEL)
        if (!ic.getSelectedText(0).isNullOrEmpty()) {
            ic.commitText("", 1)
            return
        }
        val before = ic.getTextBeforeCursor(64, 0)?.toString().orEmpty()
        if (before.isEmpty()) return sendDownUpKeyEvents(KeyEvent.KEYCODE_DEL) // some fields don't say what is in them
        ic.deleteSurroundingText(before.length - cutBefore(before, wholeWord), 0)
    }

    override fun otherKeyboard() {
        // Android doesn't always remember the previous one.
        if (!switchToPreviousInputMethod() && !switchToNextInputMethod(false)) chooseKeyboard()
    }

    override fun chooseKeyboard() = getSystemService(InputMethodManager::class.java).showInputMethodPicker()

    companion object {
        fun fieldOf(info: EditorInfo): Field {
            val type = info.inputType
            val variation = type and InputType.TYPE_MASK_VARIATION
            val secret = when (type and InputType.TYPE_MASK_CLASS) {
                InputType.TYPE_CLASS_TEXT -> variation == InputType.TYPE_TEXT_VARIATION_PASSWORD ||
                    variation == InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD || variation == InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD
                InputType.TYPE_CLASS_NUMBER -> variation == InputType.TYPE_NUMBER_VARIATION_PASSWORD
                else -> false
            }
            val private = info.imeOptions and EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING != 0
            return Field(info.packageName.orEmpty(), info.fieldId, type, secret, private || secret)
        }

        fun enterGlyph(info: EditorInfo): String {
            if (info.imeOptions and EditorInfo.IME_FLAG_NO_ENTER_ACTION != 0) return Glyphs.ENTER
            return when (info.imeOptions and EditorInfo.IME_MASK_ACTION) {
                EditorInfo.IME_ACTION_SEARCH -> Glyphs.SEARCH
                EditorInfo.IME_ACTION_SEND -> Glyphs.SEND
                EditorInfo.IME_ACTION_GO, EditorInfo.IME_ACTION_NEXT -> Glyphs.NEXT
                EditorInfo.IME_ACTION_DONE -> Glyphs.CHECK
                else -> Glyphs.ENTER
            }
        }

        /** Where to cut [before] to take off its last letter, as people count them (an emoji can be seven characters), or its last word. */
        fun cutBefore(before: String, wholeWord: Boolean): Int {
            if (wholeWord) {
                val end = before.trimEnd().length
                return before.lastIndexOfAny(charArrayOf(' ', '\n', '\t'), end - 1) + 1
            }
            val letters = BreakIterator.getCharacterInstance()
            letters.setText(before)
            letters.last()
            return letters.previous().coerceAtLeast(0)
        }
    }
}
