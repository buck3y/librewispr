package sotto.core.sync

import kotlin.math.abs

// What syncs, and what happens when two devices changed the same thing, after sotto/items.py. The rules are listed in docs/sync-protocol.md.
//
// Each word, snippet, style, dictation and recording is one item. The table sync_items says which item stands for which row here, which version of
// it everyone has, and what both sides last agreed on (`base`). A change is a difference from that. SQLite's triggers point at what may have changed,
// so that not everything has to be compared all the time. They exist only while sync is on.

private val COUNTS = setOf("uses", "n") // numbers that go up on several devices at once
private val QUIET = setOf("uses", "near") // changes with every dictation. Sending it every time would tell the server how many of your words you just used
private const val MANY = 20 // when more than this has vanished, and more than what's left, it's taken for an accident
private val TRUST = listOf("used", "notes", "fixed", "you")

private val TABLES = listOf(
    // state: here (row `local` stands for it), gone (deleted everywhere), hidden (too old for this device only), skipped (a kind that is off here).
    // version, mark: of the envelope that the server has, 0 if none. seen: whose changes are in what was agreed on, and how many of each. dirty: 1 may have changed,
    // 2 has to be sent again anyway, 4 was picked up for sending, and nothing more is known. sent, sent_base, sent_seen: the mark and content of an envelope that is
    // on its way, or whose arrival nobody confirmed. theirs: it came from another device, and nobody changed it here.
    "CREATE TABLE IF NOT EXISTS sync_items(id TEXT PRIMARY KEY, kind TEXT NOT NULL, local TEXT, state TEXT NOT NULL DEFAULT 'here', version INTEGER NOT NULL DEFAULT 0, mark TEXT NOT NULL DEFAULT ''," +
        " base TEXT NOT NULL DEFAULT '{}', dirty INTEGER NOT NULL DEFAULT 1, sent TEXT, sent_base TEXT, seen TEXT NOT NULL DEFAULT '{}', sent_seen TEXT, theirs INTEGER NOT NULL DEFAULT 0)",
    "CREATE UNIQUE INDEX IF NOT EXISTS sync_items_local ON sync_items(kind, local) WHERE local IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS sync_items_dirty ON sync_items(dirty) WHERE dirty",
    "CREATE TABLE IF NOT EXISTS sync_listed(id TEXT PRIMARY KEY, version INTEGER NOT NULL, mark TEXT NOT NULL)", // the inventory of the newest page
    "CREATE TABLE IF NOT EXISTS sync_meta(key TEXT PRIMARY KEY, value TEXT)",
)

private fun short(value: Any?) = b64(hash(Json.bytes(value)).copyOf(9))

/** What to remember of an item to see later which fields changed: a short hash of each, and counts as they are. */
internal fun agreed(data: Map<String, Any?>): Map<String, Any?> = data.filterKeys { it != "device" }.mapValues { (f, v) -> if (f in COUNTS) v else short(v) }

internal fun changed(base: Map<String, Any?>, data: Map<String, Any?>): Set<String> = agreed(data).filter { (f, v) -> f !in base || base[f] != v }.keys

/** Is there a change in [other] that [seen] doesn't have? Both count the changes of each device that went into something. */
fun lacks(seen: Map<String, Long>, other: Map<String, Long>) = other.any { (d, n) -> (seen[d] ?: 0) < n }

private fun both(theirs: String, mine: String) = if (mine.trim() in theirs) theirs else if (theirs.trim() in mine) mine else "$theirs\n\n$mine"

