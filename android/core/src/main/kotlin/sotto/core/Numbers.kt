package sotto.core

// Ported from sotto/numbers.py: spoken numbers as people write them, by rule. "eighty dollars" -> "$80", "three thirty pm"
// -> "3:30 PM", "four oh three" -> "403". English only, and careful: one to nine stay words unless something says that they
// are figures, and whatever can be read in two ways stays as it was said. Keep the two in step: tools/parity.py compares them.

private fun counted(words: String, from: Int = 0, by: Int = 1) = words.split(" ").withIndex().associate { (i, w) -> w to (i + from) * by }

private val ONES = counted("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen")
private val TENS = counted("twenty thirty forty fifty sixty seventy eighty ninety", from = 2, by = 10)
private val BIG = mapOf("thousand" to 1000L, "million" to 1_000_000L, "billion" to 1_000_000_000L)
private val FIRST = counted(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth", from = 1,
) + mapOf("twentieth" to 20, "thirtieth" to 30)
private val MONTHS = "january february march april may june july august september october november december".split(" ").toSet()
private val LABEL = "port error code status room extension pin version page step chapter section gate route exit apartment suite unit flight http node".split(" ").toSet()
private val CODES = "port error code status room extension pin number flight http a returns returned".split(" ").toSet() // no comma, and digits read one by one
private val CLOCK = "at around by until till before after about it's its is".split(" ").toSet()
private val THINGS = "pixels pixel px errors error requests dollars euros percent people users rows lines words miles pages".split(" ").toSet()
private val PIECE = Regex("[A-Za-z]+(?:['’][a-z]+)?|\\p{Nd}[\\p{Nd},]*(?:\\.\\p{Nd}+)?|[^\\s\\p{Z}A-Za-z\\p{Nd}]+|[\\s\\p{Z}]+")

private fun isWordy(c: Char) = c.isLetter() || when (Character.getType(c)) {
    Character.DECIMAL_DIGIT_NUMBER.toInt(), Character.LETTER_NUMBER.toInt(), Character.OTHER_NUMBER.toInt() -> true
    else -> false
}

private class Read(val text: String, val next: Int)
private class Number(val value: Long, val next: Int)
/** [alone]: a digit said by itself. */
private class Part(val value: Long, val alone: Boolean)

/** The words of a text, each knowing whether it follows the one before directly: only a space or a hyphen between them. */
private class Words(text: String) {
    val at = PIECE.each(text).filter { isWordy(it.text[0]) }
    val low = at.map { it.text.lowercase().replace('’', '\'') }
    val near = at.indices.map { i -> i > 0 && text.substring(at[i - 1].end, at[i].start).let { it == " " || it == "-" } }

    fun get(i: Int, close: Boolean = true) = if (i in at.indices && (!close || near[i])) low[i] else ""

    fun under100(i: Int, close: Boolean = true): Number? {
        val a = get(i, close)
        TENS[a]?.let { tens ->
            val b = ONES[get(i + 1)] ?: 0
            return if (b in 1..9) Number(tens + b.toLong(), i + 2) else Number(tens.toLong(), i + 1)
        }
        return ONES[a]?.let { Number(it.toLong(), i + 1) }
    }

    /** The whole number that starts at word i, and the word after it. */
    fun cardinal(i: Int, close: Boolean = false): Number? {
        var total = 0L
        var end = i
        var scale = 1_000_000_000_000L
        val between = get(i - 1, false) in setOf("between", "from")
        while (true) {
            val part = under100(end, close || end > i) ?: break
            var value = part.value
            var j = part.next
            if (get(j) == "hundred" && value in 1..99 && value % 10 != 0L) {
                value *= 100
                j++
                val k = if (get(j) == "and") j + 1 else j
                val rest = under100(k)
                if (rest != null && rest.value > 0 && get(rest.next) != "hundred" && !(k > j && between)) {
                    value += rest.value
                    j = rest.next
                }
            }
            val size = BIG[get(j)] ?: 1L
            if (size >= scale || value == 0L && size > 1) break
            total += value * size
            end = if (size > 1) j + 1 else j
            scale = size
            if (size == 1L) break
            if (get(end) == "and") {
                val more = under100(end + 1)
                if (more != null && get(more.next).let { it != "hundred" && it !in BIG } && !between) {
                    total += more.value
                    end = more.next
                    break
                }
            }
        }
        return if (end > i) Number(total, end) else null
    }

