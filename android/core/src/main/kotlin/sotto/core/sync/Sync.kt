package sotto.core.sync

/** Where the keys are kept. What is in there is never written anywhere else. */
interface Vault {
    /** Null: nothing is kept. Throws if it can't be read. */
    fun read(): ByteArray?
    fun write(secret: ByteArray)
    fun delete()
}

/** One of the account's devices. [seen]: when it last signed a receipt, in seconds since 1970. */
data class Device(val id: String, val name: String, val here: Boolean, val seen: Long)

/** For tests: how long to wait, in seconds. */
class Pace(val again: Double = 3600.0, val quiet: () -> Double = { 3600.0 }, val slowMs: Long = 60_000)

/**
 * Sync between a person's own devices, through a server that can't read any of it, after sotto/sync.py. docs/sync-protocol.md explains how and why.
 * One device. Everything here may take a while, so it's called from one background thread.
 * @param notice called with things that the user should know
 */
class Sync(db: Db, private val vault: Vault, private val pace: Pace = Pace(), private val notice: (String) -> Unit = {}) {
    private val items = Items(db, quietS = pace.quiet)

    /** Everything that is kept in the vault. */
    private class State(val server: String, val name: String, val me: Keys, val account: ByteArray, val on: Map<String, Boolean>, val pages: List<Page>, val keys: Map<Long, ByteArray>) {
        fun write() = Json.bytes(
            mapOf(
                "v" to 1, "server" to server, "name" to name, "account" to b64(account), "on" to on, "pages" to pages.map(Page::wire), "keys" to keys.entries.associate { "${it.key}" to b64(it.value) },
            ) + me.secrets(),
        )
        fun but(server: String = this.server, on: Map<String, Boolean> = this.on, pages: List<Page> = this.pages, keys: Map<Long, ByteArray> = this.keys) = State(server, name, me, account, on, pages, keys)

        companion object {
            fun read(raw: ByteArray): State {
                val d = Json.readObject(raw)
                return State(
                    d.text("server"), d.text("name"), Keys(unb64(d["sign"], 32), unb64(d["box"], 32)), unb64(d["account"], 16), d.obj("on").mapValues { it.value == true }, d.list("pages").map(Page::read),
                    d.obj("keys").entries.associate { (e, k) -> e.toLong() to unb64(k, 32) },
                )
            }
        }
    }

    private var state: State? = null
    private val now get() = state ?: error("sync is off")
    private lateinit var server: Server
    /** What the server has, where that's older than what we have. */
    private val over = HashMap<String, Long>()
    /** When each device last signed a receipt. */
    private val seen = HashMap<String, Long>()
    private fun seconds() = System.currentTimeMillis() / 1000

    init {
        val kept = vault.read()
        if (kept != null) open(State.read(kept)) else items.stop(clear = false)
    }

    // --- what this device knows ------------------------------------------------------------------------------------

    val on get() = state != null
    val address get() = now.server
    val name get() = now.name
    val id get() = now.me.id
    fun has(group: String) = now.on[group] == true
    private val page get() = now.pages.last()
    /** Things that didn't fit together, for the user. They are told once. */
    fun clashes(): List<String> = items.clashes.toList().also { items.clashes.clear() }
    /** Kinds that others have changed here since the last time somebody asked. */
    fun touched(): Set<String> = items.kept.touched.toSet().also { items.kept.touched.clear() }
    fun waiting() = on && items.waiting()

    // For the tests, which look behind the curtain.
    internal fun marks() = items.marks()
    internal fun newest() = page
    internal fun pickUp() = items.outgoing(over).run { if (hasNext()) next().size else 0 }

    private fun open(s: State) {
        state = s
        server = Server(s.server, pace.slowMs)
        over.clear()
        seen.clear()
        watch()
    }
    private fun watch() = items.start(id, name, listOf("words") + (GROUPS.keys - "words").filter(::has))

    private fun save(s: State) {
        vault.write(s.write())
        state = s
    }

    fun devices(): List<Device> {
        val names = items.db.all("SELECT id, name FROM devices") { it.text(0) to it.text(1) }.toMap()
        return page.devices.keys.map { Device(it, names[it].orEmpty().ifEmpty { if (it == id) name else "New device" }, it == id, seen[it] ?: 0) }
    }

    fun switch(group: String, on: Boolean) {
        require(group in GROUPS && group != "words")
        save(now.but(on = now.on + (group to on)))
        watch()
    }