/** Both sides may have changed since [base]. Returns what it becomes, and what has to be kept next to it because it doesn't fit in. */
internal fun merge(kind: String, base: Map<String, Any?>, mine: Map<String, Any?>, theirs: Map<String, Any?>): Pair<Map<String, Any?>, Map<String, Any?>?> {
    val out = LinkedHashMap(theirs)
    var spare: Map<String, Any?>? = null
    val iDid = changed(base, mine)
    val theyDid = changed(base, theirs)
    for (f in theirs.keys) {
        if (f == "device" || f !in mine || f !in iDid) continue
        val m = mine[f]
        val t = theirs[f]
        when {
            f in COUNTS -> {
                val x = m as? Long ?: throw Broken("no $f")
                val y = t as? Long ?: throw Broken("no $f")
                out[f] = if (f in base) y + x - base.whole(f) else if (abs(x) > abs(y)) x else y
            }
            f !in theyDid || m == t -> out[f] = m
            f == "near" -> {
                val a = theirs.obj(f)
                val b = mine.obj(f)
                out[f] = (a.keys + b.keys).associateWith { maxOf(a[it] as? Long ?: 0, b[it] as? Long ?: 0) }.entries.sortedWith(compareBy({ -it.value }, { it.key })).take(30).associate { it.key to it.value }
            }
            f == "sounds" -> out[f] = "${theirs.text(f)},${mine.text(f)}".split(",").map(String::trim).filter(String::isNotEmpty).distinct().joinToString(", ")
            f == "source" -> out[f] = if (TRUST.indexOf(m) > TRUST.indexOf(t)) m else t
            f == "note" || f == "written" -> out[f] = both(theirs.text(f), mine.text(f))
            f == "private" -> out[f] = if (m == 1L) m else t // not for agents: if one of them said so, it is
            f == "title" -> {
                val x = mine.text(f)
                val y = theirs.text(f)
                out[f] = if (y.isNotEmpty() && x.isNotEmpty()) "$y / $x" else y.ifEmpty { x }
            }
            f == "names" -> out[f] = mine.obj(f) + theirs.obj(f) // of the speakers in a recording
            f == "parts" || f == "slides" || f == "voices" -> out[f] = (mine.list(f) + theirs.list(f)).associateBy { (it as? List<*>)?.firstOrNull() as? Long ?: throw Broken("no $f") }.toSortedMap().values.toList()
            f == "text" && (kind == "snippet" || kind == "history") -> spare = mine
        }
    }
    return out to spare
}

/** One item, as the table has it. */
internal class Known(
    val id: String, val kind: String, val local: String?, val state: String, val version: Long, val mark: String, val base: Map<String, Any?>, val dirty: Int, val sent: String?,
    val seen: Map<String, Long>, val theirs: Boolean, val place: Long,
) {
    companion object {
        const val ROW = "id, kind, local, state, version, mark, base, dirty, sent, seen, theirs, rowid"
        fun of(r: Db.Row) = Known(
            r.text(0), r.text(1), if (r.empty(2)) null else r.text(2), r.text(3), r.whole(4), r.text(5), asObject(Json.read(r.text(6))), r.whole(7).toInt(), if (r.empty(8)) null else r.text(8),
            asObject(Json.read(r.text(9))).mapValues { it.value as Long }, r.whole(10) != 0L, r.whole(11),
        )
    }
}

/** Something to send. [over]: the version it replaces. */
internal class Out(val id: String, val version: Long, val over: Long, val item: Map<String, Any?>)

/** Used from one thread at a time. [quietS]: how long counts can wait. */
internal class Items(val db: Db, private val now: () -> Double = { System.currentTimeMillis() / 1000.0 }, private val quietS: () -> Double = { 3600.0 }) {
    val kept = Kept(db)
    /** Things the user should know, about changes that didn't fit together. */
    val clashes = ArrayList<String>()
    private var kinds: Set<String> = emptySet()
    fun knows(kind: String) = kind in kinds

    /** All of [job] or nothing. Afterwards the database is left alone for as long as it was held, so that a dictation gets its turn. */
    fun <T> together(job: () -> T): T {
        val from = System.nanoTime()
        return db.together(job).also { Thread.sleep(((System.nanoTime() - from) / 1_000_000).coerceIn(0, 50)) }
    }

    // --- on and off ------------------------------------------------------------------------------------------------

    /** [me]: this device's id. Sets up the tables if they aren't there, and watches the kinds in [groups] and no others. */
    fun start(me: String, name: String, groups: List<String>) {
        kept.me = me
        kept.name = name
        kinds = groups.flatMap(GROUPS::getValue).toSet()
        together {
            TABLES.forEach { db.run(it) }
            db.run("UPDATE sync_items SET dirty=3 WHERE sent IS NOT NULL") // the app stopped while these were on their way
            for (kind in GROUPS.values.flatten()) kept.watch(kind, kind in kinds)
            for (kind in db.all("SELECT DISTINCT kind FROM sync_items WHERE state='here'") { it.text(0) } - kinds) {
                db.run("DELETE FROM sync_items WHERE kind=? AND version=0 AND state='here'", kind)
                db.run("UPDATE sync_items SET state='skipped', local=NULL, dirty=0 WHERE kind=? AND state='here'", kind)
            }
            if (db.has("SELECT 1 FROM sync_items WHERE state='skipped' AND kind IN (${kinds.joinToString(",") { "'$it'" }})")) set("cursor", 0) // switched on now, or a newer app that knows it: look at everything again
        }
        scan()
    }

