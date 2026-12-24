package sotto.core

// Ported from sotto/text.py: from a cleaned-up transcript to finished text, with and without a clean-up model.
// Keep the two in step: tools/parity.py compares them.

private const val S = "\\s\\p{Z}" // Python's \s: every kind of blank, also on Java

private val OPENER = Regex(
    "^(?:(?:ok(?:ay)?|alright|all right|right|well|oh|yeah|um+|uh+)[,.]? ){0,2}(?:and )?so,? " +
        "(?=(?:i|i'm|i've|we|we're|you|he|she|they|there|can|could|would|do|did|the|this|my|our|for|what|how|when|let's|please|make)(?![$W]))" +
        "|^(?:ok(?:ay)?|alright|all right)[,.] (?=(?:can|could|would|please|make|write|add|remove|change|open|run|create|fix|for)(?![$W]))",
    RegexOption.IGNORE_CASE,
)

/** "Okay, so can you…" -> "Can you…". Only at the very start, and only before words that can begin the sentence by themselves. */
fun dropOpener(t: String): String {
    val m = OPENER.find(t) ?: return t
    val rest = t.substring(m.range.last + 1)
    return if (t[0].isUpperCase()) rest.take(1).uppercase() + rest.drop(1) else rest
}

/** Spoken numbers as people type them, in English. */
fun figures(t: String, words: List<String> = emptyList()) = if (english(t)) writeNumbers(t, words) else t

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

/** Words with a meaning that were said and are gone, although the speaker didn't change their mind around there. */
fun lost(raw: String, clean: String): List<String> {
    val said = norm(raw)
    val typed = norm(clean)
    val kept = typed.map { it.take(5) }.toSet()
    val joined = typed.joinToString("")
    val turns = CHANGED_MIND.each(raw).map { norm(raw.substring(0, it.start)).size }
    return said.filterIndexed { i, w ->
        w.length >= 4 && w.all { it in 'a'..'z' } && w !in EMPTY && !NUMBER_WORD.matches(w) && w.take(5) !in kept && w !in joined && turns.none { i in it - 12..it + 4 }
    }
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
    tidyAnswer(answer, style).takeIf { plausible(raw, it, vocabulary) && lost(raw, it).size < 3 }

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
 * From what was heard to finished text, after `Client.clean` in sotto/client.py.
 * @property tidy false: only the dictionary and the snippets
 * @property ask the clean-up model. Null as its answer: it can't, or not in time, and the rules do it alone
 */
class Finisher(
    private val personal: Personal,
    private val snippets: List<Snippet> = emptyList(),
    private val tidy: Boolean = true,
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
        val fixed = figures(heard, named) // a small model does better with these done
        val answer = when {
            ask == null || fixed.isEmpty() -> null
            hints.isEmpty() && !needsModel(fixed, style) -> fixed
            else -> ask(Question.about(fixed, personal, named, hints, category, style))?.let { checked(fixed, it, named + hints.map(Hint::word), style) }
        }
        var out = figures(answer ?: quickClean(fixed), named)
        if (before.isEmpty()) out = dropOpener(out)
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
