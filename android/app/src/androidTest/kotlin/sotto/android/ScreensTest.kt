package sotto.android

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import sotto.android.Phone.app
import sotto.android.Phone.hold
import sotto.android.Phone.key
import sotto.android.Phone.picture
import sotto.android.Phone.press
import sotto.android.Phone.seen
import sotto.android.Phone.shell
import sotto.android.Phone.tap
import sotto.android.Phone.until
import sotto.core.BYTES_PER_SECOND
import sotto.core.Models
import java.io.File

/** Every screen, in light and in dark. The pictures are for a person to look at. */
@RunWith(AndroidJUnit4::class)
class ScreensTest {
    @Before fun before() {
        Phone.setUp()
        Tape.insert()
        Writer.smallest = 0 // as on a phone with room for the clean-up model
        val s = app.store
        s.snippets().forEach { s.deleteSnippet(it.id) }
        s.saveSnippet("my calendar link", "https://cal.example.com/sam/30min")
        s.saveSnippet("sign off", "Best,\nSam")
        s.add("notes for the shed um we need two more sheets of plywood", "Notes for the shed. We need two more sheets of plywood and a better hinge for the side door.", 6.1, 640, keep = true)
        s.add("so i looked at the table saw", "So I looked at the table saw and the blade was completely dull. I ordered a new one, it should be here Friday.", 7.4, 710, keep = true)
        s.keepFailed(listOf(ByteArray(14 * BYTES_PER_SECOND)), null, "The phone is out of memory")
        s.add("um can you uh send me the draft by friday", "Can you send me the draft by Friday?", 3.2, 480, keep = true)
        s.addWord("SilverBullet")
        s.addWord("Cloudflare", "cloud flare, cloud flair")
        s.add("ask cloud code about it", "Ask cloud code about it", 2.0, 400, keep = true)
        s.fix(s.history().first().id, "Ask Claude Code about it", learn = true)
        while (s.words().none { it.word == "Anoushka" }) s.learnUse("Lunch with Anoushka on Tuesday")
    }

    @After fun after() {
        Microphone.open = ::Microphone
        shell("cmd uimode night no")
        Writer.smallest = 5_400_000_000L
        app.prefs.theme = "system"
    }

    @Test fun light() = all("light")

    @Test fun dark() = all("dark")

    private fun all(theme: String) {
        if (Build.VERSION.SDK_INT >= 29) shell("cmd uimode night " + if (theme == "dark") "yes" else "no")
        else app.prefs.theme = theme // Android 9 has no dark mode to follow
        pages(theme)
        keyboard(theme)
    }

    private fun pages(theme: String) {
        fun shot(name: String) = picture("$theme-$name")
        Phone.openApp()
        press("Home")
        seen("Good (morning|afternoon|evening)")
        shot("home")
        press("Can you send me the draft by Friday\\?")
        seen("Fix a word")
        shot("home-open")
        press("Fix a word")
        seen("Names and terms you put right.*")
        shot("fix")
        press("Cancel")
        press("Dictionary")
        seen("Anoushka")
        shot("dictionary")
        Phone.scrollDown()
        press("Bring a list")
        press("(?s)Priya.*")
        shot("bring")
        Phone.hideKeyboard()
        press("Cancel")
        press("Snippets")
        seen("my calendar link")
        shot("snippets")
        press("Models")
        seen("Ribbon 1")
        shot("models")
        Phone.scrollDown()
        seen("Text Edit 0.8B")
        shot("models-end")
        press("Settings")
        seen("Clean-up")
        shot("settings")
        Phone.scrollDown()
        seen("Licences")
        shot("settings-end")
        press("Licences")
        seen("sherpa-onnx")
        shot("licences")
        Phone.device.pressBack()
        press("Home")
        press("Settings")
        Phone.scrollTo("Choose").click()
        seen("Used in Slack.*")
        shot("style")
        Phone.device.pressBack()
        press("Home")
    }

    /** The second model is offered after the first, and can wait. */
    @Test fun setUpWithBothModels() {
        app.models.remove(Models.writer)
        app.prefs.setUp = false
        Phone.openApp()
        seen("Get finished text")
        picture("setup-4-finished-text")
        press("Skip this")
        seen("Your words will appear here")
        press("Done")
        seen("Good (morning|afternoon|evening)")
    }

    /** From another app: as text, and as a file. Nothing is added before the user says so. */
    @Test fun aSharedListOfWords() {
        fun share(fill: Intent.() -> Unit) = app.startActivity(Intent(Intent.ACTION_SEND).setClass(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).setType("text/csv").apply(fill))
        Phone.openApp()
        share { putExtra(Intent.EXTRA_TEXT, "Mikkelsen\nbtw -> by the way") }
        seen("Found 1 word and 1 snippet")
        assertEquals(0, app.store.words().count { it.word == "Mikkelsen" })
        press("Add them")
        until("they are there") { app.store.words().any { it.word == "Mikkelsen" } && app.store.snippets().any { it.trigger == "btw" } }
        val file = File(app.cacheDir, "list.csv").apply { writeText("phrase,replacement\nzor blacks,Zorblax\n") }
        share { putExtra(Intent.EXTRA_STREAM, Uri.fromFile(file)) }
        seen("Found 1 word")
        press("Cancel")
        assertEquals(0, app.store.words().count { it.word == "Zorblax" })
        file.delete()
    }

    private fun keyboard(theme: String) {
        fun shot(name: String) = picture("$theme-keyboard-$name")
        Phone.openPad()
        tap("note")
        until("the model is ready") { app.recognizer.process != 0 }
        shot("idle")
        val place = key("space").visibleBounds
        hold(1300) { shot("holding") }
        until("it is done") { Phone.onMain { app.dictation.mode } != Dictation.Mode.PROCESSING }
        hold(60)
        SystemClock.sleep(1600)
        shot("hands-free")
        key("cancel").click()
        SystemClock.sleep(400)
        shot("cancelled")
        Phone.openPad()
        tap("note")
        hold(Phone.speech.size / 32L)
        Phone.picture("$theme-keyboard-thinking", settle = 0)
        until("the sentence arrives") { Phone.textIn("note").contains("Friday") }
        shot("typed")
        assertEquals("the keys never moved", place, key("space").visibleBounds)
        tap("secret")
        shot("password")
        Phone.device.setOrientationLandscape()
        tap("search")
        SystemClock.sleep(1000)
        shot("sideways")
        Phone.device.setOrientationNatural()
        SystemClock.sleep(1000)
    }
}
