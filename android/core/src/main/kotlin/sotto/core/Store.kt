package sotto.core

import sotto.core.sync.Db
import sotto.core.sync.Json
import sotto.core.sync.asObject
import sotto.core.sync.deleting
import java.io.File

/**
 * [failed]: why it couldn't be turned into text. Its sound is then kept in [sound]. [from]: the name of the device where it was said, empty: here.
 */
data class Entry(val id: Long, val at: Long, val raw: String, val text: String, val seconds: Double, val waitedMs: Int, val failed: String, val sound: String, val from: String = "")

/** [source]: "you" added it, "fixed" came from a correction, "notes" from the user's own writing on a computer, "used" was picked up from dictations. */
data class Word(val id: Long, val word: String, val sounds: String, val source: String, val uses: Int)

/**
 * A recording that was made on another device. [written]: its notes, in Markdown, or nothing. [private]: its owner doesn't want it to go to agents.
 * [length] in seconds, [parts]: how many pieces of text there are.
 */
data class Recording(val id: Long, val at: Long, val name: String, val length: Double, val written: String, val private: Boolean, val from: String, val preview: String, val parts: Int)

/** A piece of a recording's transcript. [at]: seconds since it began. [who]: empty where there's only one voice. [slide]: this was on the screen, and not said. */
data class Said(val at: Double, val who: String, val text: String, val slide: Boolean)

class Totals(val words: Int, val perMinute: Int)

/** History, dictionary, snippets and styles in a local SQLite file, after sotto/store.py. Reads and writes files: not for the main thread. */
open class Store(private val db: Db, private val sounds: File) {
    /** Something in here is different now. */
    protected open fun changed() {}

    @Volatile private var known: Personal? = null
    @Volatile private var says: List<Snippet>? = null

    /** Somebody else wrote to the database: another device, through sync. */
    @Synchronized
    fun reread() {
        known = null
        says = null
        changed()
    }

    @Synchronized
    private fun <T> change(job: () -> T): T = try {
        db.together(job)
    } finally {
        changed()
    }

    private fun write(sql: String, vararg args: Any?) = db.run(sql, *args)

    private fun entryOf(r: Db.Row) =
        Entry(r.whole(0), Math.round(r.real(1) * 1000), r.text(2), r.text(3), r.real(4), r.whole(5).toInt(), r.text(6), r.text(7), r.text(8))

    // --- history ---------------------------------------------------------------------------------------------

    /** [app]: where it went. [polished]: the clean-up model did all of it. */
    fun add(raw: String, text: String, seconds: Double, waitedMs: Int, keep: Boolean, app: String = "", polished: Boolean = false) = change {
        val words = text.split(Regex("\\s+")).count(String::isNotEmpty)
        write("UPDATE totals SET words=words+?, seconds=seconds+?", words, seconds)
        if (keep) {
            write(
                "INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,polished) VALUES(?,?,?,?,?,?,?,?)", System.currentTimeMillis() / 1000.0, raw, text, app, words, seconds, waitedMs, if (polished) 1 else 0,
            )
        }
    }

    private fun addFailed(at: Long, seconds: Double, why: String, sound: File): Long = change {
        db.insert("INSERT INTO history(ts,raw,text,speech_s,failed,sound) VALUES(?,'','',?,?,?)", at / 1000.0, seconds, why, sound.name)
    }

    /** What was said here or on another device. */
    fun history(query: String = "", limit: Int = 300): List<Entry> {
        val like = "%" + query.trim().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return db.all("$ENTRY WHERE text LIKE ? ESCAPE '\\' ORDER BY ts DESC, h.id DESC LIMIT ?", like, limit, row = ::entryOf)
    }

    fun entry(id: Long) = db.all("$ENTRY WHERE h.id=?", id, row = ::entryOf).firstOrNull()

    /** A failed dictation worked after all. */
    fun recovered(id: Long, raw: String, text: String) {
        val sound = entry(id)?.sound.orEmpty()
        change { write("UPDATE history SET raw=?, text=?, words=?, failed='', sound='' WHERE id=?", raw, text, text.split(Regex("\\s+")).count(String::isNotEmpty), id) }
        if (sound.isNotEmpty()) File(sounds, sound).delete()
    }