    /** The server has a new address. */
    fun move(address: String) = sensible {
        val there = Server(checkAddress(address), pace.slowMs)
        if (!there.logIn(now.me).contentEquals(now.account)) throw Trouble("That server has another account for this device")
        save(now.but(server = there.address))
        server = there
    }

    /** This device now belongs to an account. */
    internal fun begin(server: String, name: String, me: Keys, account: ByteArray, pages: List<Page>, keys: Map<Long, ByteArray>) {
        items.stop(clear = false) // whatever an earlier attempt left
        val s = State(server, name.trim().take(60).ifEmpty { "Phone" }, me, account, mapOf("history" to false, "recordings" to false), pages, keys)
        save(s)
        open(s)
    }

    /** This device leaves, and the others get a new key. It has to work without the server too: then the others still list this one, and can remove it. */
    fun leave() {
        try {
            remove(id)
        } finally {
            forget()
        }
    }

    /** The keys go. [clear]: and with them everything that came from other devices. What was said, added or changed here stays in any case. */
    fun forget(clear: Boolean = true) {
        state = null
        try {
            items.stop(clear) // first, because if the app is killed right now, the keys are what brings it back here
        } finally {
            vault.delete()
        }
    }

    // --- the register ------------------------------------------------------------------------------------------------

    /** Runs [ask], logging in first if that's needed. [withKeys]: what it sends was made with the keys and pages from before. */
    private fun <T> asMember(withKeys: Boolean = false, ask: () -> T): T {
        for (attempt in 0..1) {
            if (server.token.isEmpty()) {
                if (!server.logIn(now.me).contentEquals(now.account)) throw Trouble("The server mixed up two accounts")
                val changed = try { // a server that was restored from a backup has forgotten who was logged in
                    sameRegister()
                } catch (e: Exception) {
                    server.token = ""
                    throw e
                }
                if (changed && withKeys) throw busy()
            }
            try {
                return ask()
            } catch (e: Trouble) {
                if (e.why != "log in" || attempt == 1) throw e
                server.token = ""
            }
        }
        error("never")
    }

    private fun turnPages() {
        val got = asMember { server.call("GET", "/v1/pages", null, "after" to page.n) }["pages"] as? List<*>
        for (wire in got.orEmpty()) {
            val next = Page.read(wire)
            check(next, page)
            if (id !in next.devices) throw signedOut()
            val before = page
            save(now.but(pages = now.pages + next, keys = now.keys + next.contentKeys(now.me)))
            tellChanges(before)
        }
        fetchList()
    }

    /**
     * After a backup was restored, somebody may have written in the server's older register before this device was back, so that it goes on differently from ours.
     * As with everything else, what reached the server first keeps its place. What was changed in ours is done once more on top of it, before anything else is sent.
     * True if this device now has other pages than before.
     */
    private fun sameRegister(): Boolean {
        repeat(5) {
            val newest = server.call("GET", "/v1/pages", null, "after" to page.n - 1)["pages"] as? List<*>
            if (!newest.isNullOrEmpty() && Page.read(newest[0]).hash.contentEquals(page.hash)) return false
            val theirs = allPages(server)
            val ours = now.pages
            val shared = theirs.zip(ours).indexOfFirst { (a, b) -> !a.hash.contentEquals(b.hash) }.let { if (it < 0) theirs.size else it }
            if (shared == theirs.size) return false // only shorter: putPagesBack does that
            if (goOnFrom(theirs, shared)) return true
        }
        throw Trouble("Your devices are changing too much right now. Try again in a minute")
    }

