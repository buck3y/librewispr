package sotto.core

// Ported from sotto/text.py: from a cleaned-up transcript to finished text, with and without a clean-up model.
// Keep the two in step: tools/parity.py compares them.

private const val S = "\\s\\p{Z}" // Python's \s: every kind of blank, also on Java
private const val END = "(?![$W])" // Python's \b, after a word character
private const val BOUND = "(?:(?<=[$W])(?![$W])|(?<![$W])(?=[$W]))" // Python's \b, anywhere

// "So do I", "so did Tom" and "so far" mean something.
private const val SO_MEANS = "(?!(?:am|are|is|was|were|be|far|much|many|long|good|bad|sorry|and so)$END|(?:do|did|does|can|could|would|will|have|has|had|should)$END(?! (?:i|you|he|she|it|we|they) [$W]+ [$W]))"
private val OPENER = Regex(
    "^(?:(?:ok(?:ay)?|alright|all right|right|well|oh|yeah|um+|uh+)[,.]? ){0,2}(?:and )?so,? " + SO_MEANS +
        "(?=(?:i|i'm|i've|we|we're|you|he|she|they|there|can|could|would|do|did|the|this|my|our|for|what [$W]+|how [$W]+|when [$W]+|let's|please|make)$END)" +
        "|^(?:ok(?:ay)?|alright|all right)[,.] (?=(?:can|could|would|please|make|write|add|remove|change|open|run|create|fix|for)$END)",
    RegexOption.IGNORE_CASE,
)

private fun String.capital() = take(1).uppercase() + drop(1)
private fun String.isBig() = firstOrNull()?.isUpperCase() == true

/** Both words together are never more than a run-up: "Right, so quarterly numbers for Q3". A single "okay" or "right" can be an answer. */
private val RUN_UP = Regex(
    "^(?:(?:um+|uh+),? )*+(?:ok(?:ay)?|alright|all right|right|well),? (?:ok(?:ay)?,? )?so,? $SO_MEANS(?=[$W])|^so,? (?=(?:good news|bad news|(?:a )?quick (?:update|note|question|heads))$END)",
    RegexOption.IGNORE_CASE,
)

/** "Okay, so machen wir das" means something, so be sure that it's English. */
private fun runUp(t: String) = RUN_UP.find(t)?.takeIf { m ->
    val rest = t.substring(m.range.last + 1).words().take(12)
    rest.size > 2 && isEnglish(rest.joinToString(" ")) && rest.any { it.lowercase() in ENGLISH }
}

/** "Okay, so can you…" -> "Can you…". Only at the very start, and only before words that can begin the sentence by themselves. */
fun dropOpener(t: String): String {
    val m = OPENER.find(t) ?: runUp(t) ?: return t
    val rest = t.substring(m.range.last + 1)
    return if (t.isBig()) rest.capital() else rest
}