    fun stillFailed(id: Long, why: String) = change { write("UPDATE history SET failed=? WHERE id=? AND failed<>''", why, id) }

    /** One entry, or all of them: the user wants them gone, on every device that has them. */
    fun forget(id: Long? = null) {
        change {
            db.deleting("history", id?.let(::listOf))
            if (id == null) write("DELETE FROM history") else write("DELETE FROM history WHERE id=?", id)
        }
        sweep()
    }

    /** What came from another device is only too old for this one: that device has its own rule. */
    fun prune(days: Int) {
        if (days <= 0) return
        val before = System.currentTimeMillis() / 1000.0 - days * 86_400
        if (db.all("SELECT 1 FROM history WHERE ts<? LIMIT 1", before) {}.isEmpty()) return
        change { write("DELETE FROM history WHERE ts<?", before) }
        sweep()
    }

    fun totals(): Totals = db.all("SELECT words, seconds FROM totals") { r ->
        Totals(r.whole(0).toInt(), if (r.real(1) > 5) Math.round(r.whole(0) / (r.real(1) / 60)).toInt() else 0)
    }.first()

    // --- sound ----------------------------------------------------------------------------------------------------

    /** Where the sound of a dictation goes while it is being spoken, in case the phone gives up halfway. */
    fun live(): File {
        sounds.mkdirs()
        return File(sounds, "live-${System.currentTimeMillis()}-${System.nanoTime()}.pcm")
    }

    /** Nothing said should get lost: keep the sound, so it can be tried again, even tomorrow. */
    fun keepFailed(pcm: List<ByteArray>, live: File?, why: String): Long {
        val to = File(sounds, "${System.currentTimeMillis()}-${System.nanoTime()}.pcm")
        sounds.mkdirs()
        if (live == null || live.length() < pcm.sumOf { it.size } || !live.renameTo(to)) {
            to.outputStream().use { out -> pcm.forEach(out::write) }
            live?.delete()
        }
        return addFailed(System.currentTimeMillis(), seconds(pcm.sumOf { it.size }), why, to)
    }

    fun sound(e: Entry): ByteArray? = File(sounds, e.sound).takeIf { e.sound.isNotEmpty() && it.exists() }?.readBytes()?.let { it.copyOf(it.size and 1.inv()) }

    private val started = System.currentTimeMillis()

    /** Dictations that were under way when the app or the phone stopped: put them in the history, ready to try again. */
    fun recover(why: String, keep: Boolean) {
        for (f in sounds.listFiles { f -> f.name.startsWith("live-") }.orEmpty()) {
            val at = f.name.removePrefix("live-").substringBefore('-').toLongOrNull() ?: 0
            if (at >= started) continue // from just now
            val to = File(sounds, f.name.removePrefix("live-"))
            if (keep && f.length() > BYTES_PER_SECOND && f.renameTo(to)) addFailed(at, seconds(to.length().toInt()), why, to) else f.delete()
        }
        sweep()
    }

    /** Sound without an entry has no use. */
    private fun sweep() {
        val wanted = db.all("SELECT sound FROM history WHERE sound<>''") { it.text(0) }.toSet()
        sounds.listFiles { f -> !f.name.startsWith("live-") && f.name !in wanted }?.forEach(File::delete)
    }

    // --- dictionary ---------------------------------------------------------------------------------------------

    fun words(): List<Word> = db.all("SELECT id, word, sounds, source, uses FROM dictionary ORDER BY word COLLATE NOCASE") {
        Word(it.whole(0), it.text(1), it.text(2), it.text(3), it.whole(4).toInt())
    }

    fun addWord(word: String, sounds: String = "") {
        val w = word.trim().replace(Regex("\\s+"), " ")
        if (w.isEmpty()) return
        change {
            write("INSERT OR IGNORE INTO dictionary(word) VALUES(?)", w)
            write("UPDATE dictionary SET sounds=?, source='you' WHERE word=?", sounds.trim(), w)
            write("DELETE FROM ignored WHERE word=?", w.lowercase())
            known = null
        }
    }