    /** Finds what is new, changed or gone by comparing everything here with what was last agreed on. */
    fun scan() {
        for (kind in kinds) {
            val here = kept.all(kind)
            for (some in here.chunked(200)) together { // in steps, so that the app never waits long for the database
                for (local in some) {
                    val row = db.one("SELECT ${Known.ROW} FROM sync_items WHERE kind=? AND local=?", kind, local, row = Known::of)
                    if (row == null) db.run("INSERT INTO sync_items(id, kind, local) VALUES(lower(hex(randomblob(16))),?,?)", kind, local)
                    else if (row.dirty == 0 && kept.read(kind, local)?.let { changed(row.base, it).isNotEmpty() } == true) db.run("UPDATE sync_items SET dirty=1 WHERE id=?", row.id)
                }
            }
            together {
                val gone = db.all("SELECT local FROM sync_items WHERE kind=? AND state='here'", kind) { it.text(0) }.toMutableSet()
                gone -= here.toSet()
                if (gone.isNotEmpty()) gone -= kept.all(kind).toSet()
                if (gone.size > MANY && gone.size > here.size) {
                    // Nobody deletes that much one by one, so it's rather an accident. Don't delete it everywhere: get it back.
                    for (g in gone) db.run("DELETE FROM sync_items WHERE kind=? AND local=?", kind, g)
                    set("cursor", 0)
                    clashes += "${gone.size} things were suddenly missing on this device. Sotto is getting them back from the server. To delete them everywhere, delete them in Sotto"
                } else for (local in gone) {
                    db.run("DELETE FROM sync_items WHERE kind=? AND local=? AND version=0 AND sent IS NULL", kind, local)
                    db.run("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind=? AND local=?", kind, local)
                }
            }
        }
    }

    /**
     * Back to how it was before sync. [clear]: what came from other devices goes from this one, unless somebody changed it here. Otherwise it stays.
     */
    fun stop(clear: Boolean) = together {
        for (t in db.all("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'sync\\_%' ESCAPE '\\'") { it.text(0) }) db.run("DROP TRIGGER $t")
        if (db.has("SELECT 1 FROM sqlite_master WHERE name='sync_items'")) {
            if (clear) {
                for (k in db.all("SELECT ${Known.ROW} FROM sync_items WHERE theirs<>0 AND state='here' AND local IS NOT NULL", row = Known::of)) {
                    if (k.dirty != 0 && kept.read(k.kind, k.local!!)?.let { (changed(k.base, it) - QUIET).isNotEmpty() } == true) continue
                    kept.remove(k.kind, k.local!!)
                }
                for (t in listOf("history", "notes", "speakers")) db.run("DELETE FROM $t WHERE device<>''") // also those of a kind that was switched off meanwhile
                db.run("DELETE FROM devices WHERE name<>''")
            }
        }
        for (t in listOf("sync_items", "sync_listed", "sync_meta")) db.run("DROP TABLE IF EXISTS $t")
        if (kept.me.isNotEmpty()) { // if this phone syncs again later, as a new device, this is still its own
            db.run("DELETE FROM devices WHERE id=?", kept.me)
            db.run("INSERT INTO devices(id, name) VALUES(?, '')", kept.me)
        }
    }

    fun get(key: String): String? = db.one("SELECT value FROM sync_meta WHERE key=?", key) { if (it.empty(0)) null else it.text(0) }
    fun number(key: String): Long = get(key)?.toLongOrNull() ?: 0
    fun set(key: String, value: Any) {
        db.run("INSERT OR REPLACE INTO sync_meta VALUES(?,?)", key, value.toString())
    }