private val GREETED = Regex(
    "^((?:hi|hey|hello|morning|good (?:morning|afternoon|evening))(?: (?!so$END|okay$END|right$END)\\p{L}[$W'-]*){0,2}), (?:ok(?:ay)?,? )?so,? $SO_MEANS(?=[$W])", RegexOption.IGNORE_CASE,
)
private val START = Regex(
    "^so,? (?=(?:hi|hey|hello|good news|bad news|(?:a )?quick (?:update|note|question|one|heads)|meeting notes|regarding|first|today|tomorrow|yesterday|just|[A-Z][a-z]+,)$BOUND)", RegexOption.IGNORE_CASE,
)
private val SMALL_NAME = Regex("^[a-z]+,")
private const val EDGE_OF_SENTENCE = "(?:^|(?<=[.!?:] )|(?<=\n))"
private val TALK = Regex(
    "$EDGE_OF_SENTENCE(?:(?:ok(?:ay)?|right|alright|yeah|oh|well),? (?:ok(?:ay)?,? )?so,? $SO_MEANS|so,? (?:ok(?:ay)?|right|yeah), |" +
        "so (?:ok(?:ay)?),? (?=(?:i|i'm|we|we're|can|could|please|let's)$END)|oh,? and |(?:and )?oh,? right,? )(?=[$W])",
    RegexOption.IGNORE_CASE,
)
private const val MANY = "(?:\\p{Nd}|\\$|(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[$W]+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|a (?:hundred|thousand|million|couple|few))$END(?! (?:of the|different|other)))"
private const val HEDGE = "(?:maybe|probably|about|around|really|super|literally|at least)$END"
private val LIKE = Regex(
    "(?<![$W])(for|at|in|than|with|takes?|took|got|have|has|had|need|costs?|spent)(,?) like,? (?=$MANY|$HEDGE)|, like,? (?=$HEDGE|(?:i can|it's the)$END)", RegexOption.IGNORE_CASE,
)
private val YEAH = Regex(", so,? yeah(?=[.!?]?[$S]*$)|(?<=[$W]), so,? yeah(?=, [$W])", RegexOption.IGNORE_CASE)
private val MEAN = Regex("(?<![$W])(and|but|so|because),? i mean,? (?=(?:i|he|she|we|they|there|i'm|he's|she's|we're|they're|you're|it's)$END,? [$W])", RegexOption.IGNORE_CASE)
private val AND_OH = Regex("(?<![$W])(and|but),? oh,?(?: right,?)? (?=[$W])", RegexOption.IGNORE_CASE)

/**
 * What people say to get going, or while they think: "Okay, so", "oh and", "for like three months". Only where it can't mean
 * anything. [start]: this is the beginning of a dictation. In the middle of one, "okay, so" may answer what was before.
 */
fun dropFillers(said: String, start: Boolean = true): String {
    if (!isEnglish(said)) return said
    var t = said
    if (start) {
        t = dropOpener(t)
        GREETED.find(t)?.let { t = "${it.groupValues[1]}, ${t.substring(it.range.last + 1)}" }
        START.find(t)?.let { m ->
            val rest = t.substring(m.range.last + 1)
            if (t.isBig()) t = rest.capital() else if (!t[0].isLowerCase() || !SMALL_NAME.containsMatchIn(rest)) t = rest
        }
    }
    val out = StringBuilder()
    var done = 0
    for (m in TALK.each(t)) {
        if (m.start == 0 && !start) continue
        out.append(t, done, m.start)
        done = m.end
        if (m.text.isBig()) out.append(t[done++].uppercase())
    }
    t = out.append(t, done, t.length).toString()
    t = LIKE.swap(t) { if (it.group(1) != null) "${it.group(1)}${it.group(2)} " else ", " }
    t = MEAN.swap(AND_OH.swap(t) { "${it.group(1)} " }) { "${it.group(1)} " }
    return YEAH.swap(t) { if (t.getOrNull(it.end()) == ',') ", so" else "" }.replace(", so, ", ", so ")
}

private const val NAMED = "(?:py|js|ts|tsx|jsx|json|csv|md|txt|ya?ml|toml|pdf|html|css|sh|xlsx|docx|png|jpe?g|svg|go|rs|java|rb|php|cpp|log|lock|cfg|ini|sql|xml|com|org|io|dev|ai)"
/** What can't be the first half of a name: small words, and what people do with a file ("edit dot js files"). */
private const val NOT_A_NAME = "(?!(?:a|an|the|this|that|these|those|to|of|in|on|at|for|with|and|or|not|no|any|all|every|each|one|two|as|is|are|was|be|by|from|into|via|will|would|should|must|can|could|may|might|my|your|our|their|his|her|its|" +
    "i|we|they|you|it|which|leading|trailing|double|single|instead|between|before|after|when|if|character|sign|symbol|prefix|key|word|like|has|have|use|uses|using|add|put|type|write|replace|remove|rename|edit|open|create|" +
    "delete|check|commit|upload|download|load|read|save|export|import|convert|find|see|show|send|copy|move|run|learn|love|ignore|include|exclude|only|some|many|other|new|old)$END)"