    fun deleteWord(w: Word) = change {
        write("INSERT OR IGNORE INTO ignored VALUES(?)", w.word.lowercase())
        write("DELETE FROM confusions WHERE typed=?", w.word)
        write("DELETE FROM dictionary WHERE id=?", w.id)
        known = null
    }

    // --- snippets -------------------------------------------------------------------------------------------------

    fun snippets(): List<Snippet> = says ?: synchronized(this) {
        says ?: db.all("SELECT trigger, text, id FROM snippets ORDER BY trigger COLLATE NOCASE") { Snippet(it.text(0), it.text(1), it.whole(2)) }.also { says = it }
    }

    /** [id]: the one being changed, or 0. */
    fun saveSnippet(trigger: String, text: String, id: Long = 0) {
        if (trigger.isBlank() || text.isBlank()) return
        change { // it stays the same row, so that other devices see a change and not another one
            if (id != 0L) write("DELETE FROM snippets WHERE trigger=? AND id<>?", trigger.trim(), id)
            if (write("UPDATE snippets SET trigger=?, text=? WHERE ${if (id != 0L) "id" else "trigger"}=?", trigger.trim(), text, if (id != 0L) id else trigger.trim()) == 0) {
                write("INSERT INTO snippets(trigger,text) VALUES(?,?)", trigger.trim(), text)
            }
            says = null
        }
    }

    fun deleteSnippet(id: Long) = change {
        write("DELETE FROM snippets WHERE id=?", id)
        says = null
    }

    /** Words and snippets from a list out of another app. What is there already stays, and gains what the list adds. */
    fun bring(list: String): Found {
        val got = sotto.core.bring(list)
        fun parts(sounds: String) = sounds.split(",").map(String::trim).filter(String::isNotEmpty)
        val have = words().associateBy { it.word.lowercase() }
        change {
            for ((word, sounds) in got.words) {
                val old = have[word.lowercase()]
                val known = parts(old?.sounds.orEmpty())
                val new = parts(sounds).filter { s -> known.none { it.equals(s, ignoreCase = true) } }
                if (old == null || new.isNotEmpty() || old.source != "you") addWord(old?.word ?: word, (known + new).joinToString(", "))
            }
            val there = snippets().map { it.trigger.lowercase() }.toSet()
            for (s in got.snippets) if (s.trigger.lowercase() !in there) saveSnippet(s.trigger, s.text)
        }
        return got
    }

    /** All of it, to take along. */
    fun list() = take(words().map { it.word to it.sounds }, snippets())

    // --- learning -------------------------------------------------------------------------------------------------

    /** Everything known about how this person talks. */
    fun personal(): Personal = known ?: synchronized(this) {
        known ?: Personal(
            db.all("SELECT word, sounds, uses, near, source FROM dictionary") {
                Term(it.text(0), it.text(1).split(",").map(String::trim).filter(String::isNotEmpty), it.whole(2).toInt(), asObject(Json.read(it.text(3))).mapValues { (_, n) -> (n as Long).toInt() }, it.text(4) != "used")
            },
            db.all("SELECT heard, typed, n FROM confusions") { (it.text(0) to it.text(1)) to it.whole(2).toInt() }.toMap(),
        ).also { known = it }
    }

    private fun number(sql: String, vararg args: String): Int = db.all(sql, *args) { it.whole(0).toInt() }.firstOrNull() ?: 0

    private fun learnWord(word: String, source: String, uses: Int): Boolean {
        if (number("SELECT COUNT(*) FROM ignored WHERE word=?", word.lowercase()) > 0) return false
        if (number("SELECT COUNT(*) FROM dictionary WHERE word=? COLLATE NOCASE", word) > 0) return false
        write("INSERT INTO dictionary(word,source,uses) VALUES(?,?,?)", word, source, uses)
        return true
    }

