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
            if (cell[i] == '\\') out.append(when (cell[++i]) { 'n' -> '\n'; 't' -> '\t'; 'r' -> '\r'; '0' -> '\u0000'; else -> '\\' }) else out.append(cell[i])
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

    @Test fun dictionary() {
        each("fix", 300) { (said, want, wantHints) ->
            val (got, hints) = person.fix(said)
            assertEquals(want, got)
            assertEquals(wantHints, hints.joinToString("|") { "%s=%s=%.2f".format(Locale.ROOT, it.heard, it.word, it.sure) })
        }
        each("relevant", 3) { (said, few, all) -> assertEquals(few to all, person.relevant(said, 6).joinToString("|") to person.relevant(said).joinToString("|")) }
    }

    private val person = Personal(
        listOf(
            Term("llama-swap", uses = 6), Term("Ghostty", uses = 9), Term("Qwen", uses = 12), Term("SilverBullet", uses = 4),
                Term("Cloudflare", listOf("cloud flair", "club flare"), uses = 8), Term("Jellyfin", uses = 5),
                Term("Claude Code", uses = 20, near = mapOf("ask" to 6, "terminal" to 4, "refactor" to 3, "tell" to 4)), Term("Kubernetes", uses = 2),
                Term("Anoushka", uses = 3), Term("Parakeet", uses = 3), Term("Tailscale", uses = 3, trusted = false), Term("GUI", uses = 1), Term("Siobhán", uses = 2),
            ),
            mapOf("gooey" to "GUI" to 2, "lama swap" to "llama-swap" to -2, "chevron" to "Siobhán" to 1),
        )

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
        assertTrue(rows.getValue("writer").contains(Models.writer.let { listOf(it.id, it.mb.toString(), it.files.single().url, it.files.single().sha256) }))
    }

    // --- finished text ------------------------------------------------------------------------------------------------------

    /** Every wrong answer at once, because one rule can break many. */
    private fun all(kind: String, atLeast: Int, column: Int = -1, answer: (List<String>) -> String) {
        val every = rows.getValue(kind)
        assertTrue(every.size >= atLeast)
        val some = every.filterIndexed { i, _ -> i < 900 || i % ONE_IN == 0 } // the first ones are those from the desktop app's tests
        fun want(row: List<String>) = (if (column < 0) row.last() else row[column]).let { if (column in 1..9 && it == "=") row[0] else it }
        val wrong = some.filter { answer(it) != want(it) }
        assertTrue(
            "$kind $column: ${wrong.size} of ${some.size} differ\n" + wrong.take(12).joinToString("\n") { "${it[0]}\n  want ${want(it)}\n  got  ${answer(it)}" }, wrong.isEmpty(),
        )
    }

    /** Every sentence in the desktop app's tests, above all those that must stay as they are, and two thousand made of the words that rules look for. */
    private fun rule(column: Int, answer: (String) -> String) = all("rules", 3500, column) { answer(it[0]) }

    private fun list(cell: String) = cell.split("|").filter(String::isNotEmpty)
    private fun yes(it: Boolean) = if (it) "True" else "False"

    @Test fun numbersAsFigures() {
        rule(1) { writeNumbers(it) }
        all("number", 2500) { (said, keep) -> writeNumbers(said, list(keep)) }
    }

    @Test fun cleanUp() = rule(2, ::quickClean)

    @Test fun fillers() {
        rule(3) { dropFillers(it) }
        rule(4) { dropFillers(it, start = false) }
        rule(5, ::dropOpener)
    }

    @Test fun fileNames() = rule(6, ::spelled)

    @Test fun toolNames() = rule(7) { writeToolNames(it, listOf("Deep Seek", "Qwen")) }

    private val mine = listOf(
        "my calendar link" to "https://cal.example/me", "sign off" to "Best,\nSam $1 \\ (she)", "my link" to "x", "..." to "never", "calendar" to "KAL", "e-mail" to "sam@example.com",
    ).map { (a, b) -> Snippet(a, b) }

    @Test fun snippets() = all("snippets", 10) { (said) -> expandSnippets(said, mine) }

    @Test fun allTheRulesTogether() {
        rule(8) { Finisher(person, mine).finish(it).text }
        rule(9) { Finisher(person, mine, tools = true).finish(it).text }
    }

    @Test fun partsOfALongDictation() {
        rule(10) { yes(needsModel(it)) }
        rule(11) { yes(dependsOnPrevious(it)) }
        all("depends", 10) { (said) -> yes(dependsOnPrevious(said)) }
        all("blocks", 5) { (said) -> blocks(said).joinToString("|") }
        all("join", 5) { (parts) -> join(parts.split("|")) }
    }

    @Test fun whatTheModelIsAsked() = each("request", 6) { row ->
        val (raw, words, hints, category, style) = row
        val asked = cleanUpRequest(raw, list(words), list(hints).map { Hint("?", it, 0.5) }, category, style)
        assertEquals(row.drop(5), asked.map { it.content })
        assertEquals(listOf("system", "user"), asked.map { it.role })
    }

    @Test fun whatTheModelMayAnswer() {
        all("plausible", 200) { (raw, clean) -> yes(plausible(raw, clean, listOf("Cloudflare"))) }
        all("lost", 200) { (raw, clean) -> lost(raw, clean).joinToString("|") }
        all("invented", 400) { (raw, clean) -> invented(raw, clean).joinToString("|") }
        all("tidy", 30) { (answer, style) -> tidyAnswer(answer, style) }
    }

    @Test fun wordsFromElsewhere() {
        fun quoted(s: String) = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\t", "\\t") + "\""
        fun json(pairs: List<Pair<String, String>>) = pairs.joinToString(", ", "[", "]") { (a, b) -> "[${quoted(a)}, ${quoted(b)}]" }
        each("bring", 20) { (list, words, snippets, says) ->
            val got = bring(list)
            assertEquals(list, words, json(got.words))
            assertEquals(list, snippets, json(got.snippets.map { it.trigger to it.text }))
            assertEquals(says, got.toString())
        }
        val words = listOf("Kubernetes" to "cooper netties, cuban eighties", "Priya" to "")
        val snippets = listOf(Snippet("sign off", "Best,\nSam \"the man\""), Snippet("btw", "by the way"))
        each("take", 1) { (want) -> assertEquals(want, take(words, snippets)) }
        assertEquals(words, bring(take(words, snippets)).words)
    }
}