private const val THING = "(?:file|function|variable|column|folder|field|method|class|called|named|table|script|test|module|branch|key|parameter|argument|constant|package|import|def)"
private const val SECOND_HALF = "(?!(?:instead|between|before|after|when|if|is|are|and|or|in|with|has|have|character|sign|symbol|names?)$END)[$W]+"
/** Only where a name is meant: "I like underscore names". */
private val UNDERSCORES = Regex("(?<![$W-])$NOT_A_NAME([$W]+)((?: underscore $SECOND_HALF)+)$END(?= dot $NAMED$END| ${THING}s?$END)", RegexOption.IGNORE_CASE)
private val NAMED_THING = Regex(
    "(?<![$W])($THING (?:called |named )?)(?!(?:a|an|the|with|and|or|in|has|is|called|named)$END)([$W]+)((?: underscore $SECOND_HALF)+)$END", RegexOption.IGNORE_CASE,
)
private val DOT_ENV = Regex("(?<![$W])dot env$END(?! dot$END)", RegexOption.IGNORE_CASE)
private val FILE = Regex("(?<![$W.])$NOT_A_NAME([$W][$W-]*) dot ($NAMED)$END(?! dot$END)", RegexOption.IGNORE_CASE)

/** File names as they are said: "guest underscore list dot csv" -> guest_list.csv. Small models lose the underscore. */
fun spelled(said: String): String {
    if (!isEnglish(said)) return said
    var t = UNDERSCORES.swap(said) { it.group(1) + it.group(2).replace(" underscore ", "_") }
    t = NAMED_THING.swap(t) { it.group(1) + it.group(2) + it.group(3).replace(" underscore ", "_") }
    t = DOT_ENV.replace(t, ".env")
    return FILE.swap(t) { "${it.group(1)}.${it.group(2).lowercase()}" }
}

/** Spoken numbers as people type them, in English. */
fun figures(t: String, words: List<String> = emptyList()) = if (isEnglish(t)) writeNumbers(t, words) else t

// --- snippets ---------------------------------------------------------------------------------------------------------------

/** Say [trigger], get [text]. */
class Snippet(val trigger: String, val text: String, val id: Long = 0)

private val TRIGGER_WORD = Regex("[$W']+")

fun expandSnippets(said: String, snippets: List<Snippet>): String {
    var text = said
    for (s in snippets.sortedByDescending { it.trigger.length }) {
        val words = TRIGGER_WORD.each(s.trigger)
        if (words.isEmpty()) continue
        val rx = words.joinToString("[$S,.\\-]+") { Regex.escape(it.text) }
        if (Regex("[^$W]*$rx[^$W]*", RegexOption.IGNORE_CASE).matches(text)) return s.text
        text = Regex("(?<![$W])$rx(?![$W])", RegexOption.IGNORE_CASE).replace(text, Regex.escapeReplacement(s.text))
    }
    return text
}

// --- with a clean-up model ----------------------------------------------------------------------------------------------------

private val GAPS = Regex("[$S]+")
private fun String.words() = split(GAPS).filter(String::isNotEmpty)

private val SENTENCE_END = Regex("(?<=[.!?\\u3002\\uff01\\uff1f])[$S]+")

/** A long transcript in parts that a clean-up model can handle, cut between sentences. */
fun blocks(raw: String, most: Int = 260): List<String> {
    if (raw.words().size <= most) return listOf(raw)
    val out = ArrayList<String>()
    var now = emptyList<String>()
    for (sentence in raw.split(SENTENCE_END)) {
        var words = sentence.words()
        while (words.size > most) { // no punctuation at all
            val room = most - now.size
            out += (now + words.take(room)).joinToString(" ")
            words = words.drop(room)
            now = emptyList()
        }
        if (now.isNotEmpty() && now.size + words.size > most) {
            out += now.joinToString(" ")
            now = emptyList()
        }
        now = now + words
    }
    return if (now.isEmpty()) out else out + now.joinToString(" ")
}

