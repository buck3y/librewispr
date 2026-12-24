package sotto.android

import android.content.ComponentName
import android.content.Intent
import android.graphics.Point
import android.os.Bundle
import android.os.SystemClock
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.StaleObjectException
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import sotto.core.CHUNK
import sotto.core.Models
import sotto.core.pcmOf
import sotto.core.testData
import java.util.concurrent.atomic.AtomicInteger
import java.util.regex.Pattern

/** The phone and what is on its screen, for the tests. */
object Phone {
    private const val PICTURES = "/data/local/tmp/sotto-pictures"
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    val app = instrumentation.targetContext.applicationContext as App
    val device: UiDevice = UiDevice.getInstance(instrumentation)
    val speech = pcmOf(testData("speech.wav"))!!
    val small = Models["parakeet-small"]!!
    val keyboard = "${app.packageName}/sotto.android.Keyboard"

    fun shell(command: String): String = device.executeShellCommand(command).trim()

    fun <T> onMain(job: () -> T): T {
        var out: Result<T>? = null
        instrumentation.runOnMainSync { out = runCatching(job) }
        return out!!.getOrThrow()
    }

    fun until(what: String, seconds: Int = 15, check: () -> Boolean) {
        val end = SystemClock.uptimeMillis() + seconds * 1000
        while (!check()) {
            if (SystemClock.uptimeMillis() >= end) {
                picture("failed-" + what.filter(Char::isLetterOrDigit), settle = 0)
                error("Waited $seconds s in vain: $what")
            }
            SystemClock.sleep(20)
        }
    }

    fun awake() {
        device.wakeUp()
        shell("wm dismiss-keyguard")
    }

    /** Everything a person does in the set-up, without the screens. */
    fun setUp() {
        awake()
        shell("pm grant ${app.packageName} android.permission.RECORD_AUDIO")
        shell("ime enable $keyboard")
        shell("ime set $keyboard")
        if (!app.models.installed(small)) app.models.download(small, { _, _ -> })
        app.prefs.setUp = true
        app.prefs.model = small.id
        app.prefs.history = true
        app.prefs.goBack = false
        app.prefs.stopAtPause = true
        app.prefs.writer = false // WriterTest is for that
        app.store.forget()
    }

    fun openApp() { // the way the home screen does it: Android doesn't let an app that isn't on the screen open itself
        shell("am start -n ${app.packageName}/sotto.android.MainActivity")
        device.wait(Until.hasObject(By.pkg(app.packageName).depth(0)), 10_000)
    }

    /** Something on the screen with these words, a regular expression. */
    fun find(words: String, seconds: Int): UiObject2? = device.wait(Until.findObject(By.text(Pattern.compile(words))), seconds * 1000L)
    fun seen(words: String): UiObject2 = find(words, 10) ?: run {
        picture("failed-" + words.filter(Char::isLetterOrDigit))
        error("\"$words\" isn't on the screen")
    }

    fun press(words: String) {
        for (attempt in 1..3) {
            try {
                return seen(words).click()
            } catch (e: StaleObjectException) {
                if (attempt == 3) throw e
            }
        }
    }

    fun scrollDown() {
        repeat(4) { device.swipe(device.displayWidth / 2, device.displayHeight * 3 / 4, device.displayWidth / 2, device.displayHeight / 4, 12) }
        SystemClock.sleep(800) // a page that still moves takes a tap as "stop"
    }

    /** Something further down on a long page, wherever that page was left. */
    fun scrollTo(words: String): UiObject2 {
        repeat(4) { device.swipe(device.displayWidth / 2, device.displayHeight / 4, device.displayWidth / 2, device.displayHeight * 3 / 4, 12) }
        for (i in 1..14) {
            SystemClock.sleep(700)
            val there = device.findObject(By.text(Pattern.compile(words)))
            if (there != null && there.visibleBounds.bottom < device.displayHeight * 0.82) return there // and not behind the row of pages
            device.swipe(device.displayWidth / 2, device.displayHeight * 6 / 10, device.displayWidth / 2, device.displayHeight * 4 / 10, 25)
        }
        return seen(words)
    }

    /** Keeps what is on the screen, for tools/phone.sh to collect. */
    fun picture(name: String, settle: Long = 700) {
        SystemClock.sleep(settle)
        shell("mkdir -p $PICTURES")
        shell("screencap -p $PICTURES/$name.png")
    }

    /** In MB. */
    fun memory(pid: Int) = Regex("TOTAL(?: PSS)?:?\\s+(\\d+)").find(shell("dumpsys meminfo $pid"))?.let { it.groupValues[1].toInt() / 1024 } ?: 0

    fun report(vararg numbers: Pair<String, Any>) = instrumentation.sendStatus(0, Bundle().apply {
        putString("stream", numbers.joinToString("", "\n") { "MEASURED ${it.first}: ${it.second}\n" })
    })