    /** After a dictation: which of their words did they use, near what, and is there a new one? */
    fun learnUse(text: String) {
        val mine = personal().terms
        val words = WORD.each(text).map { it.text }
        val low = words.map(String::lowercase)
        change {
            for (t in mine) {
                val n = t.word.split(" ").size
                val at = (0..words.size - n).filter { words.subList(it, it + n).joinToString(" ") == t.word }
                if (at.isEmpty()) continue
                val near = HashMap(t.near)
                for (i in at) {
                    (low.subList(maxOf(0, i - 8), i) + low.subList(i + n, minOf(low.size, i + n + 8))).toSet()
                        .filter { (Common.rank[it] ?: 0) > 100 }.forEach { near[it] = (near[it] ?: 0) + 1 }
                }
                val top = near.entries.sortedByDescending { it.value }.take(30).associate { it.key to it.value }
                write("UPDATE dictionary SET uses=uses+?, near=? WHERE word=?", at.size, Json.write(top), t.word)
            }
            for (w in unusual(text).toSet()) {
                write("INSERT OR IGNORE INTO seen VALUES(?,0)", w)
                write("UPDATE seen SET n=n+1 WHERE word=?", w)
                val n = number("SELECT n FROM seen WHERE word=?", w)
                // Something that sounds like a word we know is more likely that word, misheard again.
                if (n >= 3 && mine.none { alike(sound(w), it.sound) > 0.8 }) learnWord(w, "used", n)
            }
            known = null
        }
    }

    /** The user put a transcript right. Returns the words learned from it. */
    fun fix(id: Long, text: String, learn: Boolean): List<String> {
        val before = entry(id)?.text ?: return emptyList()
        if (text.isBlank() || text == before) return emptyList()
        val mine = personal().terms.associate { it.word.lowercase() to it.word }
        val learned = ArrayList<String>()
        change {
            write("UPDATE history SET text=? WHERE id=?", text, id)
            if (!learn) return@change
            for ((heard, typed) in corrections(before, text)) {
                val parts = typed.split(" ")
                if (heard in mine && parts.all(::ordinary)) { // they undid a correction of ours
                    write("INSERT OR IGNORE INTO confusions VALUES(?,?,0)", typed.lowercase(), mine[heard])
                    write("UPDATE confusions SET n=n-1 WHERE heard=? AND typed=?", typed.lowercase(), mine[heard])
                    continue
                }
                fun bare(s: String) = s.lowercase().filter(Char::isLetterOrDigit)
                if (typed.any(Char::isDigit) && (typed.none(Char::isLetter) || bare(typed) == bare(heard))) continue // "14 30", or "1GB" written "1 GB": an amount, not a word of theirs
                fun title(w: String) = w.lowercase().replaceFirstChar(Char::uppercaseChar)
                if (parts.all { ordinary(it) && (it == it.lowercase() || it == title(it)) } && !(parts.size > 1 && parts.all { it == title(it) })) continue // there/their: nothing personal
                write("INSERT OR IGNORE INTO confusions VALUES(?,?,0)", heard, typed)
                write("UPDATE confusions SET n=max(n,0)+1 WHERE heard=? AND typed=?", heard, typed)
                write("DELETE FROM dictionary WHERE source='used' AND lower(word)=?", heard) // we had learned the mistake
                write("DELETE FROM ignored WHERE word=?", typed.lowercase())
                if (!learnWord(typed, "fixed", 1)) {
                    write("UPDATE dictionary SET word=?, source=CASE source WHEN 'used' THEN 'fixed' ELSE source END WHERE word=? COLLATE NOCASE", typed, typed)
                }
                learned += typed
            }
            known = null
        }
        return learned
    }

    // --- styles -----------------------------------------------------------------------------------------------------

    /** How to write in each kind of app, also where nothing was changed. */
    fun styles(): List<Style> {
        val mine = db.all("SELECT category, style, note FROM styles") { Style(it.text(0), it.text(1), it.text(2)) }.associateBy { it.category }
        return Style.defaults.map { (category, style) -> mine[category] ?: Style(category, style) }
    }

    fun style(category: String) = styles().firstOrNull { it.category == category }?.style ?: "formal"

    /** The user's wishes in their own words stay: they are for computers with a larger model. */
    fun setStyle(category: String, style: String) = change {
        val new = Style(category, style, styles().first { it.category == category }.note)
        if (new.plain) write("DELETE FROM styles WHERE category=?", category)
        else if (write("UPDATE styles SET style=? WHERE category=?", style, category) == 0) write("INSERT INTO styles(category, style) VALUES(?,?)", category, style)
    }

    // --- recordings from other devices, to read ------------------------------------------------------------------------

