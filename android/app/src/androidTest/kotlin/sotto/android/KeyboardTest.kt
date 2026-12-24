package sotto.android

import android.os.Process
import android.os.SystemClock
import android.view.KeyEvent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import sotto.android.Phone.app
import sotto.android.Phone.device
import sotto.android.Phone.hold
import sotto.android.Phone.key
import sotto.android.Phone.findKey
import sotto.android.Phone.openPad
import sotto.android.Phone.shell
import sotto.android.Phone.tap
import sotto.android.Phone.textIn
import sotto.android.Phone.until
import sotto.core.Entry
import sotto.core.Finisher
import java.io.File

/** The real keyboard, typing into another app what the real speech model makes of a recorded sentence. */
@RunWith(AndroidJUnit4::class)
class KeyboardTest {
    private val sentence = Regex("(?i).*report.*") // what every model hears in tests/data/speech.wav
    private val spoken = Phone.speech.size / 32L // ms

    @Before fun before() {
        Phone.setUp()
        Tape.insert()
        openPad()
        tap("note")
        until("the model is ready") { app.recognizer.process != 0 }
    }

    @After fun after() {
        until("the microphone is off") { Tape.open.get() == 0 }
        Microphone.open = ::Microphone
        until("nothing is left over") { Phone.onMain { app.dictation.mode != Dictation.Mode.PROCESSING } }
    }

    private fun says(what: String) = until("the keyboard says \"$what\"") { findKey("says")?.text.orEmpty().contains(what) }
    private fun history() = app.background.submit<List<Entry>> { app.store.history() }.get()

    @Test fun holdTalkAndLetGo() {
        val released = hold(spoken)
        until("the sentence arrives") { sentence.containsMatchIn(textIn("note")) }
        val arrived = SystemClock.uptimeMillis() - released
        until("it is in the history") { history().isNotEmpty() }
        val entry = history().single()
        assertEquals(textIn("note"), entry.text)
        assertEquals("", entry.failed)
        assertEquals("the sound is gone", 0, File(app.noBackupFilesDir, "sound").list().orEmpty().size)
        Phone.report("MB of memory, the app with its keyboard" to Phone.memory(Process.myPid()), "MB of memory, the speech model" to Phone.memory(app.recognizer.process))
        app.recognizer.stop()
        val cold = SystemClock.uptimeMillis()
        app.recognizer.warm(Phone.small)
        val words = "Okay, so um I talked to the plumber and he can come at three thirty pm on May twenty second. ".repeat(5)
        Finisher(app.store.personal()).finish(words)
        val rules = SystemClock.uptimeMillis()
        repeat(10) { Finisher(app.store.personal(), tools = true).finish(words) }
        Phone.report("ms for the rules, with 90 words" to (SystemClock.uptimeMillis() - rules) / 10)
        Phone.report("ms to load the model" to SystemClock.uptimeMillis() - cold)
        Phone.report("text" to entry.text, "heard" to entry.raw, "ms from release to text, seen from outside" to arrived, "ms from release to text, by the app" to entry.waitedMs)
    }

    @Test fun aSecondSentenceGetsItsSpace() {
        hold(spoken)
        until("the first") { textIn("note").isNotEmpty() }
        val one = textIn("note")
        hold(spoken)
        until("the second") { textIn("note").length > one.length }
        assertEquals("$one $one", textIn("note"))
    }

    @Test fun tapForHandsFree() {
        hold(60)
        until("it listens on") { findKey("stop") != null }
        until("all is said") { Tape.last!!.played }
        key("stop").click()
        until("the sentence arrives") { sentence.containsMatchIn(textIn("note")) }
    }

    @Test fun snippetsAreTypedOut() {
        app.store.saveSnippet("the report", "https://example.com/report.pdf")
        try {
            hold(spoken)
            until("the long version arrives") { "https://example.com/report.pdf" in textIn("note") }
        } finally {
            app.store.deleteSnippet(app.store.snippets().single().id)
        }
    }