    /** [theirs]: the server's register, whose first [shared] pages are ours too. False if somebody wrote another page meanwhile. */
    private fun goOnFrom(theirs: List<Page>, shared: Int): Boolean {
        if (shared == 0) check(theirs[0], now.pages[0]) // somebody else's
        val old = page
        val new = theirs.last()
        val trusted = old.everyone.toMutableSet()
        for (i in shared until theirs.size) {
            check(theirs[i], theirs[i - 1])
            if (theirs[i].by !in trusted) { // a device that was removed here, or a phrase that was replaced: that may be a thief
                throw Trouble(
                    "The server was restored from a backup, and then a device or a phrase that you had taken away changed your list of devices. Sync has stopped. " +
                        "Stop it on all your devices and set it up again", "forged",
                )
            }
            trusted += theirs[i].everyone - theirs[i - 1].everyone
        }
        if (id !in new.devices) throw signedOut()
        val root = now.pages[shared - 1]
        val here = now.pages.drop(shared)
        val gone = root.everyone - old.everyone
        val devices = new.devices.filterKeys { it !in gone }.mapValues { it.value.box }.toMutableMap()
        val ways = new.ways.filterKeys { it !in gone }.mapValues { it.value.kind to it.value.box }
        for ((before, p) in (listOf(root) + here).zip(here)) {
            if (p.by in devices || p.by in ways) for (d in p.devices.keys - before.devices.keys) if (d in old.devices && theirs.none { d in it.devices }) devices[d] = old.devices.getValue(d).box
        }
        var keys = new.contentKeys(now.me)
        var pages = theirs
        if (devices.keys != new.devices.keys || ways.keys != new.ways.keys) {
            val (marks, seq) = survey(server, new, keys)
            if (gone.any { it in new.everyone }) keys = keys + (keys.keys.max() + 1 to Sodium.random(32))
            val mine = Page.write(now.me, new, keys, devices, ways, seq, inventory(marks))
            if (!post(server, mine, marks, seq)) return false
            pages = theirs + mine
        }
        items.together {
            items.set("listed_page", 0)
            items.set("cursor", 0)
        }
        over.clear()
        save(now.but(pages = pages, keys = keys))
        tellChanges(old)
        if (page.ways.isEmpty()) notice("The server was restored from a backup, and there's no recovery phrase any more. Make a new one on a computer")
        return true
    }

    /** The marks of everything on the server that is really ours, without keeping any of it. */
    private fun survey(server: Server, page: Page, keys: Map<Long, ByteArray>): Pair<Map<String, Mark>, Long> {
        val listed = getList(server, page) ?: throw Trouble("The server left out the list of what should be there. Nothing was changed")
        val marks = HashMap<String, Mark>()
        var after = 0L
        while (true) {
            val got = Answer(server.call("GET", "/v1/items", null, "after" to after), after)
            for (r in got.rows) {
                if (runCatchingBroken { unseal(r, page, keys, listed[r.id]) } != null) marks[r.id] = Mark(r.version, r.mark)
                after = maxOf(after, r.seq)
            }
            if (!got.more) return marks to got.seq
        }
    }

    private fun tellChanges(before: Page) {
        if ((page.devices.keys - before.devices.keys).isNotEmpty()) notice("Another device was let in. If that wasn't you, remove it here, and make a new recovery phrase on a computer")
        if (page.ways.keys != before.ways.keys && page.ways.isNotEmpty()) notice("The recovery phrase was changed on another device. The old one doesn't work any more")
    }

    private fun fetchList() {
        val listed = getList(server, page)
        items.together {
            items.list(listed.orEmpty())
            items.set("listed_page", if (listed == null) 0 else page.n) // 0: compare() says so, and the next round asks again
            items.set("check_list", 1)
            // What this device sent before it knew this page, and whoever wrote the page hadn't seen, may be sealed with a key that the others don't trust any more.
            if (listed != null) items.againUnlisted()
        }
    }

    private fun post(server: Server, page: Page, marks: Map<String, Mark>?, seq: Long): Boolean = try {
        server.call("POST", "/v1/pages", mapOf("page" to page.wire(), "list" to marks?.let { b64(inventory(it)) }, "seq" to seq))
        true
    } catch (e: Trouble) {
        if (e.why != "changed") throw e
        false
    }

    /** [change] edits who belongs. Needs to have seen everything first, because the page says what there is. */
    private fun writePage(rotate: Boolean, change: (MutableMap<String, ByteArray>) -> Unit) {
        repeat(5) {
            pull()
            push()
            val devices = page.devices.mapValues { it.value.box }.toMutableMap()
            change(devices)
            val keys = if (rotate) now.keys + (now.keys.keys.max() + 1 to Sodium.random(32)) else now.keys
            val marks = items.marks()
            val seq = items.number("cursor")
            val new = Page.write(now.me, page, keys, devices, page.ways.mapValues { it.value.kind to it.value.box }, seq, inventory(marks))
            if (asMember(withKeys = true) { post(server, new, marks, seq) }) {
                save(now.but(pages = now.pages + new, keys = keys))
                items.together {
                    items.list(marks)
                    items.set("listed_page", new.n)
                    items.set("unlisted", 0)
                }
                return
            }
        }
        throw Trouble("Your devices are changing too much right now. Try again in a minute")
    }

