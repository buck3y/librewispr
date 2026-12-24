package sotto.android

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import org.json.JSONObject
import sotto.core.Common
import sotto.core.Found
import sotto.core.Personal
import sotto.core.Snippet
import sotto.core.Term
import sotto.core.WORD
import sotto.core.alike
import sotto.core.corrections
import sotto.core.each
import sotto.core.ordinary
import sotto.core.seconds
import sotto.core.sound
import sotto.core.take
import sotto.core.unusual
import java.io.File

/** [failed]: why it couldn't be turned into text. Its sound is then kept in [sound]. */
data class Entry(val id: Long, val at: Long, val raw: String, val text: String, val seconds: Double, val waitedMs: Int, val failed: String, val sound: String)

/** [source]: "you" added it, "fixed" came from a correction, "used" was picked up from dictations. */
data class Word(val id: Long, val word: String, val sounds: String, val source: String, val uses: Int)

class Totals(val words: Int, val perMinute: Int)

/** History and dictionary in a local SQLite file, after sotto/store.py. Reads and writes files: not for the main thread. */
class Store(context: Context, private val sounds: File, name: String? = "sotto.db") {
    private val helper = object : SQLiteOpenHelper(context, name, null, 2) {
        init {
            setWriteAheadLoggingEnabled(true)
        }

        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL(
                "CREATE TABLE history(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, raw TEXT NOT NULL, text TEXT NOT NULL, seconds REAL NOT NULL," +
                    " waited_ms INTEGER NOT NULL DEFAULT 0, failed TEXT NOT NULL DEFAULT '', sound TEXT NOT NULL DEFAULT '')",
            )
            db.execSQL("CREATE INDEX history_at ON history(at)")
            db.execSQL(
                "CREATE TABLE dictionary(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, sounds TEXT NOT NULL DEFAULT ''," +
                    " source TEXT NOT NULL DEFAULT 'you', uses INTEGER NOT NULL DEFAULT 0, near TEXT NOT NULL DEFAULT '{}')",
            )
            // What was heard, what it should have been, and how often. Negative: the user undid our correction.
            db.execSQL("CREATE TABLE confusions(heard TEXT NOT NULL, typed TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(heard, typed))")
            db.execSQL("CREATE TABLE seen(word TEXT PRIMARY KEY, n INTEGER NOT NULL)") // unusual words, on their way to being learned
            db.execSQL("CREATE TABLE ignored(word TEXT PRIMARY KEY)") // deleted by the user: don't learn these again
            // Totals survive deleting history, and work when history is switched off.
            db.execSQL("CREATE TABLE totals(id INTEGER PRIMARY KEY CHECK(id=1), words INTEGER NOT NULL, seconds REAL NOT NULL)")
            db.execSQL("INSERT INTO totals VALUES(1,0,0)")
            snippets(db)
        }

        private fun snippets(db: SQLiteDatabase) = db.execSQL("CREATE TABLE snippets(id INTEGER PRIMARY KEY, trigger TEXT NOT NULL UNIQUE, text TEXT NOT NULL)")