    /** Numbers said right after each other: "seven sixty eight" -> 7, 68. */
    fun pieces(i: Int): Pair<List<Part>, Int> {
        val out = ArrayList<Part>()
        var j = i
        while (true) {
            if (out.isNotEmpty() && (get(j) == "oh" || get(j) == "o")) {
                out += Part(0, true)
                j++
                continue
            }
            val got = cardinal(j, close = out.isNotEmpty()) ?: return out to j
            out += Part(got.value, got.value < 10)
            j = got.next
        }
    }

    /** "pm", "p.m." or "p m" at word j. */
    fun halfDay(j: Int): Read {
        val it = get(j)
        if ((it == "am" || it == "pm") && get(j + 1) != "i" && get(j + 1) != "not") return Read(it.uppercase(), j + 1)
        if ((it == "a" || it == "p") && get(j + 1, false) == "m") return Read(it.uppercase() + "M", j + 2)
        return Read("", j)
    }

    fun ordinal(i: Int): Read? {
        val before = get(i - 1)
        val month = before in MONTHS && (at[i - 1].text[0].isUpperCase() || before != "may" && before != "march")
        val a = get(i, false)
        val b = get(i + 1)
        val tens = TENS[a]
        val first = FIRST[b]
        if (tens != null && first != null && first < 10) {
            val dated = month || before == "the" && get(i + 2).isEmpty() || get(i + 2) == "of"
            return if (b != "second" || dated) Read(suffixed(tens + first), i + 2) else null // "a twenty second clip"
        }
        return FIRST[a]?.takeIf { month || it >= 10 }?.let { Read(suffixed(it), i + 1) }
    }

    /** How to write what is said at word i, and the word that comes after it. Null: leave this as it is. */
    fun read(i: Int): Read? {
        ordinal(i)?.let { return it }
        val prev = get(i - 1, false)
        if (Character.isDigit(low[i][0])) return withUnit(at[i].text, i + 1) // already in figures: only what belongs to them is missing
        val (parts, j) = pieces(i)
        if (parts.isEmpty()) return null
        val first = parts[0].value
        val values = parts.map { it.value }
        if (values == listOf(24L, 7L) || values == listOf(50L, 50L)) return Read(values.joinToString("/"), j)
        if (parts.size == 1 && get(j) == "point") { // a decimal: "forty seven point three"
            var k = j + 1
            var digits = ""
            while (true) {
                val d = get(k)
                digits += if (d == "oh" || d == "o") 0 else ONES[d]?.takeIf { it < 10 } ?: break
                k++
            }
            if (digits.isEmpty()) under100(k)?.let {
                digits = it.value.toString()
                k = it.next
            }
            if (digits.isNotEmpty()) return withUnit("$first.$digits", k) ?: Read("$first.$digits", k)
        }
        // the time of day
        val half = halfDay(j)
        val minutes = minutes(parts.drop(1))
        if (first in 1..12 && (minutes.isNotEmpty() || parts.size == 1)) {
            if (half.text.isNotEmpty() && (first > 1 || minutes.isNotEmpty() || prev in CLOCK || prev in setOf("and", "to", "or", "from"))) {
                return Read("$first$minutes ${half.text}", half.next)
            }
            if (minutes.isNotEmpty() && prev in CLOCK && get(j) !in THINGS && get(j) != "point") return Read("$first$minutes", j)
        }
        if (parts.size == 1) {
            if (near[i] && (first < 10 && prev in LABEL || first < 5 && prev == "q")) return Read("$first", j)
            val plain = if (near[i] && (prev in LABEL || prev == "number")) "$first" else large(j, first)
            withUnit(plain, j)?.let { return it }
            if (get(j) in FIRST) return null // "a twenty second clip"
            return if (first >= 10) Read(plain, j) else null
        }
        val digits = values.joinToString("")
        if (prev == "python" && parts.size == 2 && (first == 2L || first == 3L)) return Read("$first.${values[1]}", j)
        val singles = parts.all { it.alone }
        val counting = singles && digits in "123456789"
        if (singles && parts.size >= 3) {
            if (get(j) == "dash") {
                val (more, end) = pieces(j + 1)
                if (more.size >= 3 && more.all { it.alone }) return Read("$digits-${more.joinToString("") { it.value.toString() }}", end)
            }
            if (prev in CODES || !counting && ('0' in digits || parts.size >= 4)) return Read(phone(digits), j)
        }
        if (parts.size == 2) {
            if ((first == 19L || first == 20L) && values[1] in 10..99) return Read(digits, j) // a year
            if (first in 1..9 && values[1] in 10..99 && (values[1] >= 60 || prev in CODES || get(j) in THINGS)) return withUnit(digits, j) ?: Read(digits, j)
        }
        if (parts.size >= 3 && 0L in values && digits.length <= 5) return Read(digits, j) // "eight zero eighty"
        return null
    }