    /** Takes a device away, and changes the key for everything after it. */
    fun remove(device: String) = sensible { writePage(rotate = true) { it.remove(device) } }

    // --- one round --------------------------------------------------------------------------------------------------

    /** Fetch what others changed, send what changed here, and leave a receipt. */
    fun round() = sensible {
        pull()
        push()
        if (items.number("unlisted") != 0L) writePage(rotate = false) {} // see putPagesBack
        signReceipt()
    }

    /** One envelope as the server sent it. */
    private class Row(val id: String, val version: Long, val epoch: Long, val seq: Long, val envelope: ByteArray) {
        val mark = hex(hash(envelope))
    }

    /** An answer about items, checked: complete, and in order, so that a server can't keep us going round in circles. */
    private class Answer(got: Map<String, Any?>, after: Long) {
        val seq = number(got["seq"])
        val page = number(got["page"])
        val more = got["more"] as? Boolean ?: throw Broken("not what was asked for")
        val receipts = got["receipts"] as? List<*> ?: emptyList<Any?>()
        val rows: List<Row>

        init {
            var last = after
            rows = got.list("items").map {
                val i = asObject(it)
                Row(hex(unb64(i["id"], 16)), number(i["version"]), number(i["epoch"]), number(i["seq"]), unb64(i["envelope"])).also { r ->
                    if (r.version == 0L || r.seq <= last || r.seq > seq) throw Broken("numbers that don't fit")
                    last = r.seq
                }
            }
            if (more && rows.isEmpty()) throw Broken("more, but nothing")
        }
    }

    private fun unseal(r: Row, page: Page, keys: Map<Long, ByteArray>, listed: Mark?): Map<String, Any?> {
        val key = keys[r.epoch]
        if (key == null || r.epoch < page.epoch && listed != Mark(r.version, r.mark)) throw Broken("sealed with a key that isn't in use")
        return unseal(key, page.account, unhex(r.id), r.version, r.epoch, r.envelope)
    }

    private fun pull(everything: Boolean = false) {
        if (everything) items.together {
            items.set("cursor", 0)
            items.set("receipt", "")
        }
        val start = items.number("cursor")
        var cursor = start
        val found = HashSet<String>()
        var older = 0
        var damaged = 0
        var got: Answer
        while (true) {
            val raw = asMember { server.call("GET", "/v1/items", null, "after" to cursor) }
            if (items.number("cursor") != cursor || start != 0L && forgotten(raw)) return pull(everything = true) // logging in has changed more than that, or a backup was restored: then the numbers don't say what is new
            got = Answer(raw, cursor)
            if (got.page > page.n) turnPages() else if (got.page < page.n) putPagesBack(got.page, got.seq)
            if (items.number("listed_page") != page.n) fetchList()
            if (got.seq < cursor) return pull(everything = true) // it knows less than it did: a restored backup, or worse
            for (some in got.rows.chunked(100)) { // in small steps, so that the app never waits long for the database
                val opened = some.map { r -> r to runCatchingBroken { unseal(r, page, now.keys, if (r.epoch < page.epoch) items.listed(r.id) else null) } }
                items.together {
                    for ((r, item) in opened) {
                        found += r.id
                        when (take(r, item)) {
                            Was.OLDER -> older++
                            Was.DAMAGED -> damaged++
                            Was.FINE -> {}
                        }
                    }
                    cursor = some.last().seq
                    items.set("cursor", cursor)
                }
            }
            if (!got.more) break
        }
        items.together {
            items.set("cursor", got.seq)
            if (start == 0L) for (lost in items.ids()) if (lost !in found && sendAgain(lost, 0)) older++
        }
        if (older > 0) notice("The server went back to an older state, as it does when a backup is restored. This device is putting back $older thing${if (older == 1) "" else "s"}. If you didn't restore a backup, find out why")
        if (damaged > 0) notice(if (damaged == 1) "1 thing on the server was damaged, or not from your devices, and was ignored" else "$damaged things on the server were damaged, or not from your devices, and were ignored")
        compare(got, whole = start == 0L)
    }

    private enum class Was { FINE, OLDER, DAMAGED }

