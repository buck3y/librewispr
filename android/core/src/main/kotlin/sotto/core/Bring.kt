package sotto.core

// Ported from sotto/bring.py: words and snippets from another dictation app, a spreadsheet, or typed by hand. And back out
// again, because they are the user's. Keep the two in step: tools/parity.py compares them.

private val ARROW = Regex("[ ]{0,9}(?:->|=>|\\u2192|\\u21d2|\t)[ ]{0,9}|[ ]{1,9}=[ ]{1,9}")
private val BULLET = Regex("^[\\s\\p{Z}]*(?:[-*\\u2022][\\s\\p{Z}]+|\\p{Nd}+[.)][\\s\\p{Z}]+)")
private val HEARD = setOf("heard", "misheard", "misheard as", "sounds", "sounds like", "from", "original", "phrase", "trigger", "shortcut", "say", "find", "incorrect")
private val TYPED = setOf("word", "words", "term", "replacement", "replace", "replace with", "to", "typed", "text", "snippet", "expansion", "correct", "value", "content", "dictionary")
private const val MOST = 5000 // lines; nobody has more words than this, but someone will choose the wrong file
private val NOT_WORDY = Regex("[^$W]")
internal val WORDY = Regex("[$W]")
private val DATE_OR_COUNT = Regex("(?:\\p{Nd}{1,4}|\\p{Nd}{4}-\\p{Nd}\\p{Nd}-\\p{Nd}\\p{Nd}[\\p{Nd}T:.Z +-]*|\\p{Nd}{1,2}[/.]\\p{Nd}{1,2}[/.]\\p{Nd}{2,4}[\\p{Nd}: APMapm]*)")
/** The headings that [take] uses. Nothing has to be guessed then. */
private val OURS = listOf("heard", "typed", "kind")
private val LINE_END = Regex("\r\n|[\n\r\\u000B\\u000C\\u001C-\\u001E\\u0085\\u2028\\u2029]")
private val BLANK = Regex("[\\s\\p{Z}]+")
private val QUOTE_OR_BLANK = Regex("[\"\\s\\p{Z}]")
private val QUOTED_ARROW = Regex("\"[\\s\\p{Z}]*(?:->|=>|\\u2192)[\\s\\p{Z}]*\"")

/** @property words the word, and what it is misheard as, comma separated */
class Found(val words: List<Pair<String, String>>, val snippets: List<Snippet>) {
    val any get() = words.isNotEmpty() || snippets.isNotEmpty()

    override fun toString() = listOf(words.size to "word", snippets.size to "snippet").filter { it.first > 0 }
        .joinToString(" and ") { (n, name) -> "$n $name" + if (n == 1) "" else "s" }.ifEmpty { "nothing" }
}

/** Could [b] be what [a] was misheard as? Then they belong together as a word and not as a snippet. */
private fun alikeInLetters(a: String, b: String): Boolean {
    val words = b.lowercase().split(BLANK).filter(String::isNotEmpty)
    if (words.size > 1 && a.lowercase() == words.joinToString("") { it.take(it.offsetByCodePoints(0, 1)) }) return false // "omw" is short for "on my way"
    val x = NOT_WORDY.replace(a, "").lowercase()
    val y = NOT_WORDY.replace(b, "").lowercase()
    if (x.isEmpty() || y.isEmpty()) return false
    return x == y || 2.0 * matches(x.toList(), y.toList()).sumOf { it.third } / (x.length + y.length) >= 0.55
}

/** A spreadsheet's rows, read the way Python's csv module does. */
internal fun csvRows(text: String, comma: Char = ','): List<List<String>> {
    val rows = ArrayList<List<String>>()
    var row = ArrayList<String>()
    val cell = StringBuilder()
    var quoted = false // inside quotes
    var closing = false // just after a quote inside quotes: the end, or half of a doubled one
    var fresh = true // at the start of a cell
    fun endCell() {
        row += cell.toString()
        cell.clear()
        fresh = true
        quoted = false
        closing = false
    }
    fun endRow() {
        if (!(fresh && row.isEmpty())) endCell()
        rows += row
        row = ArrayList()
    }
    for ((i, c) in text.withIndex()) {
        if (quoted && !closing) {
            if (c == '"') closing = true else cell.append(c)
            continue
        }
        if (closing && c == '"') {
            cell.append(c)
            closing = false
            continue
        }
        if (closing) { // what follows a closing quote belongs to the cell as it is
            quoted = false
            closing = false
        }
        when {
            c == comma -> endCell()
            c == '\n' -> if (i == 0 || text[i - 1] != '\r') endRow()
            c == '\r' -> endRow()
            c == '"' && fresh -> { quoted = true; fresh = false }
            else -> { cell.append(c); fresh = false }
        }
    }
    if (!fresh || row.isNotEmpty()) endRow()
    return rows
}

