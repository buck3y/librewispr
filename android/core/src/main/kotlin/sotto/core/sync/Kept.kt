package sotto.core.sync

import sotto.core.Style

/** What can be switched on by itself, and the kinds of items in it. The first is always on. */
val GROUPS = linkedMapOf("words" to listOf("device", "word", "heard", "ignored", "snippet", "style"), "history" to listOf("history"), "recordings" to listOf("note", "speakers"))

/**
 * Where the things that sync are kept, after sotto/kept.py: the tables in [sotto.core.Schema]. This is the only part of sync that knows. Everything else sees
 * kinds of things, and for each kind some names (`local`) with content behind them.
 */
internal class Kept(private val db: Db) {
    /** The id and the name of this device. */
    var me = ""
    var name = ""
    /** Kinds that were changed from outside since someone last looked. */
    val touched = HashSet<String>()

    /** kind -> its table, and what tells its rows apart */
    private val kinds = mapOf(
        "device" to ("devices" to "{}.id"), "word" to ("dictionary" to "{}.id"), "heard" to ("confusions" to "{}.heard || char(10) || {}.typed"), "ignored" to ("ignored" to "{}.word"),
        "snippet" to ("snippets" to "{}.id"), "style" to ("styles" to "{}.category"), "history" to ("history" to "{}.id"), "note" to ("notes" to "{}.id"), "speakers" to ("speakers" to "{}.id"),
    )

    /** The names of everything of this kind that's here. */
    fun all(kind: String): List<String> {
        val (table, key) = kinds.getValue(kind)
        return db.all("SELECT CAST(${key.replace("{}", table)} AS TEXT) FROM $table") { it.text(0) }
    }

    /** Has the database note what changes, in sync_items. Only a shortcut: [Items.scan] finds the same by comparing. */
    fun watch(kind: String, on: Boolean) {
        val (table, key) = kinds.getValue(kind)
        val new = "CAST(${key.replace("{}", "NEW")} AS TEXT)"
        val old = "CAST(${key.replace("{}", "OLD")} AS TEXT)"
        // What came from another device is only hidden on this one when something tidies up here. When the user deletes it, [Items.deleting] comes first.
        val hide = if (kind in setOf("history", "note", "speakers")) "UPDATE sync_items SET state='hidden', local=NULL, dirty=0 WHERE kind='$kind' AND local=$old AND OLD.device<>'';" else ""
        val rules = mapOf(
            "add AFTER INSERT" to "INSERT INTO sync_items(id, kind, local) SELECT lower(hex(randomblob(16))), '$kind', $new WHERE NOT EXISTS (SELECT 1 FROM sync_items WHERE kind='$kind' AND local=$new);" +
                "UPDATE sync_items SET dirty=dirty|1 WHERE kind='$kind' AND local=$new;",
            "set AFTER UPDATE" to "UPDATE sync_items SET dirty=dirty|1, local=$new WHERE kind='$kind' AND local=$old;",
            "del AFTER DELETE" to "DELETE FROM sync_items WHERE kind='$kind' AND local=$old AND version=0 AND sent IS NULL;$hide" +
                "UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind='$kind' AND local=$old;",
        )
        for ((rule, job) in rules) {
            db.run("DROP TRIGGER IF EXISTS sync_${table}_${rule.take(3)}")
            if (on) db.run("CREATE TRIGGER sync_${table}_$rule ON $table BEGIN $job END")
        }
    }