private val CONTINUES = Regex(
    "^[^$W]*(?:(?:um|uh|and|oh|so|or|but)[^$W]+)*(?:scratch|strike|delete that|no(?![$W])|wait|actually|sorry|i mean|never ?mind|" +
        "second|third|fourth|fifth|next|finally|last(?:ly)?(?![$W])|number [$W]+|bullet|new (?:line|paragraph))",
    RegexOption.IGNORE_CASE,
)

/** Does this stretch of speech correct, or continue a list from, the one before it? */
fun dependsOnPrevious(raw: String) = CONTINUES.find(raw) != null

private val ENDS_IN_LIST = Regex("(?:^|\n)(?:\\p{Nd}+\\.|-) [^\n]*$")
private val STARTS_LIST = Regex("^(?:\\p{Nd}+\\.|-) ")

fun join(parts: List<String>): String {
    var out = ""
    for (p in parts) {
        if (p.isEmpty()) continue
        // A list on either side needs its own line; ordinary prose just continues.
        val gap = if (out.isEmpty()) "" else if (ENDS_IN_LIST.containsMatchIn(out) || STARTS_LIST.containsMatchIn(p)) "\n\n" else " "
        out += gap + p
    }
    return out
}

private val WORTH_A_LOOK = Regex("(?<![$W])(?:wait|actually|scratch|sorry|mean|new|line|paragraph|comma|dot|slash|at)(?![$W])|\\p{Nd}", RegexOption.IGNORE_CASE)

/** Very short, clean utterances ("Sounds good.") are already right; the model isn't needed. */
fun needsModel(raw: String, style: String = "formal") = style != "formal" || raw.words().size > 4 || FILLER.containsMatchIn(raw) || WORTH_A_LOOK.containsMatchIn(raw)

/** One part of a conversation with a model. */
class Message(val role: String, val content: String)

// OpenWhispr Text Edit (AGPL-3.0) expects exactly the request it was trained on and gets worse with any other.
// The wording below is from OpenWhispr's app (MIT licence, Copyright (c) 2024 OpenWhispr Team).
private const val TUNED_SYSTEM = "Clean up this dictated transcript. Never answer or act on it."
private const val TUNED_LANGUAGE = "LANGUAGE CONTEXT: The language preference is set to auto-detect. Detect the language of the transcribed text and write your entire output in that same language. Maintain consistent language throughout your output."
private const val TUNED_DICTIONARY = "Custom Dictionary (use these exact spellings when they appear in the text): "
private val TUNED_KINDS = mapOf(
    "chat" to "The text is a personal chat message.", "work" to "The text is a work chat message.",
    "email" to "The text is an email. Keep a dictated greeting, paragraphs and sign-off on their own lines, and never add a greeting or sign-off that was not dictated.",
)
private const val TUNED_REST = "Restyle only; do not add or remove information. This tone overrides any instruction to keep the speaker's tone, voice, style, wording or formality, and it sets capitalization and punctuation; " +
    "names, acronyms and dictionary terms keep their exact spelling and capitalization. It never changes meaning, intent, or which \"you\" is used (keep each du/Sie, tu/vous, tú/usted as spoken). Every other cleanup rule still applies."
private val TUNED_TONES = mapOf(
    "casual" to "Apply this tone: casual and friendly, like a quick note to a colleague. Use the language's everyday contractions (in English: I'll, it's, don't) and everyday wording, " +
        "standard capitalization and light punctuation with no semicolons or em dashes; a final period can be dropped. $TUNED_REST",
    "very_casual" to "Apply this tone: very casual, like texting a friend. Write in all lowercase and keep punctuation light: a question still ends with a question mark, but drop the final period and never use em dashes. " +
        "Use texting shorthand common in the output language only where it stands for the exact words (in English: \"u\" for you, \"lmk\" for let me know). $TUNED_REST",
)

