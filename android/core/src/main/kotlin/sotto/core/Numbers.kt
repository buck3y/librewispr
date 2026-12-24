package sotto.core

// Ported from sotto/numbers.py: spoken numbers as people write them, by rule. "eighty dollars" -> "$80", "three thirty pm"
// -> "3:30 PM", "port eight zero eighty" -> "port 8080". English only.
//
// A wrong number is the worst mistake there is, because it looks right: "two eighty milligram pills" must never become 280.
// So a rule only acts where nothing else can be meant, and everything else stays in words, which is never wrong. The sentences
// that taught this are in tests/test_numbers.py. Keep the two in step: tools/parity.py compares them.

private fun counted(words: String, from: Int = 0, by: Int = 1) = words.split(" ").withIndex().associate { (i, w) -> w to (i + from) * by }
private fun set(words: String) = words.split(" ").toSet()

internal val ONES = counted("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen")
internal val TENS = counted("twenty thirty forty fifty sixty seventy eighty ninety", from = 2, by = 10)
private val BIG = mapOf("thousand" to 1000L, "million" to 1_000_000L, "billion" to 1_000_000_000L)
internal val FIRST = counted(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth", from = 1,
) + mapOf("twentieth" to 20, "thirtieth" to 30)
private val HUNDREDS = BIG.keys + "hundred"
private val PLURALS = set("ones twos threes fours fives sixes sevens eights nines tens twenties thirties forties fifties sixties seventies eighties nineties hundreds thousands teens somethings something odd")
private val MONTHS = set("january february march april may june july august september october november december")
private val LABEL = set("port error code room extension version page step chapter section gate route apartment")
private val CODES = LABEL + set("status pin number flight http suite zip") // no comma in the number that follows
private val SPELLED = set("port error code status pin number extension http zip password id") // and it may be read digit by digit
private val PHONE = set("phone call text reach cell mobile dial fax ring")
private val YEAR = set("in since by until from during before after early late mid year spring summer fall autumn winter") + MONTHS
private val CLOCK = set("at by until till")
private val BEFORE_NOON = CLOCK + set("around about before after and to or from between")
private val MEET = set("meet meeting call appointment lands landing leaves arrive arrives starts lesson standup session class interview lunch dinner breakfast tomorrow today tonight monday tuesday wednesday thursday friday saturday sunday")
private val PRICED = set(
    "pay paid pays price priced cost costs buy bought sell sold bid bidding sugar pressure rate average weight weighs weighed degrees stock stocks shares points score scored tip budget dollars dollar euros pounds worth " +
        "temperature oven bake heart pulse dose infusion pin room page",
)
/** Words that can follow a finished number. Anything else may belong to it: "the twenty third party", "in twenty thirty minutes". */
private val LITTLE = set(
    "of at and or to through for is was will would we i he she they it you in on with the from by as if because but so than then when that which who are were has had should can could may might must before after until " +
        "not no please thanks instead right okay sorry wait",
)
private val DOLLAR_THINGS = set("store stores tree general menu bill bills sign signs amount value figure figures")
private val DAY = set("weekend morning afternoon evening night deadline")
/** After a day with its month, more is safe: "June seventeenth due to delays". Not "June third quarter" or "June tenth anniversary". */
private val DAY_OF_MONTH = DAY + set(
    "due this these those just like about what there their its his her my your our how why where also now into here while since between during without against near via per except " +
        "does did do don't doesn't didn't can't won't isn't wasn't i'm i'll i've i'd we're we'll we've it's it'll that's there's he's she's they're they'll you're you'll let let's make makes need needs work works sounds looks seems means gives " +
        "falls came comes went goes going starting beginning ending sharp latest actually maybe probably hopefully ideally unless whether although though either already even still only too everyone everybody someone somebody nobody all",
)
private val NOT_A_PHONE = set("account order id ticket invoice serial tracking confirmation case")
private val PIECE = Regex("[A-Za-z]+(?:['’][a-z]+)?|\\p{Nd}[\\p{Nd},]*(?:\\.\\p{Nd}+)?|[^\\s\\p{Z}A-Za-z\\p{Nd}]+|[\\s\\p{Z}]+")
private val A_YEAR = Regex("(?:19|20)\\p{Nd}\\p{Nd}")

private fun isWordy(c: Char) = c.isLetter() || when (Character.getType(c)) {
    Character.DECIMAL_DIGIT_NUMBER.toInt(), Character.LETTER_NUMBER.toInt(), Character.OTHER_NUMBER.toInt() -> true
    else -> false
}

