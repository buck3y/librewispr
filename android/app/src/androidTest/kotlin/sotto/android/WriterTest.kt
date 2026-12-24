package sotto.android

import android.os.Process
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import sotto.android.Phone.app
import sotto.android.Phone.hold
import sotto.android.Phone.textIn
import sotto.android.Phone.until
import sotto.core.Finisher
import sotto.core.Models
import sotto.core.Personal
import sotto.core.Question
import sotto.core.Term

/** The clean-up model on the phone. Downloads half a gigabyte, so it only runs when asked: tools/phone.sh writer. */
@RunWith(AndroidJUnit4::class)
class WriterTest {
    @Before fun before() {
        Phone.setUp()
        app.prefs.writer = true
        if (!app.writer.installed) app.models.download(Models.writer, { _, _ -> })
        Tape.insert()
    }

    @After fun after() {
        Microphone.open = ::Microphone
        until("nothing is left over") { Phone.onMain { app.dictation.mode != Dictation.Mode.PROCESSING } }
    }

    private fun pad() {
        Phone.openPad()
        Phone.tap("note")
        until("both models are ready", 60) { app.recognizer.process != 0 && app.writer.awake }
    }

    /** "Um, can you send me the report by Friday? No wait, Thursday end of day." */
    @Test fun correctionsAreTakenIn() {
        pad()
        repeat(2) { round -> // the second time, the model is there already
            hold(Phone.speech.size / 32L)
            until("the sentence arrives") { Regex("Thursday").findAll(textIn("note")).count() > round }
            SystemClock.sleep(300)
            val entry = app.background.submit<Entry> { app.store.history().first() }.get()
            Phone.report("text" to entry.text, "heard" to entry.raw, "ms from release to text" to entry.waitedMs, "the engine" to app.writer.stats())
            assertTrue(entry.text, Regex("^Can you send me the report by Thursday,? end of day\\?$").matches(entry.text))
        }
        Phone.report("MB of memory, the clean-up model" to Phone.memory(app.writer.process), "MB of memory, the speech model" to Phone.memory(app.recognizer.process))
    }

    @Test fun whenTheModelDiesTheTextStillArrives() {
        pad()
        Tape.insert()
        val died = Thread {
            until("the clean-up model is there", 30) { app.writer.process != 0 }
            val first = app.writer.process
            while (Phone.onMain { app.dictation.mode } != Dictation.Mode.IDLE && app.writer.process == first) {
                Process.killProcess(first)
                SystemClock.sleep(20)
            }
        }.apply { start() }
        hold(Phone.speech.size / 32L)
        until("the sentence arrives") { "Friday" in textIn("note") || "Thursday" in textIn("note") }
        died.join()
        assertNotEquals(0, app.recognizer.process)
    }

    @Test fun itStopsWhenItsTimeIsUp() {
        val q = Question.about("so um " + "this is a rather long sentence that goes on and on without saying much at all and then it does it again ".repeat(8), Personal(), emptyList(), emptyList())
        val short = Question.about("um hello there how are you no wait how is everybody", Personal(), emptyList(), emptyList())
        val before = app.writer.write(short, 60_000)!!
        assertTrue(app.writer.write(q, 60_000)!!.isNotEmpty())
        val from = SystemClock.uptimeMillis()
        assertNull(app.writer.write(q, 400))
        val took = SystemClock.uptimeMillis() - from
        assertTrue("$took ms", took < 1500)
        assertEquals("being stopped changes nothing for the next one", before, app.writer.write(short, 60_000))
    }

    /** The 30 cases of evals/cleanup.py. */
    @Test fun theDesktopAppsCases() {
        val rows = WriterTest::class.java.getResourceAsStream("/sotto/parity.tsv")!!.bufferedReader().readLines().map { line -> line.split("\t").map { it.replace("\\\\", "\\") } }
        val me = Personal(rows.first { it[0] == "mine" }[1].split("|").map { Term(it, uses = 3) })
        val cases = rows.filter { it[0] == "eval" }
        app.writer.warm(Question.instructions(me))
        var right = 0
        val times = ArrayList<Long>()
        for (case in cases) {
            val (name, category, style, said) = case.drop(1)
            fun all(json: String) = JSONArray(json).let { list -> (0 until list.length()).map { Regex(list.getString(it)) } }
            val from = SystemClock.uptimeMillis()
            val got = Finisher(me, category = category, style = style) { app.writer.write(it, 60_000) }.finish(said)
            times += SystemClock.uptimeMillis() - from
            val wrong = all(case[5]).filterNot { it.containsMatchIn(got.text) }.map { "missing $it" } + all(case[6]).filter { it.containsMatchIn(got.text) }.map { "has $it" } +
                if (got.byModel) emptyList() else listOf("rules only")
            if (wrong.isEmpty()) right++ else Phone.report("wrong, $name" to "${got.text} $wrong")
        }
        times.sort()
        Phone.report("cases right" to "$right of ${cases.size}", "ms, median" to times[times.size / 2], "ms, slowest" to times.last(), "within 3 s" to times.count { it <= 3000 }, "threads" to fastCores())
        assertEquals(30, cases.size)
        assertTrue("$right right", right >= 26)
    }
}
