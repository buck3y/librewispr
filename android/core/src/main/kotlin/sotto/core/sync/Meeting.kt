package sotto.core.sync

/** A code as somebody typed it, who may have read O for 0. */
fun roomOf(typed: String) = typed.uppercase().replace(Regex("[\\s-]"), "").replace('O', '0').replace('I', '1').replace('L', '1')

/**
 * Joining an account, from the side of the new device, after ComeIn in sotto/sync.py. Call [look] every second or so until [stage] is CHECK, have the user compare
 * [number] with the other screen, call [yes], and go on looking until it's DONE.
 * @param room 8 letters and digits, as typed
 * @param key from the link or the QR code. Empty if the code was typed
 */
class ComeIn(private val sync: Sync, address: String, room: String, private val name: String, key: String = "", slowMs: Long = 60_000) {
    enum class Stage { WAITING, CHECK, FINISHING, DONE }

    private val server = Server(checkAddress(address), slowMs)
    private val room = roomOf(room)
    private val linkKey = try {
        if (key.isEmpty()) ByteArray(0) else unb64(key, 32)
    } catch (e: Broken) {
        throw Trouble("Part of the link is missing. Copy all of it")
    }
    private val me = Keys.new()
    private val secret = Sodium.random(32)
    private val public = Sodium.boxPublic(secret) ?: error("no key")
    private var between: Joining? = null

    var stage = Stage.WAITING
        private set
    var agreed = false
        private set
    /** Six digits, once both have swapped keys. */
    val number get() = between?.number.orEmpty()

    init {
        say("commit", commitment(public))
    }

    private fun say(name: String, note: ByteArray) = server.call("POST", "/v1/room", mapOf("room" to room, "name" to name, "note" to b64(note)))

    /** Both screens show the same number. */
    fun yes() {
        agreed = true
    }

    /** Stop. The other device hears of it. */
    fun no() {
        try {
            say("no", ByteArray(0))
        } catch (e: Trouble) { // then it finds out by itself
        }
    }

    fun look() {
        try {
            val notes = Sync.sensible { server.call("GET", "/v1/room", null, "room" to room).obj("notes") }
            if ("no" in notes) throw Trouble("Stopped on the other device", "stopped")
            look(notes)
        } catch (e: Broken) {
            no()
            throw Trouble("The two devices didn't get the same message. Someone may be in between, or the link was for another device. Start again")
        }
    }

    private fun look(notes: Map<String, Any?>) {
        if (stage == Stage.WAITING && "there" in notes) {
            between = Joining.of(secret, room, unb64(notes["there"], 32), public, linkKey)
            say("new", public)
            stage = Stage.CHECK
        } else if (stage == Stage.CHECK && agreed) {
            say("hello", between!!.lock(true, mapOf("name" to name, "system" to "android", "sign" to me.id, "box" to b64(me.box))))
            stage = Stage.FINISHING
        } else if (stage == Stage.FINISHING && "welcome" in notes) {
            val told = between!!.unlock(false, unb64(notes["welcome"]))
            val account = unb64(told["account"], 16)
            val n = number(told["page"])
            if (!server.logIn(me).contentEquals(account)) throw Broken("another account")
            val pages = Sync.allPages(server)
            // The device that let us in vouches for one page. The ones before it follow from that, and the ones after it have to follow by themselves.
            if (n < 1 || n > pages.size || !pages[n.toInt() - 1].hash.contentEquals(unb64(told["page_hash"], 32))) throw Broken("another list of devices")
            for (i in 1 until pages.size) if (i < n) { if (!pages[i].before.contentEquals(pages[i - 1].hash)) throw Broken("another list of devices") } else Sync.check(pages[i], pages[i - 1])
            sync.begin(server.address, name, me, account, pages, pages.last().contentKeys(me))
            stage = Stage.DONE
        }
    }
}