    /** Android's own keyboard has a microphone key too. One press on it is all it takes. OTHER=… tools/phone.sh tries another one. */
    @Test fun theMicrophoneKeyOfAnotherKeyboard() {
        val other = InstrumentationRegistry.getArguments().getString("other") ?: shell("ime list -s").lines().first { it != Phone.keyboard }
        shell("ime enable $other")
        fun current() = shell("settings get secure default_input_method")
        fun pressIt() {
            shell("ime set $other")
            assertEquals(other, current())
            openPad()
            Phone.pressMicrophoneOf("note")
            until("it listens at once") { Tape.open.get() == 1 }
            assertEquals(Phone.keyboard, current())
        }
        pressIt()
        until("the sentence arrives after a pause", 20) { sentence.containsMatchIn(textIn("note")) }
        until("the other keyboard is back") { current() == other }
        assertEquals(0, Tape.open.get())

        Tape.insert((1..6).map { Phone.speech }.reduce(ByteArray::plus)) // they talk on
        pressIt()
        key("cancel").click()
        until("the other keyboard is back after a cross") { current() == other }
        assertEquals("", textIn("note"))

        Tape.insert(ByteArray(0))
        pressIt()
        until("nobody said anything, so it goes back", 20) { current() == other }

        app.prefs.stopAtPause = false
        try {
            Tape.insert()
            pressIt()
            until("all is said") { Tape.last!!.played }
            SystemClock.sleep(4000)
            assertEquals("still listening", 1, Tape.open.get())
            key("stop").click()
            until("the sentence arrives") { sentence.containsMatchIn(textIn("note")) }
            until("the other keyboard is back") { current() == other }
        } finally {
            app.prefs.stopAtPause = true
        }
    }

    @Test fun backByItselfWhenAsked() {
        val other = shell("ime list -s").lines().first { it != Phone.keyboard }
        shell("ime set $other")
        shell("ime set ${Phone.keyboard}")
        app.prefs.goBack = true
        try {
            openPad()
            tap("note")
            hold(spoken)
            until("the sentence arrives") { sentence.containsMatchIn(textIn("note")) }
            until("the other keyboard is back") { shell("settings get secure default_input_method") == other }
        } finally {
            app.prefs.goBack = false
        }
    }

    @Test fun undoTakesTheTextBack() {
        hold(spoken)
        until("the sentence arrives") { textIn("note").isNotEmpty() }
        key("action").click()
        until("it is gone again") { textIn("note").isEmpty() }
    }

    @Test fun cancelAndThinkAgain() {
        hold(60)
        until("it listens on") { findKey("cancel") != null }
        until("all is said") { Tape.last!!.played }
        key("cancel").click()
        says("Cancelled")
        assertEquals("", textIn("note"))
        assertEquals(0, history().size)
        key("action").click() // Undo
        until("the sentence arrives after all") { sentence.containsMatchIn(textIn("note")) }
    }

    @Test fun passwordsAreNeverListenedTo() {
        val before = Tape.opened.get()
        for (secret in listOf("secret", "pin")) {
            tap(secret)
            says("password")
            hold(500)
            hold(50)
            SystemClock.sleep(300)
        }
        assertEquals("the microphone was never opened", before, Tape.opened.get())
        assertEquals(0, history().size)
    }

    @Test fun movingToAPasswordEndsTheDictation() {
        hold(60)
        until("it listens on") { findKey("stop") != null }
        until("all is said") { Tape.last!!.played }
        Phone.field("secret").click()
        until("the microphone is off") { Tape.open.get() == 0 }
        until("it is kept in the history") { history().size == 1 }
        assertEquals("", textIn("secret"))
        tap("note")
        says("still here")
        key("action").click()
        until("it can be put in later") { sentence.containsMatchIn(textIn("note")) }
    }

