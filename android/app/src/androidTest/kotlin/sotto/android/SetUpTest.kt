package sotto.android

import android.Manifest
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import org.junit.After
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import sotto.android.Phone.app
import sotto.android.Phone.picture
import sotto.android.Phone.press
import sotto.android.Phone.seen
import sotto.android.Phone.shell
import sotto.android.Phone.until
import java.util.regex.Pattern
import kotlin.math.abs

/**
 * The set-up as a new user goes through it, with the real download. Run it first, right after installing without any
 * permissions: tools/phone.sh does.
 */
@RunWith(AndroidJUnit4::class)
class SetUpTest {
    @After fun after() {
        Microphone.open = ::Microphone
    }

    @Test fun fromNothingToTheFirstWords() {
        Phone.awake()
        shell("ime disable ${Phone.keyboard}")
        app.models.remove(Phone.small)
        app.prefs.setUp = false
        Tape.insert()
        Phone.openApp()

        seen("Talk, and it types")
        picture("setup-1-microphone")
        press("Allow")
        until("Android lets us") { // its window takes no taps while it is still opening
            Phone.device.wait(Until.findObject(By.res(Pattern.compile(".*:id/permission_allow(_foreground_only)?_button"))), 2000)?.click()
            app.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        }
        press("Open keyboard settings")
        seen(app.appName)
        picture("setup-system-keyboards")
        val row = seen(app.appName).visibleCenter.y
        Phone.device.findObjects(By.checkable(true)).minBy { abs(it.visibleCenter.y - row) }.click()
        repeat(2) { if (Phone.find("OK", 3) != null) press("OK") } // a warning about keyboards, and one about restarts
        until("the keyboard is on") { shell("ime list -s").contains(Phone.keyboard) }
        Phone.openApp()

        seen("Get a speech model")
        picture("setup-3-model")
        if (Phone.find(Phone.small.label, 1) == null) press("Show the others") // a strong phone, or another language
        press("Download")
        fun coming() = (app.downloads.jobs[Phone.small.id]?.progress ?: 0f) > 0.05f
        until("it is on its way", 60, ::coming)
        // Not by pressing Pause: the tests see the screen once it stands still, and on Android 9 the download is over by then.
        Phone.onMain { app.downloads.pause(Phone.small) }
        assertFalse(app.models.installed(Phone.small))
        press("Carry on")
        val from = SystemClock.uptimeMillis()
        until("it goes on", 60, ::coming)
        picture("setup-3-downloading")
        until("the model is here", 240) { app.models.installed(Phone.small) }
        Phone.report("s to download and unpack the small model" to (SystemClock.uptimeMillis() - from) / 1000)

        seen("Try it")
        press("Choose ${app.appName}")
        // In the system's window. The app's own page has its name on it too.
        Phone.device.wait(Until.findObject(By.text(app.appName).pkg(Pattern.compile("android|com\\.android\\..*"))), 10_000).click()
        until("it is chosen") { shell("settings get secure default_input_method") == Phone.keyboard }
        press("Your words will appear here")
        until("the model is ready") { app.recognizer.process != 0 }
        picture("setup-4-try")
        Phone.hold(Phone.speech.size / 32L)
        seen("(?s).*report.*")
        picture("setup-4-words")
        Phone.device.pressBack()
        press("Done")
        seen("Good (morning|afternoon|evening)")
        assertTrue(app.prefs.setUp)
    }
}
