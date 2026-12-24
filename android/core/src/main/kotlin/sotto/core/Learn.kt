package sotto.core

import kotlin.math.exp
import kotlin.math.ln1p
import kotlin.math.max
import kotlin.math.min

// Ported from sotto/learn.py, which explains the idea. Keep the two in step: tools/parity.py compares them.

const val SURE = 0.86 // confidence to correct outright
const val MAYBE = 0.30 // confidence to suggest

private val SMALL = "a an the to of and or is are was in on at it its i my we you he she they this that for with be as so but if then".split(" ").toSet()
val WORD = Regex("[$L]+(?:[’'.\\-][$L]+)*")

/** Everyday English words and how common they are. */
object Common {
    val rank: Map<String, Int> by lazy {
        val out = HashMap<String, Int>(60_000)
        val source = Common::class.java.getResourceAsStream("/sotto/common-en.txt") ?: error("The word list is missing")
        source.bufferedReader().useLines { lines -> lines.forEach { if (it.isNotBlank()) out[it.trim()] = out.size } }
        out
    }
}

private val HAS_LETTER = Regex("[a-z]")

private fun plainQuotes(word: String) = word.lowercase().replace('’', '\'')

fun ordinary(word: String): Boolean {
    val w = plainQuotes(word)
    val rank = Common.rank
    return w in rank || w.removeSuffix("'s") in rank || w.endsWith("s") && w.dropLast(1) in rank || !HAS_LETTER.containsMatchIn(w)
}

/** 1 for words everyone says, falling towards 0 for ones that are in the dictionary but rarely said. */
fun everydayness(word: String): Double {
    val w = plainQuotes(word)
    val rank = listOf(w, w.removeSuffix("'s"), if (w.endsWith("s")) w.dropLast(1) else w).minOf { Common.rank[it] ?: 99999 }
    return if (rank == 99999 && !ordinary(word)) 0.0 else max(0.1, min(1.0, 1 - (rank - 1500) / 18000.0))
}

// --- how words sound --------------------------------------------------------------------------------------

private val SOUNDS: List<Pair<Regex, String>> = listOf(
    "[^a-z]" to "", "^(?:kn|gn|pn)" to "n", "^wr" to "r", "^ps" to "s", "^x" to "s", "^gh" to "g", "ght" to "t", "ph" to "f", "gh" to "",
    "tch|ch" to "C", "sch" to "sk", "sh|ti(?=on)|ci(?=an|ou)" to "S", "th" to "0", "dge|dj|j" to "J", "qu|qw|q" to "kw", "ck" to "k", "x" to "ks",
    "c(?=[eiy])" to "s", "c" to "k", "z" to "s", "wh" to "w", "mb$" to "m", "(?<=[aeiouy])r?h" to "",
    "ee|ea|ie|ei|ey|y$|i$" to "I", "oo|ou|ew|ue|u" to "U", "ai|ay|a(?=[^aeiou]e$)" to "E", "aw|au|al(?=[kl])|o" to "O", "(?<=[a-zA-Z0])e$" to "",
    "y" to "I", "i" to "I", "(.)\\1+" to "$1",
).map { (a, b) -> Regex(a) to b }
private const val VOWELS = "aeIUEO"
private val NEAR = listOf("bp", "dt", "gk", "vf", "sS", "CS", "CJ", "mn", "0t", "0f", "wv", "lr", "0s", "Jg").flatMap { listOf(it, it.reversed()) }.toSet()

private class Cache<K, V>(private val most: Int) : LinkedHashMap<K, V>(256, 0.75f, true) {
    override fun removeEldestEntry(eldest: MutableMap.MutableEntry<K, V>) = size > most
}

private val sounds = Cache<String, String>(20_000)
private val likeness = Cache<Pair<String, String>, Double>(50_000)

/** A rough spelling of the pronunciation: "Quen" and "Qwen" both become "kwen". */
fun sound(words: String): String {
    synchronized(sounds) { sounds[words] }?.let { return it }
    val out = SOUNDS.fold(words.lowercase()) { s, (rx, to) -> rx.replace(s, to) }
    synchronized(sounds) { sounds[words] = out }
    return out
}

private fun swap(a: Char, b: Char): Double = when {
    a == b -> 0.0
    a in VOWELS && b in VOWELS -> 0.35
    "$a$b" in NEAR -> 0.5
    (a in VOWELS) == (b in VOWELS) -> 1.0
    else -> 1.2
}

private fun drop(c: Char) = if (c in VOWELS) 0.4 else if (c == 'h' || c == 'w') 0.6 else 0.9

