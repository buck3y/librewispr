package sotto.core

class Hit(val start: Int, val end: Int, val text: String)

/**
 * Every match in [text]. Kotlin's own findAll makes a new matcher for each match, and on Android every matcher holds a copy
 * of the whole text outside Java's heap. For a very long text that adds up to gigabytes, and Android 9 ended the app.
 */
fun Regex.each(text: String): List<Hit> {
    val matcher = toPattern().matcher(text)
    val out = ArrayList<Hit>()
    while (matcher.find()) out += Hit(matcher.start(), matcher.end(), matcher.group())
    return out
}

/** Like `replace` with a function, and with one matcher for the whole text, for the same reason. */
internal inline fun Regex.swap(text: String, by: (java.util.regex.Matcher) -> String): String {
    val matcher = toPattern().matcher(text)
    val out = StringBuilder()
    var done = 0
    while (matcher.find()) {
        out.append(text, done, matcher.start()).append(by(matcher))
        done = matcher.end()
    }
    return if (done == 0 && out.isEmpty()) text else out.append(text, done, text.length).toString()
}
