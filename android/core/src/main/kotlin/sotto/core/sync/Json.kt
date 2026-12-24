package sotto.core.sync

/** Something isn't what it claims to be: damaged, or made by someone who isn't allowed to. The message never has contents in it. */
class Broken(message: String) : Exception(message)

/**
 * JSON the way sync needs it: whole numbers stay whole numbers, objects keep their order, and whatever isn't JSON is [Broken].
 * Values are Map, List, String, Long, Double, Boolean and null.
 */
object Json {
    private const val DEEPEST = 60

    fun read(text: String): Any? = Reader(text).whole()

    @Suppress("UNCHECKED_CAST")
    fun readObject(raw: ByteArray): Map<String, Any?> {
        val text = try {
            Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(raw)).toString()
        } catch (e: java.nio.charset.CharacterCodingException) {
            throw Broken("not JSON")
        }
        return read(text) as? Map<String, Any?> ?: throw Broken("not an object")
    }

    fun write(value: Any?): String = StringBuilder().also { write(value, it) }.toString()

    fun bytes(value: Any?): ByteArray = write(value).toByteArray()

    private fun write(value: Any?, to: StringBuilder) {
        when (value) {
            null -> to.append("null")
            is String -> quote(value, to)
            is Boolean, is Int, is Long -> to.append(value.toString())
            is Double -> to.append(if (value.isFinite()) value.toString() else throw Broken("not a number"))
            is Map<*, *> -> {
                to.append('{')
                var first = true
                for ((k, v) in value) {
                    if (!first) to.append(',')
                    first = false
                    quote(k as String, to)
                    to.append(':')
                    write(v, to)
                }
                to.append('}')
            }
            is Iterable<*> -> {
                to.append('[')
                var first = true
                for (v in value) {
                    if (!first) to.append(',')
                    first = false
                    write(v, to)
                }
                to.append(']')
            }
            else -> error("${value.javaClass} doesn't go into JSON")
        }
    }

    private fun quote(s: String, to: StringBuilder) {
        to.append('"')
        for (c in s) when {
            c == '"' -> to.append("\\\"")
            c == '\\' -> to.append("\\\\")
            c == '\n' -> to.append("\\n")
            c == '\r' -> to.append("\\r")
            c == '\t' -> to.append("\\t")
            c == '\b' -> to.append("\\b")
            c == '\u000C' -> to.append("\\f")
            c < ' ' -> to.append("\\u").append(c.code.toString(16).padStart(4, '0'))
            else -> to.append(c)
        }
        to.append('"')
    }

    private class Reader(private val s: String) {
        private var at = 0

        fun whole(): Any? {
            val v = value(0)
            blank()
            if (at != s.length) no()
            return v
        }

        private fun no(): Nothing = throw Broken("not JSON")
        private fun blank() {
            while (at < s.length && (s[at] == ' ' || s[at] == '\n' || s[at] == '\r' || s[at] == '\t')) at++
        }

        private fun value(deep: Int): Any? {
            if (deep > DEEPEST) no()
            blank()
            if (at == s.length) no()
            return when (s[at]) {
                '{' -> {
                    val out = LinkedHashMap<String, Any?>()
                    items('}') {
                        blank()
                        if (at == s.length || s[at] != '"') no()
                        val k = string()
                        blank()
                        if (at == s.length || s[at++] != ':') no()
                        out[k] = value(deep + 1)
                    }
                    out
                }
                '[' -> ArrayList<Any?>().also { out -> items(']') { out += value(deep + 1) } }
                '"' -> string()
                't' -> word("true", true)
                'f' -> word("false", false)
                'n' -> word("null", null)
                else -> number()
            }
        }

        private inline fun items(end: Char, one: () -> Unit) {
            at++
            blank()
            if (at < s.length && s[at] == end) {
                at++
                return
            }
            while (true) {
                one()
                blank()
                if (at == s.length) no()
                val c = s[at++]
                if (c == end) return
                if (c != ',') no()
            }
        }

        private fun word(w: String, means: Any?): Any? {
            if (!s.startsWith(w, at)) no()
            at += w.length
            return means
        }

        private fun string(): String {
            val out = StringBuilder()
            var from = ++at
            while (true) {
                if (at >= s.length) no()
                val c = s[at]
                if (c < ' ') no()
                if (c != '"' && c != '\\') {
                    at++
                    continue
                }
                out.append(s, from, at++)
                if (c == '"') return out.toString()
                if (at == s.length) no()
                when (val e = s[at++]) {
                    '"', '\\', '/' -> out.append(e)
                    'n' -> out.append('\n')
                    'r' -> out.append('\r')
                    't' -> out.append('\t')
                    'b' -> out.append('\b')
                    'f' -> out.append('\u000C')
                    'u' -> {
                        if (at + 4 > s.length) no()
                        var code = 0
                        for (i in at until at + 4) code = code * 16 + (HEX.indexOf(s[i].lowercaseChar()).takeIf { it >= 0 } ?: no())
                        out.append(code.toChar())
                        at += 4
                    }
                    else -> no()
                }
                from = at
            }
        }

        private fun number(): Any {
            val m = NUMBER.matcher(s).region(at, s.length)
            if (!m.lookingAt()) no()
            at = m.end()
            val text = m.group()
            if (m.group(1) == null && m.group(2) == null) text.toLongOrNull()?.let { return it }
            return text.toDouble().takeIf(Double::isFinite) ?: no()
        }
    }

    private const val HEX = "0123456789abcdef"
    private val NUMBER = java.util.regex.Pattern.compile("-?(?:0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?")
}

/** What must be in an object, or it is [Broken]. */
fun Map<String, Any?>.text(key: String): String = this[key] as? String ?: throw Broken("no $key")
fun Map<String, Any?>.whole(key: String): Long = this[key] as? Long ?: throw Broken("no $key")
@Suppress("UNCHECKED_CAST")
fun Map<String, Any?>.obj(key: String): Map<String, Any?> = this[key] as? Map<String, Any?> ?: throw Broken("no $key")
@Suppress("UNCHECKED_CAST")
fun Map<String, Any?>.list(key: String): List<Any?> = this[key] as? List<Any?> ?: throw Broken("no $key")
@Suppress("UNCHECKED_CAST")
fun asObject(value: Any?): Map<String, Any?> = value as? Map<String, Any?> ?: throw Broken("not an object")