/** 0 to 1: how alike two [sound] strings are. */
fun alike(a: String, b: String): Double {
    if (a == b) return 1.0
    if (a.isEmpty() || b.isEmpty()) return 0.0
    val key = a to b
    synchronized(likeness) { likeness[key] }?.let { return it }
    var row = DoubleArray(b.length + 1)
    for (j in b.indices) row[j + 1] = row[j] + drop(b[j])
    for (ca in a) {
        val cut = drop(ca)
        val new = DoubleArray(b.length + 1)
        new[0] = row[0] + cut
        for (j in b.indices) new[j + 1] = min(row[j] + swap(ca, b[j]), min(row[j + 1] + cut, new[j] + drop(b[j])))
        row = new
    }
    val out = max(0.0, 1 - row.last() / (0.72 * max(a.length, b.length)) * 0.8)
    synchronized(likeness) { likeness[key] = out }
    return out
}

// --- one person's words -------------------------------------------------------------------------------------

/**
 * @property sounds spellings the user says it gets misheard as
 * @property near words that tend to be close by, and how often
 * @property trusted added or confirmed by the user, not only picked up from how they talk
 */
class Term(
    val word: String,
    val sounds: List<String> = emptyList(),
    val uses: Int = 0,
    val near: Map<String, Int> = emptyMap(),
    val trusted: Boolean = true,
) {
    val sound = sound(word)
    val plain = plain(word)
}

private val NOT_PLAIN = Regex("[^a-z0-9]")
private fun plain(word: String) = NOT_PLAIN.replace(word.lowercase(), "")

data class Hint(val heard: String, val word: String, val sure: Double)

/** A snapshot of everything learned, safe to use from any thread. */
class Personal(val terms: List<Term> = emptyList(), private val confusions: Map<Pair<String, String>, Int> = emptyMap()) {
    private val byStart = HashMap<String, MutableList<Term>>()
    private val byPlain = HashMap<String, Term>()
    private val known = HashMap<String, MutableList<Pair<Term, Int>>>()

    init {
        for (t in terms) {
            if (t.sound.isNotEmpty()) byStart.getOrPut(start(t.sound)) { mutableListOf() } += t
            byPlain.putIfAbsent(t.plain, t)
            for (s in t.sounds) known.getOrPut(s.lowercase()) { mutableListOf() } += t to 1
        }
        val words = terms.associateBy { it.word }
        for ((pair, n) in confusions) known.getOrPut(pair.first) { mutableListOf() } += (words[pair.second] ?: Term(pair.second)) to n
    }

    /** The vocabulary worth mentioning to the clean-up model for this text. */
    fun relevant(said: String, limit: Int = 40): List<String> {
        val low = said.lowercase()
        return terms.sortedWith(compareBy({ it.word.lowercase() !in low }, { !it.trusted }, { -it.uses }, { it.word.lowercase() })).take(limit).map { it.word }
    }

    private fun start(s: String): String {
        val c = s.firstOrNull { it !in VOWELS } ?: return ""
        return when (c) {
            'p' -> "b"
            't', '0' -> "d"
            'k' -> "g"
            'f' -> "v"
            'S', 'C', 'J' -> "s"
            'n' -> "m"
            'w' -> if (s[0] == 'k' || s[0] == 'g') "g" else "w"
            else -> c.toString()
        }
    }

    /** Probability that [heard] was really [term]. */
    private fun score(heard: List<String>, term: Term, around: Set<String>, misheard: Int): Double {
        val joined = heard.joinToString(" ").lowercase()
        if (term.sounds.any { joined == it.lowercase() }) return 1.0
        val like = alike(sound(withoutS(joined)), term.sound)
        if (like < 0.6 && misheard == 0) return 0.0
        var x = 16 * (like - 0.82) + 0.55 * ln1p(term.uses.toDouble()) + if (term.trusted) 0.7 else -0.8
        x += if (misheard > 0) 4.6 * ln1p(misheard.toDouble()) else 3.0 * misheard
        val total = term.near.values.sum()
        if (total > 0) x += 2.2 * min(1.0, 3.0 * around.sumOf { term.near[it] ?: 0 } / total)
        // What was heard may simply be right. The more ordinary it is, the more evidence it takes.
        x -= (if (heard.size == 1) 4.6 else 3.6) * heard.minOf(::everydayness)
        if (term.plain.length <= 3) x -= 2.0
        return 1 / (1 + exp(-x))
    }

    private class Found(val sure: Double, val at: Int, val length: Int, val term: Term)

