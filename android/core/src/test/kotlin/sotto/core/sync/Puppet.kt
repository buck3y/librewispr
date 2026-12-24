package sotto.core.sync

import sotto.core.Store
import sotto.core.useNames
import java.io.File

/**
 * A phone without a phone: the app's own store and sync, told what to do line by line, so that android/tools/sync_test.py can let it meet the real desktop app and
 * the real server. Each line is {"do": …, …}, and so is each answer: {"ok": …}, {"trouble": …, "why": …} or {"broken": …}.
 */
fun main(args: Array<String>) {
    useNames()
    val folder = File(args[0]).apply { mkdirs() }
    val out = System.out
    System.setOut(System.err) // nothing else may end up between the answers
    val phone = Phone(folder, args[1])
    for (line in System.`in`.bufferedReader().lineSequence()) {
        val answer: Map<String, Any?> = try {
            mapOf("ok" to phone.act(asObject(Json.read(line))).let { if (it == Unit) null else it })
        } catch (e: Trouble) {
            mapOf("trouble" to e.message, "why" to e.why)
        } catch (e: Exception) {
            mapOf("broken" to e.stackTraceToString())
        }
        out.println(Json.write(answer))
        out.flush()
    }
}

private class Phone(private val folder: File, private val name: String) {
    private var quiet = 3600.0
    private var again = 3600.0
    private var slow = 60_000L
    private val notices = ArrayList<String>()
    private lateinit var db: JdbcDb
    private lateinit var store: Store
    private lateinit var sync: Sync
    private var meeting: ComeIn? = null

    init {
        open()
    }

    private fun open() {
        db = JdbcDb(File(folder, "sotto.db"))
        store = Store(db, File(folder, "sound"))
        sync = Sync(db, FileVault(File(folder, "keys")), Pace(again, { quiet }, slow)) { notices += it }
    }

    fun act(q: Map<String, Any?>): Any? {
        fun s(key: String) = q.text(key)
        return when (s("do")) {
            // the user
            "add_word" -> store.addWord(s("word"), s("sounds"))
            "delete_word" -> store.deleteWord(store.words().first { it.word == s("word") })
            "words" -> store.words().map { mapOf("id" to it.id, "word" to it.word, "sounds" to it.sounds, "source" to it.source, "uses" to it.uses) }
            "add_snippet" -> store.saveSnippet(s("trigger"), s("text"))
            "delete_snippet" -> store.deleteSnippet(store.snippets().first { it.trigger == s("trigger") }.id)
            "snippets" -> store.snippets().associate { it.trigger to it.text }
            "learn_use" -> store.learnUse(s("text"))
            "bring" -> store.bring(s("text")).toString()
            "say" -> {
                store.add(s("text").lowercase(), s("text"), 3.0, 500, keep = true, app = "org.example.notes", polished = true)
                Thread.sleep(2)
            }
            "fail" -> store.keepFailed(listOf(ByteArray(64000)), null, "It broke")
            "history" -> store.history().map { mapOf("id" to it.id, "text" to it.text, "from" to it.from, "failed" to it.failed) }
            "edit_history" -> store.fix(q.whole("id"), s("text"), q["learn"] == true)
            "delete_history" -> store.forget(q["id"] as Long?)
            "older" -> db.run("UPDATE history SET ts=ts-?", q["seconds"])
            "prune" -> store.prune(q.whole("days").toInt())
            "set_style" -> store.setStyle(s("category"), s("style"))
            "styles" -> db.all("SELECT category, style, note FROM styles") { it.text(0) to listOf(it.text(1), it.text(2)) }.toMap()
            "fix" -> store.personal().fix(s("text")).first
            "confusions" -> db.all("SELECT heard, typed, n FROM confusions ORDER BY heard, typed") { listOf(it.text(0), it.text(1), it.whole(2)) }
            "notes" -> db.all("SELECT id, started, title, written, private FROM notes ORDER BY started") {
                mapOf(
                    "started" to it.real(1), "title" to it.text(2), "written" to it.text(3), "private" to it.whole(4),
                    "parts" to db.all("SELECT text FROM parts WHERE note=? ORDER BY n", it.whole(0)) { p -> p.text(0) },
                    "names" to db.all("SELECT names FROM speakers WHERE started=?", it.real(1)) { p -> Json.read(p.text(0)) }.firstOrNull(),
                )
            }
            "totals" -> store.totals().words
            "tables" -> db.all("SELECT name FROM sqlite_master WHERE name LIKE 'sync%'") { it.text(0) }
            // sync
            "come_in" -> {
                meeting?.no()
                meeting = (q["link"] as? String)?.let(JoinLink::read).let { l -> if (l != null) ComeIn(sync, l.server, l.room, name, l.key, slow) else ComeIn(sync, s("address"), s("room"), name, "", slow) }
            }
            "look" -> meeting!!.let {
                it.look()
                listOf(it.stage.name.lowercase(), it.number)
            }
            "yes" -> meeting!!.yes()
            "no" -> meeting!!.no()
            "round" -> try {
                sync.round()
            } finally {
                if (sync.touched().isNotEmpty()) store.reread()
                notices += sync.clashes()
            }
            "waiting" -> sync.waiting()
            "switch" -> sync.switch(s("group"), q["on"] == true)
            "move" -> sync.move(s("address"))
            "remove" -> sync.remove(s("device"))
            "leave" -> try {
                sync.leave()
            } finally {
                store.reread()
            }
            "forget" -> {
                sync.forget(clear = q["keep"] != true)
                store.reread()
            }
            "on" -> sync.on
            "id" -> sync.id
            "devices" -> sync.devices().map { mapOf("id" to it.id, "name" to it.name, "here" to it.here, "seen" to it.seen) }
            "marks" -> sync.marks().entries.associate { (id, m) -> id to listOf(m.version, m.mark) }
            "page" -> sync.newest().let { mapOf("hash" to b64(it.hash), "n" to it.n, "epoch" to it.epoch, "ways" to it.ways.keys, "devices" to it.devices.keys) }
            "notices" -> notices.toList().also { notices.clear() }
            "sql" -> db.run(s("sql"))
            "outgoing" -> sync.pickUp() // the first thing that push does, and then the app is killed
            "keys" -> File(folder, "keys").takeIf(File::exists)?.readText()
            "pace" -> {
                q["quiet"]?.let { quiet = (it as Number).toDouble() }
                q["again"]?.let { again = (it as Number).toDouble() }
                q["slow"]?.let { slow = it as Long }
                restart()
            }
            "restart" -> restart()
            else -> error("Nobody taught me ${s("do")}")
        }
    }

    /** As if the app was killed and started again. */
    private fun restart() {
        db.close()
        open()
    }
}