    /** Round millions keep their word: "40 million". */
    fun large(j: Int, n: Long): String {
        for (word in listOf("billion", "million")) if (get(j - 1) == word && n % BIG.getValue(word) == 0L) return "${comma(n / BIG.getValue(word))} $word"
        return comma(n)
    }

    /** Money, per cent and k, which are written with a sign. */
    fun withUnit(number: String, from: Int): Read? {
        var figure = number
        var j = from
        var unit = get(j)
        var big = false
        if (unit in BIG && ' ' !in figure) { // "2.3 million dollars"
            figure = "$figure $unit"
            big = true
            unit = get(++j)
        }
        if (unit == "percent" && !big) return Read("$figure%", j + 1)
        if (unit == "k" && !big && ',' !in figure) return Read("${figure}k", j + 1)
        if (unit == "dollar" || unit == "dollars" || unit == "euro" || unit == "euros") {
            val sign = if (unit[0] == 'd') "$" else "€"
            j++
            val k = if (get(j) == "and") j + 1 else j
            val cents = cardinal(k, close = true) ?: get(k).takeIf { it.isNotEmpty() && it.length < 10 && it.all(Character::isDigit) }?.let { Number(it.toLong(), k + 1) }
            if (cents != null && cents.value < 100 && (get(cents.next) == "cent" || get(cents.next) == "cents") && '.' !in figure) {
                return Read("$sign$figure.${cents.value.toString().padStart(2, '0')}", cents.next + 1)
            }
            return Read("$sign$figure", j)
        }
        return if (big) Read(figure, j) else null
    }
}

private fun comma(n: Long) = n.toString().reversed().chunked(3).joinToString(",").reversed()

private fun phone(d: String) = when (d.length) {
    7 -> "${d.take(3)}-${d.drop(3)}"
    10 -> "${d.take(3)}-${d.substring(3, 6)}-${d.drop(6)}"
    11 -> "${d[0]}-${d.substring(1, 4)}-${d.substring(4, 7)}-${d.drop(7)}"
    else -> d
}

private fun suffixed(n: Int) = "$n" + if (n % 100 in 11..13) "th" else when (n % 10) { 1 -> "st"; 2 -> "nd"; 3 -> "rd"; else -> "th" }

/** :15 for "fifteen" and :05 for "oh five", or nothing when these can't be minutes. */
private fun minutes(parts: List<Part>): String = when {
    parts.size == 1 && parts[0].value in 10..59 -> ":${parts[0].value}"
    parts.size == 2 && parts[0].alone && parts[0].value == 0L && parts[1].value in 1..9 -> ":0${parts[1].value}"
    else -> ""
}

private val HAS_A_LETTER = Regex("[a-z]", RegexOption.IGNORE_CASE)

/** The text with its numbers written the way people type them. Names in [keep] ("Sector Seven") stay as they are. */
fun writeNumbers(text: String, keep: List<String> = emptyList()): String {
    val w = Words(text)
    val names = keep.filter(HAS_A_LETTER::containsMatchIn).flatMap { Regex("(?<![$W])${Regex.escape(it)}(?![$W])", RegexOption.IGNORE_CASE).each(text) }
    val out = StringBuilder()
    var done = 0
    var i = 0
    while (i < w.at.size) {
        if (names.any { w.at[i].start in it.start until it.end }) {
            i++
            continue
        }
        val got = w.read(i)
        if (got == null) {
            // Pass over the whole run, so that no half of something unclear is changed.
            i = maxOf(i + 1, if (Character.isDigit(w.low[i][0])) 0 else w.pieces(i).second)
            continue
        }
        var figure = got.text
        val start = w.at[i].start
        if (figure[0] in "$€" && start > 0 && text[start - 1] in "$€") figure = figure.drop(1)
        var before = text.substring(done, start)
        if (w.near[i] && w.get(i - 1, false) == "q") before = before.dropLast(2) + "Q" // "Q three"
        out.append(before).append(figure)
        done = w.at[got.next - 1].end
        i = got.next
    }
    return out.append(text, done, text.length).toString()
}
