package sotto.android

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import sotto.core.BYTES_PER_SECOND
import java.io.File

/** History and dictionary, with the cases of tests/test_store.py that apply here. */
@RunWith(AndroidJUnit4::class)
class StoreTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val sounds = File(context.cacheDir, "test-sounds")
    private lateinit var store: Store

    @Before fun open() {
        sounds.deleteRecursively()
        store = Store(context, sounds, null)
    }

    @After fun close() = store.close()

    @Test fun historyCanBeSearchedAndDeleted() {
        store.add("um one", "One 100% sure", 2.0, 100, keep = true)
        store.add("two", "Two_things here", 3.0, 100, keep = true)
        store.add("three", "Not kept", 1.0, 100, keep = false)
        assertEquals(listOf("Two_things here", "One 100% sure"), store.history().map { it.text })
        assertEquals(1, store.history("100%").size)
        assertEquals(1, store.history("two_").size)
        assertEquals(0, store.history("0% x").size)
        assertEquals(0, store.history("\\").size)
        assertEquals(1, store.history("THINGS").size)
        store.forget(store.history("one").single().id)
        assertEquals(1, store.history().size)
        store.forget()
        assertEquals(0, store.history().size)
        assertEquals("totals outlive the history", 7, store.totals().words)
        assertEquals(70, store.totals().perMinute)
    }

    @Test fun theSoundOfAFailureIsKeptUntilItWorksOrIsDeleted() {
        val pcm = listOf(ByteArray(BYTES_PER_SECOND) { 1 }, ByteArray(BYTES_PER_SECOND) { 2 })
        val id = store.keepFailed(pcm, null, "It broke")
        val e = store.entry(id)!!
        assertEquals("It broke" to 2.0, e.failed to e.seconds)
        assertArrayEquals(pcm[0] + pcm[1], store.sound(e))
        store.recovered(id, "raw", "Text")
        assertEquals("Text" to "", store.entry(id)!!.let { it.text to it.failed })
        assertEquals(0, sounds.list()!!.size)
        store.forget(store.keepFailed(pcm, null, "Again"))
        assertEquals(0, sounds.list()!!.size)
        val live = store.live().apply { writeBytes(pcm[0] + pcm[1]) }
        store.keepFailed(pcm, live, "From the copy")
        assertFalse(live.exists())
        assertArrayEquals(pcm[0] + pcm[1], store.sound(store.history().first { it.failed == "From the copy" }))
    }

    @Test fun whatWasBeingSaidWhenThePhoneDiedIsThere() {
        sounds.mkdirs()
        File(sounds, "live-1000-1.pcm").writeBytes(ByteArray(BYTES_PER_SECOND * 3 + 1))
        File(sounds, "live-2000-1.pcm").writeBytes(ByteArray(100)) // too short to matter
        val now = store.live().apply { writeBytes(ByteArray(BYTES_PER_SECOND * 3)) }
        File(sounds, "orphan.pcm").writeBytes(ByteArray(5))
        store.recover("Stopped", keep = true)
        val e = store.history().single()
        assertEquals(1000L to "Stopped", e.at to e.failed)
        assertEquals(BYTES_PER_SECOND * 3, store.sound(e)!!.size)
        assertEquals(setOf(now.name, e.sound), sounds.list()!!.toSet())
    }

    @Test fun oldHistoryGoes() {
        store.add("a", "A", 1.0, 1, keep = true)
        store.prune(0)
        store.prune(7)
        assertEquals(1, store.history().size)
        store.prune(-1)
        assertEquals(1, store.history().size)
    }

    @Test fun snippetsAndListsFromElsewhere() {
        store.addWord("Kubernetes", "cooper netties")
        store.saveSnippet("sign off", "Best,\nSam")
        store.saveSnippet("btw", "by the by")
        assertEquals("1 word and 2 snippets", store.bring("heard,typed\ncuban eighties,kubernetes\nCooper Netties,Kubernetes\nbtw,by the way\nmy mail,sam@example.com\n").toString())
        assertEquals("cooper netties, cuban eighties", store.words().single().sounds)
        assertEquals("Kubernetes", store.words().single().word)
        assertEquals(listOf("btw" to "by the way", "my mail" to "sam@example.com", "sign off" to "Best,\nSam"), store.snippets().map { it.trigger to it.text })
        val mine = store.list()
        store.saveSnippet("by the way", "x", store.snippets().first().id)
        assertEquals(3, store.snippets().size)
        store.snippets().forEach { store.deleteSnippet(it.id) }
        store.words().forEach(store::deleteWord)
        store.bring(mine)
        assertEquals(3 to 1, store.snippets().size to store.words().size)
        assertEquals(0, store.bring("nothing usable is in this rather long sentence").words.size)
    }

    @Test fun aNewVersionIsNoticed() {
        fun release(tag: String, vararg files: String, more: String = "") =
            """{"tag_name":"$tag","html_url":"https://github.com/x/y/releases/tag/$tag","assets":[${files.joinToString(",") { """{"name":"$it"}""" }}]$more}"""
        val all = listOf(
            release("v0.9.0", "Sotto-0.9.0-setup.exe"), release("v0.8.0", "sotto-android-0.10.0.apk", "x.dmg"), release("v0.7.0", "sotto-android-0.9.1.apk"),
            release("v2.0.0", "sotto-android-2.0.0.apk", more = ""","prerelease":true"""),
        ).joinToString(",", "[", "]")
        assertEquals("0.10.0" to "https://github.com/x/y/releases/tag/v0.8.0", Updates.newest(all, "0.9.1")?.let { it.name to it.page })
        assertNull(Updates.newest(all, "0.10"))
        assertNull(Updates.newest("""{"message":"rate limit"}""", "0.1.0"))
        assertNull(Updates.newest("[{}]", "0.1.0"))
        assertFalse("off unless asked for", Prefs(context).updates)
    }

    @Test fun oneCorrectionIsEnough() {
        store.add("ask cloud code", "Ask cloud code to fix it", 1.0, 1, keep = true)
        assertEquals(listOf("Claude Code"), store.fix(store.history().single().id, "Ask Claude Code to fix it", learn = true))
        assertEquals("Ask Claude Code to fix it", store.history().single().text)
        assertEquals("fixed", store.words().single().source)
        assertEquals("then Claude Code said no", store.personal().fix("then cloud code said no").first)
        // Undoing ours teaches as well.
        store.add("x", "The Claude Code is up there", 1.0, 1, keep = true)
        store.fix(store.history("up there").single().id, "The cloud code is up there", learn = true)
        store.fix(store.history("up there").single().id, "The Claude Code is up there", learn = false)
        assertEquals(1, store.words().size)
    }

    @Test fun ordinaryChangesTeachNothing() {
        store.add("x", "Put it over their", 1.0, 1, keep = true)
        assertEquals(emptyList<String>(), store.fix(store.history().single().id, "Put it over there", learn = true))
        assertEquals(0, store.words().size)
    }

    @Test fun wordsUsedThreeTimesAreLearnedAndDeletedOnesStayAway() {
        repeat(2) { store.learnUse("I was at Zorblax today") }
        assertEquals(0, store.words().size)
        store.learnUse("Back to Zorblax we go")
        assertEquals("Zorblax" to "used", store.words().single().let { it.word to it.source })
        store.learnUse("Zorblax was closed")
        assertEquals(4, store.words().single().uses)
        store.deleteWord(store.words().single())
        repeat(4) { store.learnUse("I was at Zorblax today") }
        assertEquals(0, store.words().size)
        store.addWord(" Zorblax ", "zor blacks")
        assertEquals("at Zorblax now", store.personal().fix("at zor blacks now").first)
        assertNull(store.words().find { it.word != "Zorblax" })
        assertTrue(store.words().single().source == "you")
    }
}
