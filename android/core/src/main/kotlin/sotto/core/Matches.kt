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