    fun openPad() {
        val pad = ComponentName(instrumentation.context.packageName, "sotto.android.PadActivity")
        app.startActivity(Intent().setComponent(pad).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        assertNotNull(device.wait(Until.findObject(By.desc("note")), 10_000))
    }

    fun field(name: String): UiObject2 = device.wait(Until.findObject(By.desc(name)), 5000) ?: error("no field $name")
    fun textIn(name: String) = field(name).text.orEmpty()

    /** Puts the cursor in a field, which brings up the keyboard. Like a person, it tries again when a tap came too early. */
    fun tap(name: String) {
        for (attempt in 1..4) {
            try {
                field(name).click()
                if (device.wait(Until.hasObject(By.res(app.packageName, "panel_talk")), 3000)) return
            } catch (e: StaleObjectException) { // the screen was still being drawn
                if (attempt == 4) throw e
            }
        }
        picture("failed-no-keyboard")
        error("the keyboard doesn't come up")
    }

    /** Of the keyboard that is there now. Where it isn't in plain view, tools/keyboards.sh says how to get to it. */
    fun pressMicrophoneOf(name: String) {
        InstrumentationRegistry.getArguments().getString("key")?.let { way ->
            for (attempt in 1..5) if (runCatching { field(name).click() }.isSuccess) break else SystemClock.sleep(300) // still on its way up
            picture("other-keyboard", settle = 4000)
            for (step in way.split(";")) {
                if (step == "ask") { // only the first time
                    val end = SystemClock.uptimeMillis() + 4000
                    while (Tape.open.get() == 0 && SystemClock.uptimeMillis() < end) {
                        try {
                            device.findObject(By.text(Pattern.compile("(?i)sotto.*")))?.click()
                        } catch (e: StaleObjectException) { // the question is gone: it has its answer
                            break
                        }
                    }
                    return
                }
                val at = step.split(",", ">").mapNotNull(String::toFloatOrNull).chunked(2).map { (x, y) -> Point((device.displayWidth * x).toInt(), (device.displayHeight * y).toInt()) }
                when (at.size) {
                    0 -> (device.wait(Until.findObject(By.desc(Pattern.compile("(?i).*$step.*"))), 4000) ?: error("no $step")).click()
                    1 -> device.click(at[0].x, at[0].y)
                    else -> device.swipe(at[0].x, at[0].y, at[1].x, at[1].y, 12)
                }
                SystemClock.sleep(700)
            }
            return
        }
        val key = By.desc(Pattern.compile("(?i)voice (input|typing)|microphone"))
        for (attempt in 1..5) {
            try {
                field(name).click()
                return (device.wait(Until.findObject(key), 3000) ?: continue).click()
            } catch (e: StaleObjectException) { // still on its way up
                SystemClock.sleep(300)
            }
        }
        picture("failed-no-microphone-key")
        error("the other keyboard shows no microphone key")
    }

    /** Once it has come up. Without a keyboard, "back" would leave the page. */
    fun hideKeyboard() {
        if (device.wait(Until.hasObject(By.res(app.packageName, "panel_talk")), 6000)) device.pressBack()
        device.wait(Until.gone(By.res(app.packageName, "panel_talk")), 3000)
    }

    /** Whichever keyboard is up. */
    fun hideAnyKeyboard() {
        if ("mInputShown=true" in shell("dumpsys input_method")) device.pressBack()
        SystemClock.sleep(600)
    }

    fun findKey(name: String): UiObject2? = device.findObject(By.res(app.packageName, "panel_$name"))
    fun key(name: String): UiObject2 = device.wait(Until.findObject(By.res(app.packageName, "panel_$name")), 8000) ?: error("no key $name")

    /** Holds the talk button for so long. Returns when it was let go. */
    fun hold(ms: Long, meanwhile: () -> Unit = {}): Long {
        val at: Point = key("talk").visibleCenter
        val down = SystemClock.uptimeMillis()
        val send = { action: Int ->
            val e = android.view.MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, at.x.toFloat(), at.y.toFloat(), 0)
            e.source = android.view.InputDevice.SOURCE_TOUCHSCREEN
            assertTrue(instrumentation.uiAutomation.injectInputEvent(e, true))
            e.recycle()
        }
        send(android.view.MotionEvent.ACTION_DOWN)
        SystemClock.sleep(ms)
        meanwhile()
        send(android.view.MotionEvent.ACTION_UP)
        return SystemClock.uptimeMillis()
    }
}

/** Recorded sound in place of the microphone, as fast as it would be spoken or faster. Then silence, until it is stopped. */
class Tape(private val pcm: ByteArray, private val speed: Int = 1) : AudioSource {
    private var at = 0
    private var next = SystemClock.uptimeMillis()
    @Volatile private var stopped = false

    override fun read(): ByteArray? {
        next += 20
        if (at < pcm.size) {
            if (at / CHUNK % speed != 0) next -= 20
        }
        SystemClock.sleep(maxOf(0, next - SystemClock.uptimeMillis()))
        if (stopped) return null
        val chunk = ByteArray(CHUNK)
        if (at < pcm.size) pcm.copyInto(chunk, 0, at, minOf(at + CHUNK, pcm.size))
        at += CHUNK
        return chunk
    }

    val played get() = at >= pcm.size
    override fun stop() {
        stopped = true
    }

    override fun close() {
        open.decrementAndGet()
    }

    companion object {
        /** How many are running now, and how many there have been. */
        val open = AtomicInteger()
        val opened = AtomicInteger()
        @Volatile var last: Tape? = null

        fun insert(pcm: ByteArray = Phone.speech, speed: Int = 1) {
            Microphone.open = {
                open.incrementAndGet()
                opened.incrementAndGet()
                Tape(pcm, speed).also { last = it }
            }
        }
    }
}