    /** Put sure mishearings right; return the text and the maybes. */
    fun fix(said: String): Pair<String, List<Hint>> {
        if (terms.isEmpty() && confusions.isEmpty()) return said to emptyList()
        // Paths, addresses, flags and handles are exact: ~/.config/ghostty must not become ~/.config/Ghostty.
        var spots = WORD.each(said).filterNot { exactBefore(said, it.start) || exactAfter(said, it.end) }
        // The same for paths said out loud: "tilde slash dot config slash ghostty".
        val saidPath = HashSet<Int>()
        spots.forEachIndexed { i, s -> if (s.text.lowercase() in PATH_WORDS) saidPath += listOf(i - 1, i, i + 1) }
        spots = spots.filterIndexed { i, _ -> i !in saidPath }
        val aroundAll = spots.map { it.text.lowercase() }
        val found = ArrayList<Found>()
        for (i in spots.indices) {
            for (n in 1..3) {
                if (i + n > spots.size) break
                if (n > 1 && said.substring(spots[i + n - 2].end, spots[i + n - 1].start).any { it in ".!?,;:\n" }) break
                val heard = spots.subList(i, i + n).map { it.text }
                val key = heard.joinToString(" ").lowercase()
                val same = byPlain[plain(key)]
                if (same != null && heard.joinToString(" ") == same.word) {
                    found += Found(2.0, i, n, same) // already right: also shields it from other terms
                    continue
                }
                if (same != null && (n == 1 && !ordinary(key) || n == same.word.trim().split(BLANKS).size && !ordinary(same.word))) {
                    found += Found(1.5, i, n, same) // only capitals, hyphens or spaces differ
                    continue
                }
                if (n > 1 && (heard.first().lowercase() in SMALL || heard.last().lowercase() in SMALL) && key !in known) continue // "a Lama swap": the "a" isn't part of the name
                val around = (aroundAll.subList(max(0, i - 8), i) + aroundAll.subList(i + n, min(spots.size, i + n + 8))).toSet()
                val options = LinkedHashMap<Term, Int>()
                known[key]?.forEach { (t, c) -> options[t] = c }
                val snd = sound(withoutS(key))
                if (snd.isNotEmpty()) {
                    val digits = key.filter(Char::isDigit) // they have no sound here: "8 GB" isn't "1 GB"
                    byStart[start(snd)]?.forEach { t -> if (kotlin.math.abs(t.sound.length - snd.length) <= 2 + snd.length / 4 && digits == t.word.filter(Char::isDigit)) options.putIfAbsent(t, 0) }
                }
                val best = options.map { (t, c) -> score(heard, t, around, c) to t }.sortedByDescending { it.first }
                if (best.isNotEmpty() && best[0].first >= MAYBE) {
                    var p = best[0].first
                    if (best.size > 1 && best[1].first > p - 0.05 && p < 1) p = min(p, SURE - 0.01) // two words fit about equally well: don't guess
                    found += Found(p, i, n, best[0].second)
                }
            }
        }
        val taken = HashSet<Int>()
        val edits = ArrayList<Triple<Int, Int, String>>()
        val hints = ArrayList<Hint>()
        for (f in found.sortedWith(compareBy({ -it.sure }, { -it.length }))) {
            val span = f.at until f.at + f.length
            if (span.any { it in taken }) continue
            taken += span
            val start = spots[f.at].start
            val end = spots[f.at + f.length - 1].end
            val was = said.substring(start, end)
            if (was == f.term.word) continue
            if (f.sure >= SURE) {
                val tail = if (POSSESSIVE.containsMatchIn(was) && !f.term.word.endsWith("'s")) "'s" else ""
                edits += Triple(start, end, f.term.word + tail)
            } else {
                hints += Hint(was, f.term.word, Math.round(f.sure * 100) / 100.0)
            }
        }
        val out = StringBuilder(said)
        for ((start, end, new) in edits.sortedByDescending { it.first }) out.replace(start, end, new)
        return out.toString() to hints
    }

    private companion object {
        val POSSESSIVE = Regex("[’']s$")
        val BLANKS = Regex("\\s+")
        val PATH_WORDS = setOf("slash", "backslash", "underscore", "tilde")
        fun withoutS(s: String) = POSSESSIVE.replace(s, "")
        fun exactBefore(s: String, at: Int) = at > 0 && s[at - 1] in "/\\@_~$#=.-"
        fun exactAfter(s: String, at: Int) = at < s.length &&
            (s[at] in "/\\@_=" || s[at] in ".:" && at + 1 < s.length && (s[at + 1].isLetterOrDigit() || s[at + 1] == '_'))
    }
}

// --- learning -------------------------------------------------------------------------------------------------

