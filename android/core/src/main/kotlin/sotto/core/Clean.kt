package sotto.core

// Ported from sotto/text.py. Keep the two in step: tools/parity.py compares them.
//
// Java's \w means ASCII letters unless asked otherwise, Android's means all of them, and they disagree on how to
// ask. So the character classes are spelled out: L is Python's \w without the underscore, W is \w.
internal const val L = "\\p{L}\\p{N}"
internal const val W = "\\p{L}\\p{N}_"
private const val EDGE = "(?![$W])" // \b, after a word character

internal val FILLER = Regex("(?:^|(?<=[\\s\\p{Z},.?!]))(?:u+m+|u+h+|(?-i:[Ee]r)|e+r+m+|h+m+|mhm)$EDGE(?!-)[,.\\u2026]*[\\s\\p{Z}]*", RegexOption.IGNORE_CASE) // not the ER, and not uh-oh

/** Only little words that nobody says twice on purpose: "I gave her her book" is right, and so is "if we don't end war, war will end us". */
private val REPEAT = Regex(
    "(?<![$W])(the|a|an|i|to|of|and|we|they|she|my|your|our|if|but|or|i'm|it's|we're|with|from|could|would|should|because)((?:[\\s\\p{Z}]+\\1$EDGE)++)", RegexOption.IGNORE_CASE,
)
private val LETTERS = Regex("\\p{L}+")
private val SPACES = Regex("[ \\t]+")
private val SPACE_BEFORE_STOP = Regex("[\\s\\p{Z}]+([,.?!])(?![$W])") // but "the .env file"

internal val ENGLISH = (
    "the a an and is are was i you we it that this to of in on for my your with have do can be not at so if but what how"
    ).split(" ").toSet()

private fun String.isAscii() = all { it.code < 128 }

internal fun isEnglish(raw: String): Boolean {
    val filler = FILLER.toPattern().matcher("")
    val words = LETTERS.each(raw).map { it.text }.filterNot { filler.reset(it).matches() }
    if (!raw.isAscii()) return words.isEmpty()
    return words.size < 3 ||
        words.count { it.lowercase() in Common.rank } >= 0.7 * words.size && words.any { it.lowercase() in ENGLISH }
}

/** "the the plan" becomes "the plan". A speech model that gets stuck says the same word a thousand times, so this can't try every way to match. */
private fun unstutter(t: String): String = REPEAT.swap(t) { m ->
    val again = m.group(2)
    if (t.getOrNull(m.end()) != '-') return@swap m.group(1)
    var last = again.indexOfLast(Char::isWhitespace) // "the the-" is something else: the last one stays
    while (last > 0 && again[last - 1].isWhitespace()) last--
    if (last == 0) m.group() else m.group(1) + again.substring(last)
}

/** Fillers and stutters only. Leaves other languages alone: "um" is a word in Portuguese and German, and French says "nous nous". */
fun quickClean(raw: String): String {
    if (!isEnglish(raw)) return raw.trim()
    var t = FILLER.replace(raw, "")
    if (!WORDY.containsMatchIn(t)) return "" // nothing but "hmm?"
    t = SPACE_BEFORE_STOP.replace(SPACES.replace(unstutter(t), " "), "$1").trim(' ', ',')
    return t.take(1).uppercase() + t.drop(1)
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