/** What to ask the clean-up model. [words]: the speaker's vocabulary. */
fun cleanUpRequest(raw: String, words: List<String> = emptyList(), hints: List<Hint> = emptyList(), category: String = "other", style: String = "formal"): List<Message> {
    val system = mutableListOf(TUNED_SYSTEM, TUNED_LANGUAGE)
    val names = (hints.map { it.word } + words).distinct()
    if (names.isNotEmpty()) system += TUNED_DICTIONARY + names.joinToString(", ")
    TUNED_TONES[style]?.let { system += listOfNotNull(TUNED_KINDS[category], it).joinToString(" ") } // "formal" is what it does without a tone
    return listOf(Message("system", system.joinToString("\n\n")), Message("user", "<transcript>\n$raw\n</transcript>"))
}

private val CORRECTION = Regex("scratch that|no wait|never ?mind|i mean|actually|sorry|start over|delete that|strike that", RegexOption.IGNORE_CASE)
private val NUMBER_WORD = Regex(
    "(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[$W]+teen|[$W]+ty|hundred|thousand|million|" +
        "point|dot|slash|dash|percent|dollars?|am|pm|first|second|third|fourth|fifth|[^$W]*\\p{Nd}.*)",
)
private val PLAIN_WORD = Regex("[a-z0-9']+")
private fun norm(t: String) = PLAIN_WORD.each(t.lowercase().replace('’', '\'')).map { it.text }

/** False when the model answered, summarised or invented instead of cleaning up. */
fun plausible(raw: String, clean: String, vocabulary: List<String> = emptyList()): Boolean {
    val r = norm(raw)
    val c = norm(clean)
    if (r.isEmpty()) return c.isEmpty()
    if (c.isEmpty()) return r.count { !FILLER.matches(it) } <= 3
    if (c.size > r.size * 1.35 + 6) return false
    if (r.size >= 14 && c.size < r.size * (if (CORRECTION.containsMatchIn(raw)) 0.2 else 0.45)) return false
    val known = r.toSet() + norm(vocabulary.joinToString(" "))
    val joined = r.joinToString("")
    return c.count { it !in known && it !in joined && !NUMBER_WORD.matches(it) } <= maxOf(2.0, c.size * 0.3)
}

private val CHANGED_MIND = Regex(
    "(?<![$W])(?:no|nope|wait|actually|sorry|scratch|make (?:it|that)|rather|instead|correction|i mean|or (?:maybe|no)|let me|never ?mind)(?![$W])", RegexOption.IGNORE_CASE,
)
private val EMPTY = (
    "about actually again alright also basically been could does doing guess have honestly just kind kinda know like literally mean maybe okay please pretty probably really right should some something " +
        "sort stuff that their them then there these they thing things think this those very want well were what when where which will with would yeah your"
    ).split(" ").toSet()

private val SIGNS = (
    "underscore slash backslash dash hyphen dot point comma period colon semicolon quote quotes unquote bracket brackets parenthesis parentheses brace braces equals plus minus star asterisk " +
        "tilde hash hashtag percent dollar dollars euro euros cent cents ampersand caret pipe space tab line paragraph bullet newline capital capitals caps lowercase uppercase letter exclamation question mark stop " +
        "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth zero double triple half quarter noon midnight number"
    ).split(" ").toSet() + FIRST.keys + TENS.keys + ONES.keys