/** (heard, typed) for changes that look like a misheard word, not a change of mind. */
fun corrections(before: String, after: String): List<Pair<String, String>> {
    val a = WORD.each(before).map { it.text }
    val b = WORD.each(after).map { it.text }
    val out = ArrayList<Pair<String, String>>()

    fun pair(xs: List<String>, ys: List<String>) {
        val heard = xs.joinToString(" ")
        val typed = ys.joinToString(" ")
        if (xs.size == ys.size && xs.size > 1) { // several changes side by side, unless together they form one name
            val each = xs.zip(ys).all { (x, y) -> x.lowercase() == y.lowercase() || alike(sound(x), sound(y)) >= 0.55 }
            val name = xs.all { it[0].isUpperCase() } || ys.all { it[0].isUpperCase() }
            if (!each || !name) {
                for ((x, y) in xs.zip(ys)) if (x.lowercase() != y.lowercase()) pair(listOf(x), listOf(y))
                return
            }
        }
        if (xs.size <= 3 && ys.size <= 3 && alike(sound(heard), sound(typed)) >= 0.55) out += heard.lowercase() to typed
    }

    // Runs of changed words. New capitals next to a changed word belong to it: "cloud code", "Claude Code".
    var xs = emptyList<String>()
    var ys = emptyList<String>()
    var changed = false
    fun close() {
        if (changed && xs.isNotEmpty() && ys.isNotEmpty()) pair(xs, ys)
        xs = emptyList()
        ys = emptyList()
        changed = false
    }
    for (op in opcodes(a.map { it.lowercase() }, b.map { it.lowercase() })) {
        if (!op.equal) {
            xs = xs + a.subList(op.i1, op.i2)
            ys = ys + b.subList(op.j1, op.j2)
            changed = true
            continue
        }
        for ((x, y) in a.subList(op.i1, op.i2).zip(b.subList(op.j1, op.j2))) {
            if (x != y) {
                xs = xs + x
                ys = ys + y
                changed = changed || y != y.lowercase() && y != y.lowercase().replaceFirstChar(Char::uppercaseChar)
                continue
            }
            close()
        }
    }
    close()
    return out
}

private val ENDS_LIKE_A_FILE = Regex("\\.[$W]{2,4}$|’|'")

/** Words in a finished text that aren't everyday English: names, products, jargon. */
fun unusual(text: String): List<String> {
    val words = WORD.each(text).map { it.text }
    val odd = words.filter { w -> !ordinary(w) && w.length in 3..24 && w.count(Char::isDigit) <= 2 && !ENDS_LIKE_A_FILE.containsMatchIn(w) }
    return if (odd.size > max(3.0, 0.45 * words.size)) emptyList() else odd // probably another language
}

// --- Python's difflib.SequenceMatcher, without its shortcut for long texts ---------------------------------------

internal class Op(val equal: Boolean, val i1: Int, val i2: Int, val j1: Int, val j2: Int)

/** The longest stretches that two lists share: where in a, where in b, how long. */
internal fun <T> matches(a: List<T>, b: List<T>): List<Triple<Int, Int, Int>> {
    val where = HashMap<T, MutableList<Int>>()
    b.forEachIndexed { j, w -> where.getOrPut(w) { mutableListOf() } += j }
    val blocks = ArrayList<Triple<Int, Int, Int>>()

    fun longest(alo: Int, ahi: Int, blo: Int, bhi: Int): Triple<Int, Int, Int> {
        var best = Triple(alo, blo, 0)
        var lengths = HashMap<Int, Int>()
        for (i in alo until ahi) {
            val new = HashMap<Int, Int>()
            for (j in where[a[i]].orEmpty()) {
                if (j < blo) continue
                if (j >= bhi) break
                val k = (lengths[j - 1] ?: 0) + 1
                new[j] = k
                if (k > best.third) best = Triple(i - k + 1, j - k + 1, k)
            }
            lengths = new
        }
        return best
    }

    fun match(alo: Int, ahi: Int, blo: Int, bhi: Int) {
        val (i, j, k) = longest(alo, ahi, blo, bhi)
        if (k == 0) return
        if (alo < i && blo < j) match(alo, i, blo, j)
        blocks += Triple(i, j, k)
        if (i + k < ahi && j + k < bhi) match(i + k, ahi, j + k, bhi)
    }
    match(0, a.size, 0, b.size)
    return blocks
}

internal fun opcodes(a: List<String>, b: List<String>): List<Op> {
    val blocks = matches(a, b)
    val out = ArrayList<Op>()
    var i = 0
    var j = 0
    for ((ai, bj, size) in blocks + Triple(a.size, b.size, 0)) {
        if (i < ai || j < bj) out += Op(false, i, ai, j, bj)
        // Neighbouring matches count as one.
        val last = out.lastOrNull()
        if (size > 0 && last != null && last.equal && last.i2 == ai && last.j2 == bj) {
            out[out.size - 1] = Op(true, last.i1, ai + size, last.j1, bj + size)
        } else if (size > 0) {
            out += Op(true, ai, ai + size, bj, bj + size)
        }
        i = ai + size
        j = bj + size
    }
    return out
}
