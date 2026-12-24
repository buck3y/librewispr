package sotto.android

import android.content.pm.PackageManager
import android.graphics.BitmapFactory
import android.graphics.Color
import android.os.Build
import android.os.SystemClock
import android.util.Base64
import android.util.Size
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.Until
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import sotto.android.Phone.app
import sotto.android.Phone.device
import sotto.android.Phone.hold
import sotto.android.Phone.picture
import sotto.android.Phone.press
import sotto.android.Phone.seen
import sotto.android.Phone.shell
import sotto.android.Phone.textIn
import sotto.android.Phone.until
import sotto.core.sync.Json
import sotto.core.sync.asObject
import sotto.core.sync.list
import sotto.core.sync.obj
import sotto.core.sync.text
import java.io.File
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder
import java.util.regex.Pattern

/** Syncing with a real Sotto and a real server on the computer next to it: tools/desktop_for_phone.py, which `tools/phone.sh devices` starts. */
@RunWith(AndroidJUnit4::class)
class DevicesTest {
    private val door = InstrumentationRegistry.getArguments().getString("laptop").orEmpty()

    /** Something that a person does on the laptop, or sees there. */
    private fun laptop(path: String, vararg query: Pair<String, String>): Any? {
        val c = URI("$door/$path" + query.joinToString("&", "?") { (k, v) -> "$k=${URLEncoder.encode(v, "UTF-8")}" }).toURL().openConnection() as HttpURLConnection
        c.readTimeout = 60_000
        val ok = c.responseCode == 200
        val said = (if (ok) c.inputStream else c.errorStream).bufferedReader().readText()
        check(ok) { said }
        return Json.read(said)
    }
    private fun onLaptop() = asObject(laptop("do", "what" to "all"))
    private fun laptopKnows() = asObject(laptop("state")).list("devices").map { asObject(it).text("name") }
    private fun shown(words: String, seconds: Int = 25) = device.wait(Until.findObject(By.text(Pattern.compile(words))), seconds * 1000L) ?: seen(words)

    @Before fun before() {
        assumeTrue("tools/phone.sh devices starts the other half of this", door.isNotEmpty())
        Phone.setUp()
        shell("settings put global device_name Phone")
        app.prefs.syncOnWifi = false
        app.background.submit {
            app.store.words().forEach(app.store::deleteWord)
            app.store.snippets().forEach { app.store.deleteSnippet(it.id) }
        }.get()
        Tape.insert()
    }

    @After fun after() {
        if (door.isNotEmpty()) laptop("server", "do" to "start") // a test may have ended while it was away
        if (app.devices.state.on || app.devices.state.stage != Devices.Stage.NONE) Phone.onMain { app.devices.stop() }
        Microphone.open = ::Microphone
        dark(false)
    }

    private fun dark(on: Boolean) {
        if (Build.VERSION.SDK_INT >= 29) shell("cmd uimode night ${if (on) "yes" else "no"}") else app.prefs.theme = if (on) "dark" else "light"
        SystemClock.sleep(500)
    }

    private fun openDevices() {
        Phone.openApp()
        press("Settings")
        Phone.scrollTo("Connect|Open").click()
    }

    /** As a person does it: paste the link, compare the numbers, and say yes twice. */
    private fun join(typed: Boolean = false) {
        val shows = asObject(laptop("connect", *(if (typed) arrayOf("typed" to "1") else emptyArray())))
        shown("Join my other devices")
        if (device.findObject(By.text("Type it instead")) != null) press("Type it instead")
        fun fields() = device.findObjects(By.clazz("android.widget.EditText"))
        until("there is a field for the link, the code and the name") { fields().size == 3 }
        fun fill(n: Int, text: String) {
            fields().sortedBy { it.visibleBounds.top }[n].text = text
        }
        fill(0, if (typed) shows.text("address") else shows.text("link"))
        if (typed) fill(1, shows.text("code").lowercase())
        Phone.hideAnyKeyboard()
        press("Join")
        if (Build.VERSION.SDK_INT >= 37 && !app.devices.mayReachHome()) {
            shown("Allow it", 40).click() // Android's own question
            picture("devices-home-network")
            (device.wait(Until.findObject(By.res(Pattern.compile(".*permission_allow_button"))), 10_000) ?: error("Android doesn't ask")).click()
        }
        val here = shown("\\d{3} \\d{3}").text
        until("both show the same number") { asObject(laptop("state")).text("number") == here }
        assertEquals("nobody is in yet", listOf("Laptop"), laptopKnows())
    }