    /** Both devices rewrote the same text. Mine becomes one of its own. */
    private fun keepBeside(kind: String, mine: Map<String, Any?>) {
        if (kind == "snippet") {
            kept.write(kind, null, mine + ("trigger" to kept.freeName(mine.text("trigger"))))
            clashes += "The snippet \"${mine.text("trigger")}\" was changed on two devices. Both are kept"
        } else {
            kept.write(kind, null, mine + ("ts" to mine.real("ts") + 0.001))
            clashes += "A dictation was corrected differently on two devices. Both are kept"
        }
    }

    // --- what came in ----------------------------------------------------------------------------------------------

    private fun map(id: String, kind: String, local: String?, state: String, version: Long, mark: String, base: Map<String, Any?>, seen: Map<String, Long>, dirty: Int, theirs: Boolean) {
        if (local != null) db.run("DELETE FROM sync_items WHERE kind=? AND local=? AND id<>?", kind, local, id)
        db.run(
            "INSERT OR REPLACE INTO sync_items(id, kind, local, state, version, mark, base, seen, dirty, theirs) VALUES(?,?,?,?,?,?,?,?,?,?)",
            id, kind, local, state, version, mark, Json.write(base), Json.write(seen), dirty, if (theirs) 1 else 0,
        )
    }

    /** An envelope was opened, and it's newer than what we have. All of it happens, or nothing. Only inside [together]. */
    fun take(id: String, version: Long, mark: String, item: Map<String, Any?>) {
        db.run("SAVEPOINT one")
        try {
            open(id, version, mark, item)
        } catch (e: Exception) {
            db.run("ROLLBACK TO one")
            if (e is Db.Refused) throw Broken("an item that this version can't read") // what is in the envelope, not a fault of ours
            throw e
        } finally {
            db.run("RELEASE one")
        }
    }

    private fun open(id: String, version: Long, mark: String, item: Map<String, Any?>) {
        val kind = item.text("kind")
        val seen = item.obj("seen").mapValues { number(it.value) }
        val row = known(id)
        val had = row?.seen.orEmpty()
        val from = row?.theirs ?: false
        // Does whoever sent this not know all that is in ours, whatever its version says? A backup was restored, or something was damaged or held back.
        val missed = lacks(seen, had)
        if (missed && !lacks(had, seen) && row!!.state in setOf("here", "gone")) return map(id, kind, row.local, row.state, version, mark, row.base, had, row.dirty or 2, from) // nothing new in it either: ours goes there again
        val every = (seen.keys + had.keys).associateWith { maxOf(seen[it] ?: 0, had[it] ?: 0) }
        val base = if (missed) emptyMap() else row?.base.orEmpty()
        val mine = row?.local?.takeIf { row.dirty != 0 || missed }?.let { kept.read(kind, it) }
        if (item["gone"] == true) {
            // Someone changed it here meanwhile: it stays, and goes back to the others. And who speaks in a recording stays with it: if that goes too, it takes this along.
            if (mine != null && (changed(base, mine) - QUIET).isNotEmpty() || kind == "speakers" && row?.local != null && kept.hasRecording(row.local)) {
                return map(id, kind, row.local, "here", version, mark, emptyMap(), every, 1, from)
            }
            map(id, kind, null, "gone", version, mark, emptyMap(), seen, 0, false)
            row?.local?.let { kept.remove(kind, it) }
            return
        }
        if (kind !in kinds) return map(id, kind, null, "skipped", version, mark, emptyMap(), seen, 0, false)
        val data = item.obj("data")
        val theirs = agreed(data)
        if (row?.state == "hidden") return map(id, kind, null, "hidden", version, mark, theirs, seen, 0, false)
        if (row?.state == "gone" && row.dirty != 0 && (changed(base, data) - QUIET).isEmpty()) return map(id, kind, null, "gone", version, mark, theirs, every, 1, false) // deleted here, and only counted there
        var local = row?.local
        var merged = data
        var spare: Map<String, Any?>? = null
        var came = from
        if (local != null) {
            if (mine != null) merge(kind, base, mine, data).let { merged = it.first; spare = it.second }
        } else {
            local = kept.find(kind, data)
            if (local != null) {
                // The same thing, added on two devices. If both are out there already, the lower id stays and the other one is deleted.
                val other = db.one("SELECT ${Known.ROW} FROM sync_items WHERE kind=? AND local=?", kind, local, row = Known::of)
                merge(kind, emptyMap(), kept.read(kind, local) ?: data, data).let { merged = it.first; spare = it.second }
                val sent = other != null && (other.version != 0L || other.sent != null)
                if (sent && other.id < id) {
                    kept.write(kind, local, merged)
                    db.run("UPDATE sync_items SET dirty=dirty|1 WHERE id=?", other.id)
                    map(id, kind, null, "gone", version, mark, theirs, seen, 1, false)
                    spare?.let { keepBeside(kind, it) }
                    return
                }
                if (sent) db.run("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE id=?", other.id)
                came = other?.theirs ?: false
            } else {
                came = true
            }
        }
        local = kept.write(kind, local, merged)
        val news = merged != data
        // Without news of our own, remember it as it reads back here. Otherwise two apps that write numbers differently would correct each other for ever.
        map(id, kind, local, "here", version, mark, if (news) theirs else agreed(kept.read(kind, local) ?: data), if (news) every else seen, if (news) 1 else 0, came)
        spare?.let { keepBeside(kind, it) }
    }

