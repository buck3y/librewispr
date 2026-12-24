package sotto.core

// Ported from sotto/jargon.py: the names of common tools, right from the first day: "cube control" -> kubectl, "Github" ->
// GitHub. Only the ones that can't be anything else, and only where somebody works with computers. The user's own dictionary
// goes first. The list and its rules are in sotto/data/tools-en.txt. Keep the two in step: tools/parity.py compares them.

/** @property after one of these has to come right after it, or one of [before] right before it */
private class Tool(val word: String, val after: Set<String>, val before: Set<String>)

private val DIVIDERS = Regex("[ \\-]+")
private fun parts(t: String) = t.trim().lowercase().split(DIVIDERS)

private object Tools {
    val known = HashMap<List<String>, MutableList<Tool>>()
    val any: Regex

    init {
        val order = LinkedHashSet<List<String>>()
        fun add(heard: List<String>, tool: Tool) {
            order += heard
            known.getOrPut(heard) { mutableListOf() } += tool
        }
        val source = Tools::class.java.getResourceAsStream("/sotto/tools-en.txt") ?: error("The list of tools is missing")
        val oneWord = Regex("[$W]+")
        for (line in source.bufferedReader().readLines()) {
            if (line.isBlank() || line.startsWith("#")) continue
            val word = line.removePrefix("-").substringBefore(" = ")
            var heard = line.substringAfter(" = ", "")
            val after = heard.substringAfter(" / ", "")
            heard = heard.substringBefore(" / ")
            val before = heard.substringAfter(" \\ ", "")
            heard = heard.substringBefore(" \\ ")
            fun some(side: String) = side.split(",").map(String::trim).filter(String::isNotEmpty)
            for (h in some(heard)) add(parts(h), Tool(word, some(after).toSet(), some(before).toSet()))
            if (oneWord.matches(word) && !line.startsWith("-")) add(listOf(word.lowercase()), Tool(word, emptySet(), emptySet()))
        }
        val every = order.sortedByDescending { heard -> heard.sumOf { it.length } }.joinToString("|") { heard -> heard.joinToString("[ \\-]") { Regex.escape(it) } }
        // Paths, addresses, flags and packages are exact already.
        any = Regex("(?<![$W/\\\\@~\\$#=.\\-])($every)(?![$W/\\\\@=])(?![.:\\-][$W])", RegexOption.IGNORE_CASE)
    }
}

private val COMMAND = Regex("(?<![$W])(?:install|import|pip3?|npm|pnpm|yarn|npx|uv|uvx|brew|apt|cargo|from|docker|git|sudo|run|exec|add|remove)[\\s\\p{Z}]+(?:-[^\\s\\p{Z}]+[\\s\\p{Z}]+)*$", RegexOption.IGNORE_CASE)
private val WORD_AFTER = Regex("^[ \\-]([a-z]+)", RegexOption.IGNORE_CASE)
private val WORD_BEFORE = Regex("([a-z]+) $", RegexOption.IGNORE_CASE)
private val NEW_SENTENCE = Regex("(?:^|[.!?:][\\s\\p{Z}]+|\n)$")

private fun capitalised(w: String) = w.take(1).uppercase() + w.drop(1).lowercase()

/** Tool names as they are written. [mine] are the user's own words, which mean what they mean. */
fun writeToolNames(said: String, mine: List<String> = emptyList()): String {
    val own = mine.map(::parts).toSet()
    return Tools.any.swap(said) { m ->
        val heard = m.group(1)
        val words = parts(heard)
        if (words in own) return@swap heard
        val before = said.substring(0, m.start())
        val rest = said.substring(m.end())
        val tool = Tools.known[words].orEmpty().firstOrNull { t ->
            t.after.isEmpty() && t.before.isEmpty() || WORD_AFTER.find(rest)?.let { it.groupValues[1].lowercase() in t.after } == true ||
                WORD_BEFORE.find(before)?.let { it.groupValues[1].lowercase() in t.before } == true
        } ?: return@swap heard
        val word = tool.word
        when {
            heard == word || heard == word.lowercase() && heard.any(Char::isLetter) -> heard // right already, or a command or package: those are written small
            word.none(Char::isUpperCase) && word.any(Char::isLowerCase) && heard == capitalised(word) && NEW_SENTENCE.containsMatchIn(before) -> heard // "Pytest is slow."
            word.lowercase() == heard.lowercase() && COMMAND.containsMatchIn(before) -> word.lowercase()
            else -> word
        }
    }
}
