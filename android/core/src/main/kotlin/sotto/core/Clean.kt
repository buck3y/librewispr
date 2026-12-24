package sotto.core

// Ported from sotto/text.py. Keep the two in step: tools/parity.py compares them.
//
// Java's \w means ASCII letters unless asked otherwise, Android's means all of them, and they disagree on how to
// ask. So the character classes are spelled out: L is Python's \w without the underscore, W is \w.
internal const val L = "\\p{L}\\p{N}"
internal const val W = "\\p{L}\\p{N}_"
private const val EDGE = "(?![$W])" // \b, after a word character

private val FILLER = Regex("(?:^|(?<=[\\s,.?!]))(?:u+m+|u+h+|e+r+m*|h+m+|mhm)$EDGE[,.]?\\s*", RegexOption.IGNORE_CASE)
private val WHOLE_WORD = Regex("[$W]+")
private val KEEP_DOUBLE = setOf(
    "that", "had", "very", "really", "no", "so", "bye", "ha", "yeah", "knock", "go", "wait", "ok", "okay", "is", "many", "far",
)
private val LETTERS = Regex("\\p{L}+")
private val SPACES = Regex("[ \\t]+")
private val SPACE_BEFORE_STOP = Regex("\\s+([,.?!])")

private val ENGLISH = (
    "the a an and is are was i you we it that this to of in on for my your with have do can be not at so if but what how"
    ).split(" ").toSet()

private fun String.isAscii() = all { it.code < 128 }

internal fun english(raw: String): Boolean {
    val filler = FILLER.toPattern().matcher("")
    val words = LETTERS.each(raw).map { it.text }.filterNot { filler.reset(it).matches() }
    if (!raw.isAscii()) return words.isEmpty()
    return words.size < 3 ||
        words.count { it.lowercase() in Common.rank } >= 0.7 * words.size && words.any { it.lowercase() in ENGLISH }
}

/**
 * "the the, the plan" becomes "the plan". The desktop app does this with one regular expression, but a speech model
 * that gets stuck says the same word a thousand times, and on that Java's engine runs out of stack.
 */
private fun unstutter(t: String): String {
    val words = WHOLE_WORD.each(t)
    /** Only blanks, or a comma and blanks. */
    fun together(a: Hit, b: Hit): Boolean {
        val from = if (t[a.end] == ',') a.end + 1 else a.end
        return from < b.start && (from until b.start).all { t[it].isWhitespace() }
    }
    val out = StringBuilder()
    var copied = 0
    var i = 0
    while (i < words.size) {
        val word = words[i].text
        var j = i
        while (j + 1 < words.size && words[j + 1].text.equals(word, ignoreCase = true) && together(words[j], words[j + 1])) j++
        if (j > i && word.lowercase() !in KEEP_DOUBLE && !word.all(Char::isDigit)) {
            out.append(t, copied, words[i].end)
            copied = words[j].end
        }
        i = j + 1
    }
    return out.append(t, copied, t.length).toString()
}

/** Fillers and stutters only. Leaves other languages alone: "um" is a word in Portuguese and German, and French says "nous nous". */
fun quickClean(raw: String): String {
    if (!english(raw)) return raw.trim()
    var t = FILLER.replace(raw, "")
    t = SPACE_BEFORE_STOP.replace(SPACES.replace(unstutter(t), " "), "$1").trim(' ', ',')
    return t.take(1).uppercase() + t.drop(1)
}

/** What was heard, as it should be typed. */
fun clean(raw: String, personal: Personal, tidy: Boolean = true): String {
    val fixed = personal.fix(raw.trim()).first
    return if (tidy) personal.fix(quickClean(fixed)).first else fixed
}

private const val OPENERS = "([{<\"'“‘«¿¡/@#_-–—"

/**
 * The text with the spaces it needs where it lands. [before] and [after] are what surrounds the cursor.
 * Someone who dictates two sentences in a row, or into the middle of one, shouldn't have to press space.
 */
fun fitted(text: String, before: CharSequence?, after: CharSequence?): String {
    if (text.isEmpty()) return text
    val last = before?.lastOrNull()
    val next = after?.firstOrNull()
    // A quote opens or closes. After a space or at the start it opens, and then nothing should follow it.
    val opens = last != null && last in OPENERS &&
        (last !in "\"'" || before.length < 2 || before[before.length - 2].isWhitespace())
    val lead = if (last == null || last.isWhitespace() || opens || text[0] in ",.;:?!)]}%") "" else " "
    val trail = if (next != null && next.isLetterOrDigit() && !text.last().isWhitespace()) " " else ""
    return lead + text + trail
}