    @Test fun aPhoneAndALaptop() {
        app.background.submit {
            app.store.addWord("Phoneword", "phone word")
            app.store.saveSnippet("sig", "From the phone")
        }.get()
        laptop("do", "what" to "word", "word" to "Laptopword", "sounds" to "lap top word")
        laptop("do", "what" to "snippet", "trigger" to "sig", "text" to "From the laptop")
        openDevices()
        shown("Join my other devices")
        picture("light-devices-off")

        val before = app.store.totals().words

        // --- joining
        join()
        picture("light-devices-number")
        press("Yes, the same")
        shown("Now say yes on the other device")
        laptop("yes")
        until("the phone is in", 30) { app.devices.state.on && app.devices.state.last > 0 }
        assertEquals(listOf("Laptop", app.devices.ownName), laptopKnows())
        until("words go both ways", 20) {
            laptop("now")
            app.store.words().map { it.word } == listOf("Laptopword", "Phoneword") && onLaptop().obj("words").keys == setOf("Laptopword", "Phoneword")
        }
        assertEquals("both snippets are kept", mapOf("sig" to "From the laptop", "sig (${app.devices.ownName})" to "From the phone"), app.store.snippets().associate { it.trigger to it.text })
        assertEquals("it corrects here what the laptop knows", "ask Laptopword", app.store.personal().fix("ask lap top word").first)
        val kept = File(app.noBackupFilesDir, "devices").readBytes()
        assertFalse("the keys aren't readable", String(kept, Charsets.ISO_8859_1).let { "sign" in it || "keys" in it || "server" in it })
        assertEquals("one job an hour, and nothing else", listOf(Devices.JOB to 3_600_000L), app.getSystemService(android.app.job.JobScheduler::class.java).allPendingJobs.map { it.id to it.intervalMillis })

        // --- history, both ways
        shown("OK").click() // the snippet that is there twice
        shown("History").click()
        until("it's on") { app.devices.state.history }
        laptop("switch", "group" to "history", "on" to "1")
        Phone.openPad()
        Phone.tap("note")
        hold(Phone.speech.size / 32L)
        until("the sentence arrives") { "Friday" in textIn("note") }
        val here = textIn("note")
        until("what was said here is on the laptop, with this phone's name, a few seconds later", 25) {
            laptop("now")
            onLaptop().list("history") == listOf(listOf(here, app.devices.ownName))
        }
        laptop("do", "what" to "say", "text" to "Ask Priyanka whether the plywood came")
        Phone.openApp()
        press("Home")
        shown("Ask Priyanka whether the plywood came")
        shown(".*, Laptop")
        picture("light-home-both")
        assertEquals("counts belong to where one spoke", here.split(" ").size, app.store.totals().words - before)

        // --- both at once, while the server is away
        laptop("server", "do" to "stop")
        app.background.submit { app.store.saveSnippet("sig", "Changed on the phone") }.get()
        openDevices()
        press("Sync now")
        shown("Can't reach the server")
        picture("light-devices-offline")
        laptop("server", "do" to "start")
        laptop("do", "what" to "snippet", "trigger" to "sig", "text" to "Changed on the laptop")
        press("Sync now")
        until("both are there") { app.store.snippets().map { it.text }.containsAll(listOf("Changed on the phone", "Changed on the laptop")) }
        laptop("now")
        assertEquals(app.store.snippets().associate { it.trigger to it.text }, onLaptop().obj("snippets"))

        // --- a flipped bit, and an old copy
        laptop("server", "do" to "backup")
        laptop("do", "what" to "word", "word" to "Afterwards")
        laptop("server", "do" to "flip")
        press("Sync now")
        shown("1 thing on the server was damaged.*")
        assertFalse(app.store.words().any { it.word == "Afterwards" })
        app.background.submit { app.store.addWord("Zanzibar") }.get()
        until("it is sent", 20) { !busy() && app.devices.state.last > 0 && asObject(laptop("now")).let { onLaptop().obj("words").containsKey("Zanzibar") } }
        laptop("server", "do" to "restore")
        press("Sync now")
        shown("The server went back to an older state.*")
        picture("light-devices-restored")
        laptop("now")
        press("Sync now")
        until("nothing is lost", 30) {
            !busy() && app.store.words().map { it.word }.toSet() == onLaptop().obj("words").keys && app.store.words().size == 4
        }
        val held = String(Base64.decode(asObject(laptop("server", "do" to "read")).text("held"), Base64.DEFAULT), Charsets.ISO_8859_1)
        for (word in listOf("Zanzibar", "Friday", "Priyanka", "Changed on", app.devices.ownName)) assertFalse(word, word in held)

        // --- recordings to read, and pictures in the dark
        dark(true)
        noticed()
        shown("Recordings").click()
        laptop("switch", "group" to "recordings", "on" to "1")
        until("it's on") { app.devices.state.recordings }
        picture("dark-devices-on")
        laptop(
            "do", "what" to "note", "title" to "Budget for the workshop", "private" to "1",
            "said" to """[["s1", "Can you send the budget to everybody by Thursday? The plywood alone was four hundred."], ["s2", "Yes, I will do that first thing in the morning. And I'll ask about the hinges."], ["s1", "Great."]]""",
            "written" to "They went through what the workshop costs.\n\n**To do**\n\n- [ ] Speaker 2: send the budget by Thursday\n\n### What it costs (0:00)\n\n- Plywood: **${'$'}400**\n- Hinges: still open <br>",
        )
        Phone.openApp()
        press("Home")
        shown("Good (morning|afternoon|evening)")
        picture("dark-home-both")
        dark(false)
        press("Recordings")
        shown("Budget for the workshop", 70).click() // it looks once a minute
        shown("What it costs.*")
        seen("Private")
        picture("light-recording-notes")
        press("Transcript")
        shown("Yes, I will do that first thing.*")
        seen("Speaker 2")
        picture("light-recording-transcript")
        press("All recordings")
        press("Dictations")

        // --- being removed
        laptop("remove", "name" to app.devices.ownName)
        openDevices()
        press("Sync now")
        shown("The server says that this phone was removed from your devices")
        picture("light-devices-removed")
        assertEquals("nothing is deleted on the server's word alone", 4, app.store.words().size)
        press("Take away")
        until("it's out") { !app.devices.state.on && !busy() }
        assertFalse(app.devices.state.on || File(app.noBackupFilesDir, "devices").exists())
        assertEquals(setOf("Phoneword", "Zanzibar"), app.store.words().map { it.word }.toSet())
        assertEquals(listOf(here), app.store.history().map { it.text })
        assertTrue(app.getSystemService(android.app.job.JobScheduler::class.java).allPendingJobs.isEmpty())

        // --- back in with a code, and leaving
        join(typed = true)
        press("Yes, the same")
        laptop("yes")
        until("the phone is in", 30) { app.devices.state.on && app.devices.state.last > 0 }
        until("everything is back", 20) { app.store.words().size == 4 }
        shown("More").click()
        Phone.scrollDown()
        picture("light-devices-more")
        shown("Stop").click()
        shown("Really stop").click()
        until("it's out", 30) { !app.devices.state.on && !busy() }
        laptop("now")
        assertEquals(listOf("Laptop"), laptopKnows())
        assertEquals(setOf("Phoneword", "Zanzibar"), app.store.words().map { it.word }.toSet())
    }