    /** The row as it goes into an envelope. Null if it isn't there, or there's nothing to send of it yet. */
    fun read(kind: String, local: String): Map<String, Any?>? = when (kind) {
        "word" -> db.one("SELECT word, sounds, source, uses, near FROM dictionary WHERE id=?", local.toLong()) {
            mapOf("word" to it.text(0), "sounds" to it.text(1), "source" to it.text(2), "uses" to it.whole(3), "near" to Json.read(it.text(4)))
        }
        "heard" -> db.one("SELECT heard, typed, n FROM confusions WHERE heard=? AND typed=?", local.substringBefore('\n'), local.substringAfter('\n')) {
            mapOf("heard" to it.text(0), "typed" to it.text(1), "n" to it.whole(2))
        }
        "ignored" -> db.one("SELECT word FROM ignored WHERE word=?", local) { mapOf("word" to it.text(0)) }
        "device" -> db.one("SELECT id, name FROM devices WHERE id=? AND name<>''", local) { mapOf("id" to it.text(0), "name" to it.text(1)) }
        "snippet" -> db.one("SELECT trigger, text FROM snippets WHERE id=?", local.toLong()) { mapOf("trigger" to it.text(0), "text" to it.text(1)) }
        "style" -> (db.one("SELECT style, note FROM styles WHERE category=?", local) { it.text(0) to it.text(1) } ?: (Style.default(local) to ""))
            .let { (style, note) -> mapOf("category" to local, "style" to style, "note" to note) }
        "history" -> db.one("SELECT ts, raw, text, app, words, speech_s, latency_ms, polished, folder, device FROM history WHERE id=? AND text<>''", local.toLong()) {
            mapOf(
                "ts" to it.real(0), "raw" to it.text(1), "text" to it.text(2), "app" to it.text(3), "words" to it.whole(4), "speech_s" to it.real(5), "latency_ms" to it.whole(6), "polished" to it.whole(7),
                "folder" to it.text(8), "device" to it.text(9).ifEmpty { me },
            )
        }
        "note" -> {
            val parts = db.all("SELECT n, start, raw, text, at FROM parts WHERE note=? ORDER BY n", local.toLong()) { listOf(it.whole(0), it.real(1), it.text(2), it.text(3), it.real(4)) }
            val slides = db.all("SELECT n, start, text, at FROM slides WHERE note=? ORDER BY n", local.toLong()) { listOf(it.whole(0), it.real(1), it.text(2), it.real(3)) }
            if (parts.isEmpty()) null else db.one("SELECT started, title, seconds, kind, written, private, device FROM notes WHERE id=?", local.toLong()) {
                mapOf(
                    "started" to it.real(0), "title" to it.text(1), "seconds" to it.real(2), "kind" to it.text(3), "written" to it.text(4), "private" to it.whole(5),
                    "parts" to parts, "slides" to slides, "device" to it.text(6).ifEmpty { me },
                )
            }
        }
        "speakers" -> db.one("SELECT started, voices, names, device FROM speakers WHERE id=?", local.toLong()) {
            mapOf("started" to it.real(0), "voices" to Json.read(it.text(1)), "names" to Json.read(it.text(2)), "device" to it.text(3).ifEmpty { me })
        }
        else -> null
    }

    /** Is the recording here that they speak in? */
    fun hasRecording(speakers: String) = db.has("SELECT 1 FROM notes n JOIN speakers s USING(started) WHERE s.id=?", speakers.toLong())

    /** A row here that is about the same thing. */
    fun find(kind: String, d: Map<String, Any?>): String? = when (kind) {
        "word" -> db.one("SELECT id FROM dictionary WHERE word=?", d.text("word")) { it.text(0) }
        "heard" -> db.one("SELECT heard || char(10) || typed FROM confusions WHERE heard=? AND typed=?", d.text("heard"), d.text("typed")) { it.text(0) }
        "ignored" -> db.one("SELECT word FROM ignored WHERE word=?", d.text("word")) { it.text(0) }
        "device" -> db.one("SELECT id FROM devices WHERE id=?", d.text("id")) { it.text(0) }
        "snippet" -> db.one("SELECT id FROM snippets WHERE trigger=?", d.text("trigger")) { it.text(0) }
        "style" -> db.one("SELECT category FROM styles WHERE category=?", d.text("category")) { it.text(0) }
        "history" -> db.one("SELECT id FROM history WHERE ts=? AND raw=?", d.real("ts"), d.text("raw")) { it.text(0) }
        "note" -> db.one("SELECT id FROM notes WHERE started=?", d.real("started")) { it.text(0) }
        "speakers" -> db.one("SELECT id FROM speakers WHERE started=?", d.real("started")) { it.text(0) }
        else -> null
    }

    private fun set(table: String, local: String?, row: Map<String, Any?>): String {
        if (local == null) return db.insert("INSERT INTO $table(${row.keys.joinToString(",")}) VALUES(${row.keys.joinToString(",") { "?" }})", *row.values.toTypedArray()).toString()
        db.run("UPDATE $table SET ${row.keys.joinToString(",") { "$it=?" }} WHERE id=?", *row.values.toTypedArray(), local.toLong())
        return local
    }

    /** Where something was said, or nothing if that was this phone: today, or before it left and joined again. */
    private fun origin(d: Map<String, Any?>) = d.text("device").let { if (it == me || db.has("SELECT 1 FROM devices WHERE id=? AND name=''", it)) "" else it }