    private val anybody = Regex("\\bSpeaker (\\d+)\\b")

    /** Notes are written, and kept, with "Speaker 2" in them. The names are only filled in here, so they can change at any time. */
    private fun named(text: String, names: Map<String, String>) = if (names.isEmpty()) text else anybody.replace(text) { names["s${it.groupValues[1]}"] ?: it.value }

    private fun names(json: String) = asObject(Json.read(json)).mapValues { it.value.toString() }

    /** Newest first. [query]: in the title, the notes, or what was said. */
    fun recordings(query: String = ""): List<Recording> {
        val like = "%" + query.trim().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return db.all(
            "SELECT n.id, n.started, n.title, n.seconds, n.written, n.private, COALESCE(d.name, ''), COALESCE((SELECT names FROM speakers s WHERE s.started=n.started), '{}')," +
                " COALESCE((SELECT substr(text, 1, 400) FROM parts p WHERE p.note=n.id AND text<>'' ORDER BY n LIMIT 1), ''), (SELECT COUNT(*) FROM parts p WHERE p.note=n.id AND text<>'')" +
                " FROM notes n LEFT JOIN devices d ON d.id=n.device WHERE n.title LIKE ?1 ESCAPE '\\' OR n.written LIKE ?1 ESCAPE '\\' OR EXISTS (SELECT 1 FROM parts p WHERE p.note=n.id AND p.text LIKE ?1 ESCAPE '\\')" +
                " ORDER BY n.started DESC", like,
        ) { r ->
            val names = names(r.text(7))
            val written = named(r.text(4), names)
            val begins = r.text(8)
            val topic = Regex("^#+ (.+?)(?: \\([\\d:]+\\))?$", RegexOption.MULTILINE).find(written)?.groupValues?.get(1)
            val first = begins.split(Regex("\\s+")).filter(String::isNotEmpty)
            val opening = if (first.size <= 7) begins.trim() else first.take(7).joinToString(" ").trimEnd(',', ';', ':') + "\u2026"
            Recording(r.whole(0), Math.round(r.real(1) * 1000), named(r.text(2), names).ifEmpty { topic ?: opening.ifEmpty { "Recording" } }, r.real(3), written, r.whole(5) != 0L, r.text(6), begins.take(200), r.whole(9).toInt())
        }
    }

    /** What was said and shown in it, in order, with the names of whoever spoke. */
    fun transcript(id: Long): List<Said> {
        val (voices, names) = db.all("SELECT voices, names FROM speakers WHERE started=(SELECT started FROM notes WHERE id=?)", id) { r ->
            (Json.read(r.text(0)) as List<*>).associate { v -> (v as List<*>).let { it[0] as Long to it[1] as String } } to names(r.text(1))
        }.firstOrNull() ?: (emptyMap<Long, String>() to emptyMap())
        val said = db.all("SELECT n, start, text FROM parts WHERE note=? AND text<>'' ORDER BY start, n", id) { Triple(it.whole(0), it.real(1), it.text(2)) }
        // Somebody who said very little in a whole recording doesn't make it a conversation.
        val much = HashMap<String, Int>()
        for ((n, _, text) in said) voices[n].orEmpty().let { much[it] = (much[it] ?: 0) + if (it == "you" || it == "call") FEW_LETTERS else text.length }
        val several = much.count { (who, n) -> n >= FEW_LETTERS && (who.isNotEmpty() || "you" in much) } >= 2
        fun label(who: String) = names[who] ?: when (who) { "" -> ""; "you" -> "You"; "call" -> "Call"; else -> "Speaker ${who.drop(1)}" }
        val shown = db.all("SELECT start, text FROM slides WHERE note=? AND text<>'' ORDER BY start", id) { Said(it.real(0), "", it.text(1), true) }
        return (said.map { (n, at, text) -> Said(at, if (several) label(voices[n].orEmpty()) else "", text, false) } + shown).sortedBy { it.at }
    }

    private companion object {
        const val FEW_LETTERS = 40
        const val ENTRY = "SELECT h.id, ts, raw, text, speech_s, latency_ms, failed, sound, COALESCE(d.name, '') FROM history h LEFT JOIN devices d ON d.id=h.device AND h.device<>''"
    }
}