    /** One envelope from the server. [item]: what was in it, null if it didn't open. Was it older than ours, or damaged? */
    private fun take(r: Row, item: Map<String, Any?>?): Was {
        val known = items.known(r.id)
        val have = known?.version ?: 0
        if (known != null && known.sent == r.mark) { // our own: it did arrive, only the answer got lost
            items.arrived(r.id, r.version, r.mark)
        } else if (r.version < have) {
            return if (sendAgain(r.id, r.version)) Was.OLDER else Was.FINE
        } else if (r.version > have || r.mark != known!!.mark || known.state == "skipped" && items.knows(known.kind)) {
            try {
                items.take(r.id, r.version, r.mark, item ?: throw Broken("doesn't open"))
            } catch (e: Broken) {
                sendAgain(r.id, r.version)
                return Was.DAMAGED
            }
        }
        return Was.FINE
    }

    /** The server has an older or a damaged version of something. [there]: which one, 0 for none. */
    private fun sendAgain(id: String, there: Long): Boolean {
        if (there >= TOP - 1 || !items.again(id)) return false
        over[id] = there
        return true
    }

    /** The server has forgotten pages that this device has, for example that another one was removed. */
    private fun putPagesBack(n: Long, seq: Long) {
        val listed = if (items.number("listed_page") == page.n) items.listed() else null
        items.together { items.set("unlisted", if (listed == null) 1 else 0) } // this device never got what belongs to the newest page. So it has to write one more, or the server has none
        var done = false
        try {
            for (p in now.pages.drop(n.toInt())) if (!post(server, p, if (p === page) listed else null, seq)) return
            done = true
        } finally {
            if (!done) server.token = "" // somebody may write other ones instead: log in and compare again
        }
        notice("The server went back to an older list of your devices, as it does when a backup is restored. This device put the newer one back")
    }

    /** Do the others see what this device sees? */
    private fun compare(got: Answer, whole: Boolean) {
        var wrong = ""
        val check = items.number("check_list") != 0L
        if (check && items.number("listed_page") == 0L) {
            wrong = "The server left out the list of what should be there"
        } else if (check) {
            val missing = items.missing()
            if (missing > 0) wrong = "The server left out $missing thing${if (missing == 1L) "" else "s"} that should be there" else items.together { items.set("check_list", 0) }
        }
        val mine by lazy { hash(items.inventory()) }
        for (wire in got.receipts) {
            val r = Receipt.read(wire, now.account)
            if (r.device !in page.devices || r.device == id || r.page == 0L) continue // what this device saw before doesn't matter
            seen[r.device] = maxOf(r.at, seen[r.device] ?: 0)
            if (r.page <= page.n && !now.pages[r.page.toInt() - 1].hash.contentEquals(r.pageHash)) {
                throw Trouble("The server is showing your devices different lists of devices. Sync has stopped. Don't trust this server until you know why", "forged")
            }
            if (r.page > maxOf(got.page, page.n) || r.seq > got.seq) wrong = "The server is holding something back that another of your devices has seen"
            else if (r.seq == got.seq && r.page == page.n && over.isEmpty() && !r.inventory.contentEquals(mine)) wrong = "The server is showing your devices different things"
        }
        if (wrong.isEmpty()) return
        if (!whole && seconds() - items.number("again_at") > pace.again) {
            items.together { items.set("again_at", seconds()) }
            return pull(everything = true)
        }
        notice(wrong)
    }

    private class Sealed(val out: Out, val envelope: ByteArray) {
        val mark = hex(hash(envelope))
    }