    // --- what goes out ----------------------------------------------------------------------------------------------

    private fun countsToo() = now() - (get("counts_at")?.toDoubleOrNull() ?: 0.0) > quietS()

    /** Is there anything to send now? Cheap, and may say yes for things that turn out not to be. */
    fun waiting(): Boolean {
        val counts = countsToo()
        return db.all("SELECT ${Known.ROW} FROM sync_items WHERE dirty LIMIT 200", row = Known::of).any {
            counts || it.dirty > 1 || it.kind != "word" || it.version == 0L || it.state != "here" || (changed(it.base, kept.read("word", it.local!!).orEmpty()) - QUIET).isNotEmpty()
        }
    }

    /** Everything that changed here, in batches. Call [leaving] for every one in a batch, and then [arrived] or [returned]. */
    fun outgoing(over: Map<String, Long>) = object : Iterator<List<Out>> {
        private var after = 0L
        private var done = false
        private val counts = countsToo()
        private var ready: List<Out>? = null

        override fun hasNext(): Boolean {
            while (ready == null && !done) ready = look().takeIf { it.isNotEmpty() }
            return ready != null
        }
        override fun next() = if (hasNext()) ready!!.also { ready = null } else throw NoSuchElementException()

        private fun look(): List<Out> = together {
            val batch = ArrayList<Out>()
            var weight = 0
            val rows = db.all("SELECT ${Known.ROW} FROM sync_items WHERE dirty AND rowid>? ORDER BY rowid LIMIT 1000", after, row = Known::of)
            done = rows.size < 1000
            for (r in rows) {
                if (batch.size == MOST || weight > WEIGHT) {
                    done = false
                    break
                }
                after = r.place
                val news: Boolean
                val item: Map<String, Any?>
                if (r.state == "gone") {
                    if (r.version == 0L && r.id !in over) { // it never got there
                        db.run("DELETE FROM sync_items WHERE id=?", r.id)
                        continue
                    }
                    item = mapOf("kind" to r.kind, "gone" to true)
                    news = r.base.isNotEmpty()
                } else {
                    val data = if (r.state == "here" && r.kind in kinds) kept.read(r.kind, r.local!!) else null
                    val fresh = data?.let { changed(r.base, it) }.orEmpty()
                    if (data == null || fresh.isEmpty() && r.dirty < 2) {
                        db.run("UPDATE sync_items SET dirty=0 WHERE id=?", r.id)
                        continue
                    }
                    if (r.kind == "word" && r.version != 0L && QUIET.containsAll(fresh) && r.dirty < 2) {
                        if (!counts) continue
                        set("counts_at", now())
                    }
                    if (r.theirs && !QUIET.containsAll(fresh)) db.run("UPDATE sync_items SET theirs=0 WHERE id=?", r.id) // now it's this person's as well
                    news = fresh.isNotEmpty()
                    item = mapOf("kind" to r.kind, "data" to data)
                    weight += Json.bytes(item).size
                }
                val me = kept.me.take(8)
                val replaces = over[r.id] ?: r.version
                batch += Out(r.id, maxOf(r.version, replaces) + 1, replaces, item + ("seen" to if (news) r.seen + (me to (r.seen[me] ?: 0) + 1) else r.seen))
                db.run("UPDATE sync_items SET dirty=4 WHERE id=?", r.id) // until `leaving`, in case the app is killed before that
            }
            batch
        }
    }