/** Words with a meaning that were said and are gone, although the speaker didn't change their mind around there. Not those that became a sign or a figure. */
fun lost(raw: String, clean: String): List<String> {
    val said = norm(raw)
    val typed = norm(clean)
    val kept = typed.map { it.take(5) }.toSet()
    val joined = typed.joinToString("")
    val turns = CHANGED_MIND.each(raw).map { norm(raw.substring(0, it.start)).size }
    return said.filterIndexed { i, w ->
        w.length >= 4 && w.all { it in 'a'..'z' } && w !in EMPTY && w !in SIGNS && !NUMBER_WORD.matches(w) && w.take(5) !in kept && w !in joined && turns.none { i in it - 12..it + 4 }
    }
}

private val ROUGHLY = Regex(
    "(?<![$W])(?:half|quarter|past|point|dozen|noon|midnight|hundred|thousand|grand|k|million|billion|double|triple|twice|[$W]+(?:ties|teens)|percent)$END", RegexOption.IGNORE_CASE,
)
private val TO_THE_HOUR = Regex(
    "(?<![$W])(?:five|ten|twenty|twenty five) to (?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)$END", RegexOption.IGNORE_CASE,
)
private val FIGURE = Regex("\\p{Nd}[\\p{Nd},.:]*")

/** Numbers of two digits or more that were typed but not said. The worst mistake there is: it looks right, and nobody checks it. */
fun invented(raw: String, clean: String): List<String> {
    val typed = writeNumbers(raw)
    if (!isEnglish(raw) || ROUGHLY.containsMatchIn(typed)) return emptyList() // "half past three", "a dozen": there's too much to work out
    val said = saidNumbers(typed)
    val days = saidDays(raw)
    val row = said.joinToString("")
    val toTheHour = TO_THE_HOUR.containsMatchIn(raw)
    return FIGURE.each(clean).map { it.text }.filter { n ->
        val d = n.removeSuffix(":00").filter(Character::isDigit)
        !(toTheHour && ':' in n) && // "ten to six" is 5:50
            d.length > 1 && d !in row && d !in days && !(d.endsWith("000") && d.dropLast(3) in said) // "a budget of 58", after two sums in thousands, may well be 58,000
    }.map { it.trimEnd('.', ',', ':') }
}

private val TAG = Regex("</?transcript>")
private val DASH = Regex("[$S]*\\u2014[$S]*")
private val LAST_STOP = Regex("(?<!\\.)\\.$")
private val STOP_INSIDE = Regex("[.!?][$S]")

/** What the model wrote, without its habits. */
fun tidyAnswer(clean: String, style: String = "formal"): String {
    val t = DASH.replace(TAG.replace(clean, "").trim(), ", ").replace("`", "")
    // Small models follow the wording of a style but forget its last full stop.
    return if (style == "very_casual" || style == "casual" && '\n' !in t && !STOP_INSIDE.containsMatchIn(t)) LAST_STOP.replace(t, "") else t
}

/** The answer of the clean-up model if it can be trusted, or null. */
fun checked(raw: String, answer: String, vocabulary: List<String> = emptyList(), style: String = "formal"): String? =
    tidyAnswer(answer, style).takeIf { plausible(raw, it, vocabulary) && invented(raw, it).isEmpty() && lost(raw, it).size < 3 }

/** What to ask a clean-up model. The instructions come in two parts, because reading them takes time and the first one rarely changes. */
class Question(val instructions: String, val more: String, val said: String, val most: Int) {
    companion object {
        /** The instructions for this person, up to where a dictation can add to them. */
        fun instructions(personal: Personal): String {
            val names = stable(personal)
            return cleanUpRequest("", names)[0].content
        }

        private fun stable(personal: Personal) = personal.relevant("").sortedBy(String::lowercase)

        fun about(raw: String, personal: Personal, named: List<String>, hints: List<Hint>, category: String = "other", style: String = "formal"): Question {
            val names = stable(personal)
            // Someone with a large dictionary: names that are in this text come after the forty that are always there.
            val low = raw.lowercase()
            val also = (hints.map { it.word } + named.filter { it.lowercase() in low }).distinct() - names.toSet()
            val lead = if (names.isEmpty()) "\n\n$TUNED_DICTIONARY" else ", "
            val tone = TUNED_TONES[style]?.let { "\n\n" + listOfNotNull(TUNED_KINDS[category], it).joinToString(" ") }.orEmpty()
            return Question(instructions(personal), (if (also.isEmpty()) "" else lead + also.joinToString(", ")) + tone, "<transcript>\n$raw\n</transcript>", raw.words().size * 3 + 80)
        }
    }
}