    private fun busy() = app.devices.state.busy
    private fun noticed() {
        shown("OK").click()
        until("the notices are gone") { app.devices.state.notices.isEmpty() && !busy() }
    }

    @Test fun theCodeOnTheLaptopsScreen() {
        val shows = asObject(laptop("connect"))
        val png = Base64.decode(shows.text("qr"), Base64.DEFAULT)
        val picture = BitmapFactory.decodeByteArray(png, 0, png.size)
        val row = picture.width + 24 // cameras leave a gap after each line
        val bright = ByteArray(row * picture.height)
        for (y in 0 until picture.height) for (x in 0 until picture.width) bright[y * row + x] = Color.red(picture.getPixel(x, y)).toByte()
        assertEquals(shows.text("said"), ScanActivity.read(bright, row, Size(picture.width, picture.height)))
        assertEquals(null, ScanActivity.read(ByteArray(640 * 480), 640, Size(640, 480)))
        laptop("no")
    }

    @Test fun theScannerOpensAndCloses() {
        shell("pm grant ${app.packageName} android.permission.CAMERA")
        assumeTrue(app.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY))
        openDevices()
        press("Scan the code")
        shown("Scan the code")
        SystemClock.sleep(2500)
        picture("light-scan")
        press("Cancel")
        shown("Join my other devices")
    }

    @Test fun whatIsInTheVaultStaysInTheVault() {
        val file = File(app.noBackupFilesDir, "test-vault")
        val vault = KeyVault(file)
        val was = File(app.noBackupFilesDir, "devices").exists()
        assertFalse("the real one shares its key", was)
        try {
            assertEquals(null, vault.read())
            vault.write("a secret".toByteArray())
            vault.write("another secret".toByteArray())
            assertEquals("another secret", String(KeyVault(file).read()!!))
            assertFalse("secret" in String(file.readBytes(), Charsets.ISO_8859_1))
            file.writeBytes(file.readBytes().also { it[it.size - 1] = (it.last().toInt() xor 1).toByte() })
            assertThrows(Exception::class.java) { vault.read() }
        } finally {
            vault.delete()
        }
        assertFalse(file.exists())
    }
}