    /** [mark]: null if it can't be sent at all. */
    fun leaving(id: String, mark: String?, item: Map<String, Any?>) {
        val data = if (item["data"] == null) emptyMap() else item.obj("data")
        db.run("UPDATE sync_items SET dirty=dirty&~4, sent=?, sent_base=?, sent_seen=? WHERE id=?", mark, Json.write(agreed(data)), Json.write(item["seen"]), id)
    }

    fun arrived(id: String, version: Long, mark: String) {
        db.run("UPDATE sync_items SET version=?, mark=?, base=sent_base, seen=sent_seen, sent=NULL, dirty=dirty&1 WHERE id=?", version, mark, id)
    }

    /** [surely]: the server said no. Otherwise the answer got lost, and the envelope may have arrived all the same. */
    fun returned(ids: Collection<String>, surely: Boolean = true) {
        for (id in ids) db.run("UPDATE sync_items SET dirty=dirty|2${if (surely) ", sent=NULL" else ""} WHERE id=?", id)
    }

    /** The server lost this or has an older one: send ours once more. False if we don't have it. */
    fun again(id: String) = db.run("UPDATE sync_items SET dirty=dirty|2 WHERE id=? AND state IN ('here','gone')", id) > 0

    fun known(id: String): Known? = db.one("SELECT ${Known.ROW} FROM sync_items WHERE id=?", id, row = Known::of)
    fun marks(): Map<String, Mark> = db.all("SELECT id, version, mark FROM sync_items WHERE version>0") { it.text(0) to Mark(it.whole(1), it.text(2)) }.toMap()
    fun ids(): List<String> = db.all("SELECT id FROM sync_items WHERE version>0") { it.text(0) }

    /** Of everything here, without putting all of it into memory as objects: this is worked out every time. */
    fun inventory(): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        db.all("SELECT id, version, mark FROM sync_items WHERE version>0 ORDER BY id") {
            out.write(unhex(it.text(0)))
            out.write(u64(it.whole(1)))
            out.write(unhex(it.text(2)))
        }
        return out.toByteArray()
    }

    // --- the inventory of the newest page -------------------------------------------------------------------------------

    fun list(marks: Map<String, Mark>) {
        db.run("DELETE FROM sync_listed")
        for ((id, m) in marks) db.run("INSERT INTO sync_listed VALUES(?,?,?)", id, m.version, m.mark)
    }
    fun listed(id: String): Mark? = db.one("SELECT version, mark FROM sync_listed WHERE id=?", id) { Mark(it.whole(0), it.text(1)) }
    fun listed(): Map<String, Mark> = db.all("SELECT id, version, mark FROM sync_listed") { it.text(0) to Mark(it.whole(1), it.text(2)) }.toMap()
    fun missing(): Long = db.one("SELECT COUNT(*) FROM sync_listed l WHERE l.version>COALESCE((SELECT version FROM sync_items i WHERE i.id=l.id), 0)") { it.whole(0) }!!
    /** What is here, but isn't on the list and isn't older than what is, has to be sent again. */
    fun againUnlisted() = db.run(
        "UPDATE sync_items SET dirty=dirty|2 WHERE version>0 AND state IN ('here','gone') AND version>=COALESCE((SELECT version FROM sync_listed l WHERE l.id=sync_items.id), 0)" +
            " AND NOT EXISTS (SELECT 1 FROM sync_listed l WHERE l.id=sync_items.id AND l.version=sync_items.version AND l.mark=sync_items.mark)",
    )

    private companion object {
        const val MOST = 200
        const val WEIGHT = 2_500_000
    }
}

/** The user is about to delete these rows, so they go from the other devices as well. Anything else that takes them away here only hides what came from another device: see [Kept.watch]. */
fun Db.deleting(kind: String, ids: List<Long>?) {
    if (!has("SELECT 1 FROM sqlite_master WHERE name='sync_items'")) return
    if (ids == null) run("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind=? AND local IS NOT NULL", kind)
    else for (id in ids) run("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind=? AND local=?", kind, id.toString())
}