/** What to write, and the word that comes after it. An empty text: these words stay as they are. */
private class Read(val text: String, val next: Int)
private class Number(val value: Long, val next: Int)
/** [alone]: a digit said by itself. */
private class Part(val value: Long, val alone: Boolean)

/** The words of a text, each knowing whether it follows the one before directly: only a space or a hyphen between them. */
private class Words(val text: String) {
    val at = PIECE.each(text).filter { isWordy(it.text[0]) }
    val low = at.map { it.text.lowercase().replace('’', '\'') }
    val near = at.indices.map { i -> i > 0 && text.substring(at[i - 1].end, at[i].start).let { it == " " || it == "-" } }

    fun get(i: Int, close: Boolean = true) = if (i in at.indices && (!close || near[i])) low[i] else ""
    fun prev(i: Int) = if (i > 0 && near[i]) low[i - 1] else ""

    /** Does nothing follow at word i that could belong to the number before it? */
    fun free(i: Int, more: Set<String> = emptySet()) = get(i).let { it.isEmpty() || it in LITTLE || it in more }

    fun around(i: Int, before: Int, after: Int = 0) = low.subList(maxOf(0, i - before), minOf(low.size, i + after)).toSet()

    /** Is any of these said from word i up to word j? */
    fun has(some: Set<String>, i: Int, j: Int) = (i until minOf(j, low.size)).any { low[it] in some }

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
        while (true) {
            val part = if (end == i && get(i, close) == "a" && get(i + 1) in HUNDREDS) Number(1, i + 1) // "a hundred and fifty"
            else under100(end, close || end > i) ?: break
            var value = part.value
            var j = part.next
            if (get(j) == "hundred" && value in 1..99 && value % 10 != 0L) {
                value *= 100
                j++
                val rest = under100(if (get(j) == "and") j + 1 else j)
                if (rest != null && rest.value > 0 && get(rest.next) != "hundred") {
                    value += rest.value
                    j = rest.next
                }
            }
            val size = BIG[get(j)] ?: 1L
            if (size >= scale || value == 0L && size > 1) return null
            total += value * size
            end = if (size > 1) j + 1 else j
            scale = size
            if (size == 1L) break
            if (get(end) == "and") {
                val more = under100(end + 1)
                if (more != null && get(more.next) !in HUNDREDS) {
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
            if (out.isNotEmpty() && get(j) == "a") return out to j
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

    /** A day: "May twenty second", "the fifteenth". Not "twenty third parties", "the tenth floor" or "you may first want". */
    fun ordinal(i: Int): Read? {
        val before = prev(i)
        val month = before in MONTHS && (at[i - 1].text[0].isUpperCase() || before != "may" && before != "march")
        val day = if (month) DAY_OF_MONTH else DAY
        val a = get(i, false)
        val tens = TENS[a]
        val last = FIRST[get(i + 1)]
        if (tens != null && last != null && last < 10 && (month || before == "the") && free(i + 2, day)) return Read(suffixed(tens + last), i + 2)
        val first = FIRST[a] ?: return null
        val soFar = month && !(first == 1 && (get(i + 1) == "of" || get(i + 1) == "and")) // "in May first of all"
        return if ((soFar || before == "the" && first >= 10) && free(i + 1, day)) Read(suffixed(first), i + 1) else null
    }

    /** "one ninety two dot one sixty eight dot zero dot one" -> 192.168.0.1 */
    fun address(i: Int): Read? {
        val parts = ArrayList<String>()
        var j = i
        while (true) {
            val (some, k) = pieces(j)
            val part = digits(some)
            if (some.isEmpty() || part.trimStart('0').let { it.length > 3 || (it.toIntOrNull() ?: 0) > 255 }) return null
            parts += part
            j = k
            if (parts.size == 4) return Read(parts.joinToString("."), j)
            if (get(j) != "dot") return null
            j++
        }
    }

    /** Is a year likely after what comes before word i? "In", "since", "the summer of". */
    fun yearComes(i: Int) = prev(i) in YEAR || prev(i) == "of" && get(i - 2, false).let { it in YEAR || it in setOf("end", "beginning", "start", "class", "middle") }

    /** "ten to twenty dollars", "three or four pm". Empty for one that is better left in words: "two or three hundred dollars". */
    fun range(i: Int, first: Long, j: Int): Read? {
        val link = get(j)
        if (link != "to" && link != "or" && !(link == "and" && prev(i) == "between")) return null
        val (parts, k) = pieces(j + 1)
        if (parts.size != 1 || !near[j + 1] || get(j + 1) == "a") return null
        val second = parts[0].value
        // "two or three hundred", "one hundred to two hundred thousand": is it two, or two hundred?
        for (size in listOf(setOf("hundred"), BIG.keys)) if (has(size, j + 1, k) && !has(size, i, j) && (size.size > 1 || first < 10)) return Read("", k)
        if (first in 1900..2039 && second in 1900..2039 && yearComes(i) && free(k)) return Read("$first $link $second", k)
        val half = halfDay(k)
        if (half.text.isNotEmpty() && first in 1..12 && second in 1..12) return Read("$first $link $second ${half.text}", half.next)
        val unit = get(k)
        if (unit == "percent") return Read("${comma(first)} $link ${comma(second)}%", k + 1)
        if (unit == "dollars" || unit == "euros") {
            val sign = if (unit == "dollars") "$" else "€"
            return Read("$sign${comma(first)} $link $sign${comma(second)}", k + 1)
        }
        if (maxOf(first, second) >= 10 && first < second && unit !in PLURALS && unit !in FIRST) return Read("${comma(first)} $link ${comma(second)}", k)
        return Read("", k)
    }

    /** How to write what is said at word i. Null: this one word stays as it is. */
    fun read(i: Int): Read? {
        ordinal(i)?.let { return it }
        val word = low[i]
        val prev = prev(i)
        if (Character.isDigit(word[0])) return if (prev in YEAR && A_YEAR.matches(word)) null else withUnit(at[i].text, i + 1) // already in figures: only what belongs to them is missing. "In 1990 dollars"
        if (word in HUNDREDS) { // "a couple hundred and fifty"
            var j = i + 1
            while (get(j).let { it in ONES || it in TENS || it == "and" || it in HUNDREDS }) j++
            return Read("", j)
        }
        val (parts, j) = pieces(i)
        if (parts.isEmpty()) return null
        // A capital in the middle of a sentence: "Ocean's Eleven", "the Forty Niners".
        if (at[i].text[0].isUpperCase() && at[i].text != "A" && text.substring(0, at[i].start).trimEnd().lastOrNull()?.let(::isWordy) == true) return Read("", j)
        val first = parts[0].value
        address(i)?.let { return it }
        val after = get(j)
        if (prev == "point" || after.endsWith("'s") && after.dropLast(2).let { it in ONES || it in TENS || it in HUNDREDS }) return Read("", maxOf(j, i + 1)) // "point five percent", "twenty eleven's"
        if (has(BIG.keys, i, j) && text.startsWith(", ", at[j - 1].end)) {
            val (more, end) = pieces(j)
            if (more.isNotEmpty() && has(HUNDREDS, j, end)) return Read("", end) // "eight thousand, four hundred dollars"
        }
        if (parts.size == 1) {
            // "a hundred", and "a hundred and fifty pound man", who would lose his "a"
            if (word == "a" && (j == i + 2 || !(free(j) || after.endsWith("s") || after == "percent" || after == "people"))) return Read("", j)
            range(i, first, j)?.let { return it }
            if (after == "point") {
                val point = decimal(j)
                val k = point.next
                val sure = first != 1L || prev in setOf("is", "version", "about", "around", "to", "of") && free(k) || get(k).let { it.isEmpty() || it == "percent" || it == "k" || it in BIG } // not "at one point five people left"
                if (point.text.isNotEmpty() && sure) return withUnit("$first.${point.text}", k) ?: Read("$first.${point.text}", k)
            }
        }
        val half = halfDay(j)
        val minutes = minutes(parts.drop(1))
        if (first in 1..12 && half.text.isNotEmpty() && (minutes.isNotEmpty() || parts.size == 1) && (first > 1 || minutes.isNotEmpty() || prev in BEFORE_NOON)) {
            return Read("$first$minutes ${half.text}", half.next)
        }
        if (first in 1..12 && minutes.isNotEmpty() && (minutes.drop(1) in setOf("15", "30", "45") || minutes[1] == '0') && prev in CLOCK && free(j) &&
            around(i, 10, 6).any { it in MEET } && around(i, 25, 25).none { it in PRICED }
        ) return Read("$first$minutes", j) // "let's meet at three thirty", but not "bake it at four fifteen"
        return if (parts.size == 1) single(i, j, first, prev) else several(i, j, parts, prev)
    }

    /** The figures after "point" at word j. */
    fun decimal(j: Int): Read {
        var k = j + 1
        var digits = ""
        while (true) {
            val d = get(k)
            digits += if (d == "oh" || d == "o") 0 else ONES[d]?.takeIf { it < 10 } ?: break
            k++
        }
        if (digits.isEmpty()) under100(k)?.let { return Read(it.value.toString(), it.next) }
        return Read(digits, k)
    }

    fun single(i: Int, j: Int, n: Long, prev: String): Read? {
        val after = get(j)
        if (after in FIRST || after in PLURALS || (after == "by" || after == "on") && get(j + 1) in PLURALS) return Read("", j) // "a twenty second clip", "the nineteen eighties", "twenty two by fours"
        if (n < 10 && prev in LABEL || n < 5 && prev == "q") return Read("$n", j)
        var figure = if (prev in CODES) "$n" else comma(n)
        val start = low.subList(i, minOf(i + 2, low.size))
        if (n in 1001..2039 && start == listOf("one", "thousand") && yearComes(i) && free(j)) return Read("$n", j) // "in one thousand nine hundred and eleven"
        if (n in 1901..2039 && n != 2000L && (start == listOf("two", "thousand") || start == listOf("nineteen", "hundred")) && prev !in CODES) {
            if (yearComes(i) && free(j)) return Read("$n", j) // "in two thousand and eight"
            if (!(after.endsWith("s") || after == "people" || after == "percent")) return Read("", j) // "the two thousand sixteen election"
        }
        for (word in listOf("billion", "million")) { // round ones keep their word
            if (get(j - 1) == word && n % BIG.getValue(word) == 0L) {
                figure = "${comma(n / BIG.getValue(word))} $word"
                break
            }
        }
        return withUnit(figure, j) ?: if (n >= 10) Read(figure, j) else null
    }

    /** Numbers one after the other are a code, a year or a phone number, or they have nothing to do with each other: "six ninety year old patients". */
    fun several(i: Int, j: Int, parts: List<Part>, prev: String): Read {
        val values = parts.map { it.value }
        val digits = digits(parts)
        val first = values[0]
        val after = get(j)
        if ((values == listOf(24L, 7L) || values == listOf(50L, 50L)) && free(j)) return Read(values.joinToString("/"), j)
        if (prev == "python" && values.size == 2 && (first == 2L || first == 3L)) return Read("$first.${values[1]}", j)
        if (parts.all { it.alone } && !(digits[0] == '1' && digits in "1234567890")) { // not somebody counting
            if (after == "dash" && values.size >= 3) {
                val (more, end) = pieces(j + 1)
                if (more.size >= 3 && more.all { it.alone }) return Read("$digits-${digits(more)}", end)
            }
            val near = around(i, 8)
            if ((values.size == 7 || values.size == 10 || values.size == 11) && digits[0] != '0' && near.none { it in NOT_A_PHONE } && (near.any { it in PHONE } || values.size > 7 || "number" in near)) {
                return Read(phone(digits), j)
            }
            val named = prev in SPELLED || prev in setOf("is", "was", "to") && get(i - 2, false) in SPELLED || prev == "room" && 0L in values
            if (values.size >= 7 || values.size >= 3 && free(j) && named) return Read(digits, j)
            if (values.size == 3 && (first == 4L || first == 5L) && values[1] == 0L && (prev in setOf("a", "returns", "returned", "gives", "get", "got") || after.startsWith("error"))) return Read(digits, j) // "a four oh three"
            return Read("", j)
        }
        if (prev in setOf("port", "error", "code", "status", "http", "extension", "pin") && free(j)) return Read(digits, j)
        if (values.size == 2) {
            val second = values[1]
            if ((first == 19L || first == 20L) && second in 10..99 && yearComes(i) && free(j)) return Read(digits, j)
            if (first in 1..9 && ((after == "error" || after == "errors") && digits.length < 5 && digits.toInt() in 400..599 || after in setOf("pixels", "pixel", "px") && second > 20 && second % 10 != 0L)) return Read(digits, j)
        }
        return Read("", j)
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
        if (unit == "k" && !big && ',' !in figure && get(j + 1).let { it !in ONES && it !in TENS }) return Read("${figure}k", j + 1) // not "row three, k two together"
        val one = unit == "dollar" || unit == "euro"
        val more = unit == "dollars" || unit == "euros"
        if (one && get(j + 1).let { it in DOLLAR_THINGS || it.endsWith("s") } || more && text.getOrNull(at[j].end).let { it == '\'' || it == '’' }) return Read("", j) // "three dollar bills", "forty dollars' worth"
        if (one || more) {
            val sign = if (unit[0] == 'd') "$" else "€"
            j++
            val k = if (get(j) == "and") j + 1 else j
            val cents = cardinal(k, close = true) ?: get(k).takeIf { it.isNotEmpty() && it.length < 10 && it.all(Character::isDigit) }?.let { Number(it.toLong(), k + 1) }
            if (cents != null && cents.value < 100 && (get(cents.next) == "cent" || get(cents.next) == "cents") && '.' !in figure && !big && ' ' !in figure) {
                return Read("$sign$figure.${cents.value.toString().padStart(2, '0')}", cents.next + 1)
            }
            return Read("$sign$figure", j)
        }
        return if (big) Read(figure, j) else null
    }
}

private fun digits(parts: List<Part>) = parts.joinToString("") { it.value.toString() }

private fun comma(n: Long) = n.toString().reversed().chunked(3).joinToString(",").reversed()

private fun phone(d: String) = when (d.length) {
    7 -> "${d.take(3)}-${d.drop(3)}"
    10 -> "${d.take(3)}-${d.substring(3, 6)}-${d.drop(6)}"
    else -> "${d[0]}-${d.substring(1, 4)}-${d.substring(4, 7)}-${d.drop(7)}"
}

private fun suffixed(n: Int) = "$n" + if (n % 100 in 11..13) "th" else when (n % 10) { 1 -> "st"; 2 -> "nd"; 3 -> "rd"; else -> "th" }

/** :15 for "fifteen" and :05 for "oh five", or nothing when these can't be minutes. */
private fun minutes(parts: List<Part>): String = when {
    parts.size == 1 && parts[0].value in 10..59 -> ":${parts[0].value}"
    parts.size == 2 && parts[0].alone && parts[0].value == 0L && parts[1].value in 1..9 -> ":0${parts[1].value}"
    else -> ""
}

private val OWNS = Regex("['’]s(?![$W])")
private val NOT_A_DIGIT = Regex("\\P{Nd}")

/** Every number in a text as bare digits, however it was said: "four twenty nine" -> 429. */
internal fun saidNumbers(text: String): List<String> {
    val w = Words(OWNS.replace(text, ""))
    val out = ArrayList<String>()
    var i = 0
    while (i < w.at.size) {
        val (parts, j) = w.pieces(i)
        out += if (parts.isEmpty()) NOT_A_DIGIT.replace(w.low[i], "") else digits(parts)
        i = maxOf(j, i + 1)
    }
    return out.filter(String::isNotEmpty)
}

/** Every "seventeenth" and "twenty first" in a text as digits, whatever it may mean there. */
internal fun saidDays(text: String): Set<String> {
    val w = Words(text)
    return w.at.indices.flatMap { i -> FIRST[w.get(i, false)]?.let { listOf("$it", "${(TENS[w.prev(i)] ?: 0) + it}") }.orEmpty() }.toSet()
}

private val HAS_A_LETTER = Regex("[a-z]", RegexOption.IGNORE_CASE)
private val JOINS = set("over by to or and versus")

/** The text with its numbers written the way people type them. Names in [keep] ("Sector Seven") stay as they are. */
fun writeNumbers(text: String, keep: List<String> = emptyList()): String {
    val w = Words(text)
    val names = keep.filter(HAS_A_LETTER::containsMatchIn).flatMap { Regex("(?<![$W])${Regex.escape(it)}(?![$W])", RegexOption.IGNORE_CASE).each(text) }
    val out = StringBuilder()
    var done = 0
    var i = 0
    var left = 0 // the word after the last number that stayed in words
    while (i < w.at.size) {
        if (names.any { w.at[i].start in it.start until it.end }) {
            i++
            continue
        }
        var got = w.read(i)
        if (got != null && left > 0 && i == left + 1 && w.near[i] && w.get(left) in JOINS) got = Read("", got.next) // "one forty over ninety": all of it in words, or none
        val next = got?.next ?: (i + 1)
        if (got != null && got.text.isEmpty()) left = next
        if (got != null && got.text.isNotEmpty()) {
            var figure = got.text
            val start = w.at[i].start
            var end = w.at[next - 1].end
            if (figure[0] in "$€" && start > 0 && text[start - 1] in "$€") figure = figure.drop(1)
            var before = text.substring(done, start)
            if (w.prev(i) == "q") before = before.dropLast(2) + "Q" // "Q three"
            if (figure.endsWith("M") && text.startsWith(". ", end) && text.getOrNull(end + 2)?.isLowerCase() == true) end++ // "six p.m. and"
            out.append(before).append(figure)
            done = end
        }
        i = maxOf(next, i + 1)
    }
    return out.append(text, done, text.length).toString()
}