/**
 * From what was heard to finished text, after `Client.clean` in sotto/client.py for a small model or none.
 * @property tidy false: only the dictionary and the snippets
 * @property tools this goes into a terminal or an AI chat: write the names of tools as they are written
 * @property ask the clean-up model. Null as its answer: it can't, or not in time, and the rules do it alone
 */
class Finisher(
    private val personal: Personal,
    private val snippets: List<Snippet> = emptyList(),
    private val tidy: Boolean = true,
    private val tools: Boolean = false,
    private val category: String = "other",
    private val style: String = "formal",
    private val ask: ((Question) -> String?)? = null,
) {
    /** [byModel]: every part of it was cleaned up by the model. */
    class Text(val text: String, val byModel: Boolean)

    /** [before]: what this dictation has typed so far. */
    fun finish(raw: String, before: String = ""): Text = clean(raw.trim(), before).let { Text(expandSnippets(it.text, snippets), it.byModel) }

    private fun clean(raw: String, before: String): Text {
        val parts = blocks(raw)
        if (parts.size > 1) {
            val done = ArrayList<Text>()
            for (part in parts) done += clean(part, (listOf(before) + done.map { it.text }).filter(String::isNotEmpty).joinToString(" "))
            return Text(join(done.map { it.text }), done.all { it.byModel })
        }
        val (heard, hints) = personal.fix(raw)
        if (!tidy) return Text(heard, false)
        val named = personal.relevant(heard)
        val start = before.isEmpty()
        val technical = tools && isEnglish(raw)
        fun toolNames(t: String) = if (technical) writeToolNames(t, named) else t
        // Before the model as well as after it: a small one does better with these done.
        val fixed = figures(spelled(dropFillers(toolNames(heard), start)), named)
        val answer = when {
            ask == null || fixed.isEmpty() -> null
            hints.isEmpty() && !needsModel(fixed, style) -> fixed
            else -> ask(Question.about(fixed, personal, named, hints, category, style))?.let { checked(fixed, it, named + hints.map(Hint::word), style) }
        }
        val out = toolNames(dropFillers(figures(answer ?: quickClean(fixed), named), start))
        return Text(personal.fix(out).first, answer != null)
    }
}

/** A dictation on its way to finished text, piece by piece while it is still being spoken, after `Session.run` in sotto/engine.py. */
class Draft(private val finisher: Finisher) {
    private class Block(val raw: String, val clean: Finisher.Text)

    private val blocks = ArrayList<Block>()
    private var pending = ""

    fun hear(heard: String, last: Boolean = false) {
        if (heard.isNotEmpty() && pending.isEmpty() && blocks.isNotEmpty() && dependsOnPrevious(heard)) pending = blocks.removeAt(blocks.size - 1).raw // "scratch that..." or "third, ...": redo them together
        pending = "$pending $heard".trim()
        if (pending.isEmpty() || !last && pending.words().size < ENOUGH) return
        blocks += Block(pending, finisher.finish(pending, blocks.joinToString(" ") { it.clean.text }))
        pending = ""
    }

    val raw get() = blocks.joinToString(" ") { it.raw }
    val text get() = join(blocks.map { it.clean.text })
    val byModel get() = blocks.isNotEmpty() && blocks.all { it.clean.byModel }

    private companion object {
        const val ENOUGH = 30 // words
    }
}