    fun write(kind: String, local: String?, d: Map<String, Any?>): String {
        touched += kind
        return when (kind) {
            "device" -> {
                val id = d.text("id")
                val name = d.text("name").take(60)
                if (db.has("SELECT 1 FROM devices WHERE id=?", id)) db.run("UPDATE devices SET name=? WHERE id=? AND name<>''", name, id) // no name: that was this phone itself, before it was set up again
                else db.run("INSERT INTO devices(id, name) VALUES(?,?)", id, name)
                id
            }
            "heard" -> {
                val heard = d.text("heard")
                val typed = d.text("typed")
                db.run("INSERT OR IGNORE INTO confusions(heard, typed, n) VALUES(?,?,?)", heard, typed, d.count("n"))
                db.run("UPDATE confusions SET n=? WHERE heard=? AND typed=?", d.count("n"), heard, typed)
                "$heard\n$typed"
            }
            "ignored" -> d.text("word").also { db.run("INSERT OR IGNORE INTO ignored(word) VALUES(?)", it) }
            "word" -> {
                val word = d.text("word")
                val near = d.obj("near").mapValues { (_, n) -> n as? Long ?: throw Broken("no count") }
                if (local != null) db.run("DELETE FROM dictionary WHERE word=? AND id<>?", word, local.toLong()) // its spelling became that of another one
                set("dictionary", local, mapOf("word" to word, "sounds" to d.text("sounds"), "source" to d.text("source"), "uses" to d.count("uses"), "near" to Json.write(near)))
            }
            "snippet" -> {
                val trigger = d.text("trigger")
                db.run("UPDATE snippets SET trigger=? WHERE trigger=? AND id<>?", freeName(trigger), trigger, local?.toLong() ?: -1)
                set("snippets", local, mapOf("trigger" to trigger, "text" to d.text("text")))
            }
            "style" -> {
                val style = Style(d.text("category"), d.text("style"), d.text("note"))
                if (style.plain) db.run("DELETE FROM styles WHERE category=?", style.category)
                else if (db.run("UPDATE styles SET style=?, note=? WHERE category=?", style.style, style.note, style.category) == 0) {
                    db.run("INSERT INTO styles(category, style, note) VALUES(?,?,?)", style.category, style.style, style.note)
                }
                style.category
            }
            "history" -> set(
                "history", local, mapOf(
                    "ts" to d.real("ts"), "raw" to d.text("raw"), "text" to d.text("text"), "app" to d.text("app"), "words" to d.count("words"), "speech_s" to d.real("speech_s"),
                    "latency_ms" to d.count("latency_ms"), "polished" to d.count("polished"), "folder" to d.text("folder"), "device" to origin(d),
                ),
            )
            "speakers" -> {
                val voices = d.list("voices").map { row -> (row as? List<*>)?.takeIf { it.size == 2 && it[0] is Long && it[1] is String } ?: throw Broken("no voices") }
                val names = d.obj("names").mapValues { (_, name) -> (name as? String ?: throw Broken("no names")).take(60) }
                set("speakers", local, mapOf("started" to d.real("started"), "voices" to Json.write(voices), "names" to Json.write(names), "device" to origin(d)))
            }
            "note" -> {
                val row = mapOf(
                    "started" to d.real("started"), "title" to d.text("title"), "seconds" to d.real("seconds"), "kind" to d.text("kind"), "written" to d.text("written"),
                    "private" to if (d.count("private") != 0L) 1 else 0, "device" to origin(d),
                )
                val id = set("notes", local, row).toLong()
                db.run("DELETE FROM parts WHERE note=?", id)
                db.run("DELETE FROM slides WHERE note=?", id)
                for (p in d.list("parts")) (p as? List<*> ?: throw Broken("no parts")).let {
                    if (it.size != 5) throw Broken("no parts")
                    db.run("INSERT INTO parts(note, n, start, raw, text, at) VALUES(?,?,?,?,?,?)", id, whole(it[0]), real(it[1]), it[2] as? String ?: throw Broken("no parts"), it[3] as? String ?: throw Broken("no parts"), real(it[4]))
                }
                for (s in d.list("slides")) (s as? List<*> ?: throw Broken("no slides")).let {
                    if (it.size != 4) throw Broken("no slides")
                    db.run("INSERT INTO slides(note, n, start, text, at) VALUES(?,?,?,?,?)", id, whole(it[0]), real(it[1]), it[2] as? String ?: throw Broken("no slides"), real(it[3]))
                }
                id.toString()
            }
            else -> throw Broken("a kind of thing that isn't kept")
        }
    }

    fun remove(kind: String, local: String) {
        touched += kind
        when (kind) {
            "heard" -> db.run("DELETE FROM confusions WHERE heard=? AND typed=?", local.substringBefore('\n'), local.substringAfter('\n'))
            "ignored" -> db.run("DELETE FROM ignored WHERE word=?", local)
            "style" -> db.run("DELETE FROM styles WHERE category=?", local)
            "device" -> db.run("DELETE FROM devices WHERE id=?", local)
            else -> {
                // Who speaks in it goes with it, by a trigger, and that counts for all devices.
                if (kind == "note") db.run("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind='speakers' AND local=(SELECT CAST(s.id AS TEXT) FROM speakers s JOIN notes n USING(started) WHERE n.id=?)", local.toLong())
                db.run("DELETE FROM ${kinds.getValue(kind).first} WHERE id=?", local.toLong())
            }
        }
    }

    fun freeName(trigger: String): String {
        var n = 1
        while (true) {
            val free = if (n == 1) "$trigger ($name)" else "$trigger ($name $n)"
            if (!db.has("SELECT 1 FROM snippets WHERE trigger=?", free)) return free
            n++
        }
    }
}

private fun real(v: Any?) = (v as? Number)?.toDouble() ?: throw Broken("not a number")
private fun whole(v: Any?) = when (v) {
    is Long -> v
    is Boolean -> if (v) 1L else 0L
    is Double -> v.toLong()
    else -> throw Broken("not a number")
}
internal fun Map<String, Any?>.real(key: String): Double = real(this[key])
private fun Map<String, Any?>.count(key: String): Long = whole(this[key])