    @Test fun closingTheKeyboardTurnsTheMicrophoneOff() {
        hold(60)
        until("it listens on") { findKey("stop") != null }
        until("all is said") { Tape.last!!.played }
        device.pressBack()
        until("the microphone is off", 3) { Tape.open.get() == 0 }
        until("nothing is lost") { history().size == 1 }
    }

    @Test fun theScreenGoingDarkTurnsTheMicrophoneOff() {
        hold(60)
        until("it listens on") { findKey("stop") != null }
        until("all is said") { Tape.last!!.played }
        device.sleep()
        try {
            until("the microphone is off", 3) { Tape.open.get() == 0 }
            until("nothing is lost") { history().size == 1 }
        } finally {
            device.wakeUp()
            shell("wm dismiss-keyguard")
        }
    }

    @Test fun changingKeyboardsMidSentenceLosesNothing() {
        hold(60)
        until("it listens on") { findKey("stop") != null }
        until("all is said") { Tape.last!!.played }
        val other = shell("ime list -s").lines().first { it != Phone.keyboard }
        shell("ime set $other")
        until("the microphone is off", 3) { Tape.open.get() == 0 }
        until("nothing is lost") { history().size == 1 }
        shell("ime set ${Phone.keyboard}")
    }

    @Test fun privateFieldsLeaveNoTrace() {
        tap("private")
        hold(spoken)
        until("the sentence arrives") { sentence.containsMatchIn(textIn("private")) }
        SystemClock.sleep(500)
        assertEquals(0, history().size)
        assertEquals(0, File(app.noBackupFilesDir, "sound").list().orEmpty().size)
    }

    @Test fun aFailureKeepsTheSoundUntilItWorks() {
        val encoder = app.models.part(Phone.small, "encoder")!!
        val away = File(encoder.path + ".away")
        app.recognizer.stop()
        assertTrue(encoder.renameTo(away))
        try {
            hold(spoken)
            says("damaged")
            says("are kept")
            until("the sound is kept") { history().size == 1 }
        } finally {
            assertTrue(away.renameTo(encoder))
        }
        val failed = history().single()
        assertNotEquals("", failed.failed)
        assertEquals(spoken / 1000.0, failed.seconds, 0.6)
        assertTrue("from the history", Typist(app).retry(failed.id))
        val saved = history().single()
        assertTrue(sentence.containsMatchIn(saved.text))
        assertEquals("", saved.failed)
        assertEquals(0, File(app.noBackupFilesDir, "sound").list().orEmpty().size)
    }

    @Test fun aFailureCanBeTriedAgainOnTheSpot() {
        val tokens = File(app.models.folder(Phone.small), "encoder.int8.onnx")
        val away = File(tokens.path + ".away")
        app.recognizer.stop()
        assertTrue(tokens.renameTo(away))
        try {
            hold(spoken)
            says("are kept")
        } finally {
            assertTrue(away.renameTo(tokens))
        }
        key("action").click()
        until("the sentence arrives") { sentence.containsMatchIn(textIn("note")) }
        until("only the good one stays") { history().singleOrNull()?.failed == "" }
    }

    @Test fun withoutAHistoryAFailureWaitsOnTheKeyboard() {
        app.prefs.history = false
        val encoder = app.models.part(Phone.small, "encoder")!!
        val away = File(encoder.path + ".away")
        app.recognizer.stop()
        assertTrue(encoder.renameTo(away))
        try {
            hold(spoken)
            says("damaged")
        } finally {
            assertTrue(away.renameTo(encoder))
        }
        SystemClock.sleep(8000) // longer than other notices stay
        assertEquals("nothing of it is on disk", 0, File(app.noBackupFilesDir, "sound").list().orEmpty().size)
        key("action").click()
        until("the sentence arrives") { sentence.containsMatchIn(textIn("note")) }
        assertEquals(0, history().size)
    }

