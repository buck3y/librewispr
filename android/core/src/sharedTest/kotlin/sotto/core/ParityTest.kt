package sotto.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.MessageDigest
import java.util.Locale

/** The desktop app's own answers, written down by tools/parity.py. This code has to give the same ones. */
class ParityTest {
    private val rows: Map<String, List<List<String>>> = ParityTest::class.java.getResourceAsStream("/sotto/parity.tsv")!!.bufferedReader().readLines()
        .map { line -> line.split("\t").map(::plain) }.groupBy({ it[0] }, { it.drop(1) })

    private fun plain(cell: String): String {
        val out = StringBuilder()
        var i = 0
        while (i < cell.length) {
            if (cell[i] == '\\') out.append(when (cell[++i]) { 'n' -> '\n'; 't' -> '\t'; else -> '\\' }) else out.append(cell[i])
            i++
        }
        return out.toString()
    }

    private fun each(kind: String, atLeast: Int, check: (List<String>) -> Unit) {
        val some = rows.getValue(kind)
        assertTrue(some.size >= atLeast)
        some.forEach(check)
    }

    private fun digest(lines: List<String>) = MessageDigest.getInstance("SHA-256").digest(lines.joinToString("\n").toByteArray()).joinToString("") { "%02x".format(it) }

    private val names = "Ghosty ghostty Quen qwen cloudflare Jellyfin jelly fin lama swap Kubernetes anushka tailscale tail scale cloud code gooey parakeet silver bullet Zorblax Mikkelsen".split(" ")
    private val everyday = Common.rank.entries.sortedBy { it.value }.map { it.key }

    @Test fun cleanUp() = each("clean", 300) { (said, want) -> assertEquals(want, quickClean(said)) }

    @Test fun dictionary() {
        val p = Personal(
            listOf(
                Term("llama-swap", uses = 6), Term("Ghostty", uses = 9), Term("Qwen", uses = 12), Term("SilverBullet", uses = 4),
                Term("Cloudflare", listOf("cloud flair", "club flare"), uses = 8), Term("Jellyfin", uses = 5),
                Term("Claude Code", uses = 20, near = mapOf("ask" to 6, "terminal" to 4, "refactor" to 3, "tell" to 4)), Term("Kubernetes", uses = 2),
                Term("Anoushka", uses = 3), Term("Parakeet", uses = 3), Term("Tailscale", uses = 3, trusted = false), Term("GUI", uses = 1), Term("Siobhán", uses = 2),
            ),
            mapOf("gooey" to "GUI" to 2, "lama swap" to "llama-swap" to -2, "chevron" to "Siobhán" to 1),
        )
        each("fix", 300) { (said, want, wantHints) ->
            val (got, hints) = p.fix(said)
            assertEquals(want, got)
            assertEquals(wantHints, hints.joinToString("|") { "%s=%s=%.2f".format(Locale.ROOT, it.heard, it.word, it.sure) })
        }
    }

    @Test fun learning() {
        each("unusual", 300) { (said, want) -> assertEquals(want, unusual(said).joinToString("|")) }
        each("corrections", 10) { (before, after, want) -> assertEquals(want, corrections(before, after).joinToString("|") { "${it.first}=${it.second}" }) }
    }

    @Test fun howWordsSound() {
        each("sound", 10) { (word, want) -> assertEquals(want, sound(word)) }
        assertEquals(30_000, everyday.size)
        each("all-sounds", 1) { (want) -> assertEquals(want, digest(everyday.map(::sound))) }
        each("all-everyday", 1) { (want) -> assertEquals(want, digest(everyday.map { "%.6f".format(Locale.ROOT, everydayness(it)) })) }
        val pairs = everyday.indices.step(3).map { everyday[it] to everyday[(it * 7919 + 13) % everyday.size] } + names.flatMap { a -> names.map { b -> a to b } }
        each("all-alike", 1) { (want) -> assertEquals(want, digest(pairs.map { (a, b) -> "%.6f".format(Locale.ROOT, alike(sound(a), sound(b))) })) }
    }

    @Test fun cutting() {
        val speech = pcmOf(testData("speech.wav"))!!.let { it.copyOf(it.size / 1280 * 1280) }
        each("split", 1) { (gaps, want) ->
            val long = gaps.split(",").map { speech + ByteArray(32 * it.toInt()) }.reduce(ByteArray::plus)
            assertEquals(want, split(long).joinToString(",") { it.size.toString() })
        }
        val levels = ArrayList<FloatArray>()
        val l = Listener({}, { levels += it })
        for (at in speech.indices step CHUNK) l.feed(speech.copyOfRange(at, at + CHUNK))
        each("levels", 10) { (at, want) ->
            want.split(",").map(String::toFloat).forEachIndexed { band, v -> assertEquals("band $band at $at", v, levels[at.toInt()][band], 0.0002f) }
        }
        each("pause", 10) { (s, want) -> assertEquals(if (want == "inf") Double.POSITIVE_INFINITY else want.toDouble(), Listener.pauseNeeded(s.toDouble()), 0.0) }
    }

    @Test fun models() {
        val theirs = rows.getValue("model").groupBy { it[0] }
        for (m in Models.all) {
            val pieces = m.files + listOfNotNull(m.archive)
            assertEquals(theirs.getValue(m.id).map { it.drop(1) }, pieces.map { listOf(m.folder, m.mb.toString(), it.url, it.sha256) })
        }
    }
}