    private fun push() {
        for (n in 0 until 8) {
            var behind = false
            for (batch in items.outgoing(over)) {
                val epoch = page.epoch
                val sealed = ArrayList<Sealed>()
                for (o in batch) {
                    val envelope = seal(now.keys.getValue(epoch), now.account, unhex(o.id), o.version, epoch, o.item)
                    if (envelope != null) {
                        sealed += Sealed(o, envelope)
                    } else {
                        notice("Something is too long to sync. The limit is ${BIGGEST / 1_000_000} MB of text")
                        items.together { items.leaving(o.id, null, o.item) }
                    }
                }
                items.together { for (s in sealed) items.leaving(s.out.id, s.mark, s.out.item) }
                val done: Set<String>
                val late: Map<String, Long>
                val seq: Long
                try {
                    val got = asMember(withKeys = true) {
                        server.call("POST", "/v1/items", mapOf("items" to sealed.map { mapOf("id" to b64(unhex(it.out.id)), "version" to it.out.version, "over" to it.out.over, "epoch" to epoch, "envelope" to b64(it.envelope)) }))
                    }
                    done = got.list("done").map { hex(unb64(asObject(it)["id"], 16)) }.toSet()
                    late = got.list("behind").map(::asObject).associate { hex(unb64(it["id"], 16)) to number(it["version"]) }
                    seq = number(got["seq"])
                } catch (e: Exception) {
                    val why = (e as? Trouble)?.why ?: "offline"
                    items.together { items.returned(sealed.map { it.out.id }, surely = why != "offline") }
                    if (why != "page") throw e
                    turnPages() // someone changed the devices just now
                    behind = true
                    break
                }
                items.together {
                    for (s in sealed) if (s.out.id in done) {
                        items.arrived(s.out.id, s.out.version, s.mark)
                        over -= s.out.id
                    }
                    items.returned(sealed.map { it.out.id }.filter { it !in done })
                    for ((id, there) in late) {
                        val known = items.known(id)
                        if (known != null && there < known.version) sendAgain(id, there) else over -= id
                    }
                    if (seq == items.number("cursor") + done.size) items.set("cursor", seq) // nobody else wrote meanwhile, so there's nothing to fetch
                }
                behind = behind || late.isNotEmpty() || done.size < sealed.size
            }
            if (!behind) return over.clear()
            pull(everything = n > 0) // what is in the way may have been there for long, and couldn't be read
        }
        throw Trouble("The server keeps refusing what this device sends", "offline")
    }

    private fun short(pageHash: ByteArray, seq: Long, inventory: ByteArray) = b64(hash(pageHash + u64(seq) + inventory))

    /** Doesn't the server have the receipt any more that this device left there last? */
    private fun forgotten(got: Map<String, Any?>): Boolean {
        val last = items.get("receipt").orEmpty()
        val mine = (got["receipts"] as? List<*>).orEmpty().map { Receipt.read(it, now.account) }.firstOrNull { it.device == id }
        return last.isNotEmpty() && mine?.let { short(it.pageHash, it.seq, it.inventory) } != last
    }

    private fun signReceipt() {
        val raw = items.inventory()
        val seq = items.number("cursor")
        val short = short(page.hash, seq, hash(raw))
        if (items.get("receipt") != short || seconds() - items.number("receipt_at") > RECEIPT_S) {
            asMember(withKeys = true) { server.call("POST", "/v1/receipt", Receipt.write(now.me, page, seq, raw, seconds())) }
            items.together {
                items.set("receipt", short)
                items.set("receipt_at", seconds())
            }
        }
        seen[id] = seconds()
    }

    companion object {
        /** When the keys can't be read any more: as [forget], without knowing them. */
        fun abandon(db: Db, vault: Vault) = try {
            Items(db).stop(clear = true)
        } finally {
            vault.delete()
        }

        /** Say "still here" this often, for "last synced" on the other devices. */
        private const val RECEIPT_S = 3600

        private fun <T> runCatchingBroken(job: () -> T): T? = try {
            job()
        } catch (e: Broken) {
            null
        }

        /** What the server says is checked everywhere. If it fails a check, that's trouble with the server. */
        internal fun <T> sensible(job: () -> T): T = try {
            job()
        } catch (e: Broken) {
            throw Trouble("The server's answers don't make sense (${e.message})", "offline")
        }

        internal fun check(page: Page, before: Page) = try {
            page.follows(before)
        } catch (e: Broken) {
            throw Trouble("The server showed a list of devices that isn't yours (${e.message}). Sync has stopped, and nothing was sent", "forged")
        }

        internal fun allPages(server: Server): List<Page> {
            val pages = ArrayList<Page>()
            while (true) {
                val got = server.call("GET", "/v1/pages", null, "after" to pages.size)["pages"] as? List<*>
                if (got.isNullOrEmpty()) break
                pages += got.map(Page::read)
                if (pages.size > 10_000 || pages.withIndex().any { (i, p) -> p.n != i + 1L }) throw Broken("pages out of order")
            }
            if (pages.isEmpty()) throw Broken("no pages")
            return pages
        }

        /** What was on the server when this page was written. Null if the server shows something else instead. */
        private fun getList(server: Server, page: Page): Map<String, Mark>? {
            val got = server.call("GET", "/v1/inventory")
            val raw = unb64(got["list"])
            if (hash(raw).contentEquals(page.inventory)) return readInventory(raw)
            if ((got["page"] as? Long ?: 0) > page.n) throw busy() // somebody wrote another page just now
            return null
        }
    }
}