    @Test fun theModelsProcessCanDie() {
        val first = app.recognizer.process
        assertNotEquals(Process.myPid(), first)
        Process.killProcess(first)
        hold(spoken)
        until("the sentence arrives") { sentence.containsMatchIn(textIn("note")) }
        assertNotEquals(first, app.recognizer.process)
        app.recognizer.stop()
        until("the memory is given back") { !File("/proc/${app.recognizer.process}").exists() || app.recognizer.process == 0 }
    }

    @Test fun aLongDictationIsHeardInParts() {
        val pause = ByteArray(32_000 * 7 / 10)
        val long = (1..12).map { Phone.speech + pause }.reduce(ByteArray::plus) // over a minute
        Tape.insert(long, speed = 6)
        hold(60)
        until("it listens on") { findKey("stop") != null }
        until("all is said", 60) { Tape.last!!.played }
        key("stop").click()
        until("everything arrives", 90) { textIn("note").isNotEmpty() }
        val times = Regex("(?i)report").findAll(textIn("note")).count()
        assertEquals("the sentence is there twelve times: ${textIn("note")}", 12, times)
    }

    @Test fun theOtherKeys() {
        Tape.insert(ByteArray(0))
        shell("input text hello")
        until("hello") { textIn("note") == "hello" }
        key("space").click()
        until("a space") { textIn("note") == "hello " }
        key("enter").click()
        until("a new line") { textIn("note") == "hello \n" }
        repeat(3) { key("backspace").click() }
        until("three less") { textIn("note") == "hell" }
        key("backspace").click(1200)
        until("held down, it clears") { textIn("note") == "" }
        tap("search")
        shell("input text cats")
        key("enter").click()
        until("the field's own button") { textIn("search") == "searched for cats" }
    }

    @Test fun aSilentRoomTypesNothing() {
        Tape.insert(ByteArray(0))
        hold(1500)
        says("muted")
        assertEquals("", textIn("note"))
        assertEquals(0, history().size)
    }

    /** An emulator without sound hears only zeros. What matters is that the keyboard may record at all, and stops. */
    @Test fun theRealMicrophoneWorksFromTheKeyboard() {
        Microphone.open = { CountedMicrophone(Microphone()).also { Tape.open.incrementAndGet() } }
        hold(2000)
        until("it heard something, if only silence") { findKey("says")?.text.orEmpty().contains(Regex("muted|catch|Couldn't")) }
        assertTrue("it recorded all along", heardMs > 1500)
        until("the microphone is off") { Tape.open.get() == 0 }
    }

    private var heardMs = 0
    private inner class CountedMicrophone(private val real: Microphone) : AudioSource by real {
        override fun read() = real.read()?.also { heardMs += 20 }
        override fun close() {
            real.close()
            Tape.open.decrementAndGet()
        }
    }

    @Test fun backToThePreviousKeyboard() {
        val other = shell("ime list -s").lines().first { it != Phone.keyboard }
        shell("ime set $other")
        shell("ime set ${Phone.keyboard}")
        openPad()
        tap("note")
        key("other").click()
        until("the other keyboard is back") { shell("settings get secure default_input_method") == other }
        until("ours is gone") { findKey("talk") == null }
    }

    @Test fun emojiAreOneLetter() {
        assertEquals("ab", "ab👨‍👩‍👧‍👦".let { it.substring(0, Keyboard.cutBefore(it, false)) })
        assertEquals("a", "ab".let { it.substring(0, Keyboard.cutBefore(it, false)) })
        assertEquals("", "👍🏽".let { it.substring(0, Keyboard.cutBefore(it, false)) })
        assertEquals("one ", "one two".let { it.substring(0, Keyboard.cutBefore(it, true)) })
        assertEquals("one ", "one two  ".let { it.substring(0, Keyboard.cutBefore(it, true)) })
        assertEquals("", "one".let { it.substring(0, Keyboard.cutBefore(it, true)) })
        assertFalse(KeyEvent.isModifierKey(KeyEvent.KEYCODE_DEL))
    }
}