        override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) {
            if (old < 2) snippets(db)
        }
    }
    private val db get() = helper.writableDatabase

    /** Goes up with every change, so that screens know to look again. */
    var version by mutableIntStateOf(0)
        private set

    @Volatile private var known: Personal? = null

    @Synchronized
    private fun <T> change(job: SQLiteDatabase.() -> T): T {
        val db = db
        db.beginTransaction()
        try {
            return db.job().also { db.setTransactionSuccessful() }
        } finally {
            db.endTransaction()
            version++
        }
    }

    private fun <T> all(sql: String, vararg args: Any, row: (Cursor) -> T): List<T> =
        db.rawQuery(sql, args.map(Any::toString).toTypedArray()).use { c -> List(c.count) { c.moveToPosition(it); row(c) } }

    private fun SQLiteDatabase.write(sql: String, vararg args: Any?) = execSQL(sql, args)

    private fun entryOf(c: Cursor) = Entry(c.getLong(0), c.getLong(1), c.getString(2), c.getString(3), c.getDouble(4), c.getInt(5), c.getString(6), c.getString(7))

    // --- history ---------------------------------------------------------------------------------------------

    fun add(raw: String, text: String, seconds: Double, waitedMs: Int, keep: Boolean) = change {
        val words = text.split(Regex("\\s+")).count(String::isNotEmpty)
        write("UPDATE totals SET words=words+?, seconds=seconds+?", words, seconds)
        if (keep) {
            write("INSERT INTO history(at,raw,text,seconds,waited_ms) VALUES(?,?,?,?,?)", System.currentTimeMillis(), raw, text, seconds, waitedMs)
        }
    }

    private fun addFailed(at: Long, seconds: Double, why: String, sound: File): Long = change {
        insertOrThrow("history", null, ContentValues().apply {
            put("at", at)
            put("raw", "")
            put("text", "")
            put("seconds", seconds)
            put("failed", why)
            put("sound", sound.name)
        })
    }

    fun history(query: String = "", limit: Int = 300): List<Entry> {
        val like = "%" + query.trim().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return all("SELECT id,at,raw,text,seconds,waited_ms,failed,sound FROM history WHERE text LIKE ? ESCAPE '\\' ORDER BY at DESC, id DESC LIMIT ?", like, limit, row = ::entryOf)
    }

    fun entry(id: Long) = all("SELECT id,at,raw,text,seconds,waited_ms,failed,sound FROM history WHERE id=?", id, row = ::entryOf).firstOrNull()

    /** A failed dictation worked after all. */
    fun recovered(id: Long, raw: String, text: String) {
        val sound = entry(id)?.sound.orEmpty()
        change { write("UPDATE history SET raw=?, text=?, failed='', sound='' WHERE id=?", raw, text, id) }
        if (sound.isNotEmpty()) File(sounds, sound).delete()
    }

    fun stillFailed(id: Long, why: String) = change { write("UPDATE history SET failed=? WHERE id=? AND failed<>''", why, id) }

    /** One entry, or all of them. */
    fun forget(id: Long? = null) {
        change { if (id == null) execSQL("DELETE FROM history") else write("DELETE FROM history WHERE id=?", id) }
        sweep()
    }

    fun prune(days: Int) {
        if (days <= 0) return
        change { write("DELETE FROM history WHERE at<?", System.currentTimeMillis() - days * 86_400_000L) }
        sweep()
    }

    fun totals(): Totals = all("SELECT words, seconds FROM totals") { c ->
        Totals(c.getInt(0), if (c.getDouble(1) > 5) Math.round(c.getInt(0) / (c.getDouble(1) / 60)).toInt() else 0)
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
            if (keep && f.length() > sotto.core.BYTES_PER_SECOND && f.renameTo(to)) addFailed(at, seconds(to.length().toInt()), why, to) else f.delete()
        }
        sweep()
    }

    /** Sound without an entry has no use. */
    private fun sweep() {
        val wanted = all("SELECT sound FROM history WHERE sound<>''") { it.getString(0) }.toSet()
        sounds.listFiles { f -> !f.name.startsWith("live-") && f.name !in wanted }?.forEach(File::delete)
    }

    // --- dictionary ---------------------------------------------------------------------------------------------

    fun words(): List<Word> = all("SELECT id, word, sounds, source, uses FROM dictionary ORDER BY word COLLATE NOCASE") { c ->
        Word(c.getLong(0), c.getString(1), c.getString(2), c.getString(3), c.getInt(4))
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

    @Volatile private var says: List<Snippet>? = null

    fun snippets(): List<Snippet> = says ?: synchronized(this) {
        says ?: all("SELECT trigger, text, id FROM snippets ORDER BY trigger COLLATE NOCASE") { c -> Snippet(c.getString(0), c.getString(1), c.getLong(2)) }.also { says = it }
    }

    /** [id]: the one being changed, or 0. */
    fun saveSnippet(trigger: String, text: String, id: Long = 0) {
        if (trigger.isBlank() || text.isBlank()) return
        change {
            write("DELETE FROM snippets WHERE id=? OR trigger=?", id, trigger.trim())
            write("INSERT INTO snippets(trigger,text) VALUES(?,?)", trigger.trim(), text)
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
            for (s in got.snippets) saveSnippet(s.trigger, s.text)
        }
        return got
    }

    /** All of it, to take along. */
    fun list() = take(words().map { it.word to it.sounds }, snippets())

    // --- learning -------------------------------------------------------------------------------------------------

    /** Everything known about how this person talks. */
    fun personal(): Personal = known ?: synchronized(this) {
        known ?: Personal(
            all("SELECT word, sounds, uses, near, source FROM dictionary") { c ->
                val near = JSONObject(c.getString(3))
                Term(c.getString(0), c.getString(1).split(",").map(String::trim).filter(String::isNotEmpty), c.getInt(2), near.keys().asSequence().associateWith(near::getInt), c.getString(4) != "used")
            },
            all("SELECT heard, typed, n FROM confusions") { c -> (c.getString(0) to c.getString(1)) to c.getInt(2) }.toMap(),
        ).also { known = it }
    }

    private fun number(sql: String, vararg args: String): Int = db.rawQuery(sql, args).use { if (it.moveToFirst()) it.getInt(0) else 0 }

    private fun SQLiteDatabase.learnWord(word: String, source: String, uses: Int): Boolean {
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
                write("UPDATE dictionary SET uses=uses+?, near=? WHERE word=?", at.size, JSONObject(top).toString(), t.word)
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

    fun close() = helper.close()
}