private fun table(text: String, comma: Char = ','): List<List<String>> {
    val rows = csvRows(text, comma)
    if (rows.any { row -> row.any { it.length > 131_072 } }) return emptyList() // Python's limit: this is no list
    return rows.map { row -> row.map(String::trim) }.filter { row -> row.any(String::isNotEmpty) }
}

private fun rows(text: String): List<List<String>> {
    val lines = text.split(LINE_END).filter(String::isNotBlank).map { it.take(5000) }
    val mark = lines.firstOrNull()?.lowercase()?.replace(QUOTE_OR_BLANK, "")
    for (comma in ",;") if (mark == OURS.joinToString("$comma")) return table(text, comma) // our own, perhaps saved by a spreadsheet since
    if (lines.isNotEmpty() && lines[0].count { it == '"' } >= 4 && !QUOTED_ARROW.containsMatchIn(lines[0])) table(text).let { if (it.firstOrNull().orEmpty().size > 1) return it } // quoted from the first line on: a table, whatever is in it
    fun bare(line: String) = BULLET.replace(line, "").trim()
    if (lines.any { ARROW.containsMatchIn(bare(it)) }) return lines.map { line -> bare(line).split(ARROW, 2).map { it.trim().trim('"') } }
    val commas = lines.map { line -> line.count { it == ',' } }
    val isTable = '"' in text || lines.size > 1 && commas.min() == commas.max() && commas.max() > 0
    if (isTable) return table(text)
    if (lines.size == 1 && ',' in text) return text.split(",").map(String::trim).filter(String::isNotEmpty).map(::listOf) // "Priya, Kubernetes, Framework"
    return lines.map { listOf(bare(it)) }
}

/** Everything usable in a pasted list or a file. */
fun bring(text: String): Found {
    val clean = text.trimStart('\uFEFF').replace("\u0000", "")
    var rows = rows(clean).take(MOST)
    val arrows = ARROW.containsMatchIn(clean)
    val words = LinkedHashMap<String, Pair<String, String>>()
    val snippets = LinkedHashMap<String, Snippet>()
    var heard = 0
    var typed = 1
    val head = rows.firstOrNull()?.map(String::lowercase)
    val ours = head == OURS
    if (!head.isNullOrEmpty() && head.take(2).all { it in HEARD || it in TYPED || it.isEmpty() }) {
        if (head.size > 1 && head[0] in TYPED && head[1] in HEARD) {
            heard = 1
            typed = 0
        }
        rows = rows.drop(1)
    }
    for (row in rows) {
        var a = row.getOrElse(heard) { "" }
        var b = row.getOrElse(typed) { "" }
        if (a.isEmpty()) {
            a = b
            b = ""
        }
        if (!ours && (b.lowercase() in setOf("true", "false", "yes", "no") || !arrows && DATE_OR_COUNT.matches(b))) b = "" // some other column: a star, a count, a date
        if (!WORDY.containsMatchIn(a) || a.length > 200) continue
        fun size(s: String) = s.split(BLANK).count(String::isNotEmpty)
        if (ours && row.last() == "snippet") {
            snippets[a.lowercase()] = Snippet(a, b)
        } else if (b.isEmpty() || a == b) {
            if (ours || size(a) <= 6) words.putIfAbsent(a.lowercase(), a to "")
        } else if (ours || size(b) <= 4 && '\n' !in b && '@' !in b && '/' !in b && alikeInLetters(a, b)) {
            val had = words[b.lowercase()]?.second.orEmpty()
            words[b.lowercase()] = b to listOf(had, if (a.lowercase() == b.lowercase()) "" else a.replace(",", " ")).filter(String::isNotEmpty).joinToString(", ")
        } else {
            snippets[a.lowercase()] = Snippet(a, b.replace("\\n", "\n"))
        }
    }
    return Found(words.values.toList(), snippets.values.toList())
}

/** All of it as one CSV that [bring] and every spreadsheet understand. */
fun take(words: List<Pair<String, String>>, snippets: List<Snippet>): String {
    fun line(vararg cells: String) = cells.joinToString(",") { "\"" + it.replace("\"", "\"\"") + "\"" } + "\n"
    val out = StringBuilder(line(*OURS.toTypedArray()))
    for ((word, sounds) in words) sounds.split(",").map(String::trim).filter(String::isNotEmpty).ifEmpty { listOf(word) }.forEach { out.append(line(it, word, "word")) }
    for (s in snippets) out.append(line(s.trigger, s.text, "snippet"))
    return out.toString()
}
