package sotto.core.sync

import java.util.Base64

// All of the cryptography behind sync, in one place, after sotto/sealed.py: keys, envelopes, the register of devices, receipts, and letting
// a device in. It only puts together what libsodium offers. The formats, and what they do and don't protect, are in docs/sync-protocol.md.
// Nothing here talks to the network or the database, and nothing should be changed without changing that document and both apps.

const val SMALLEST = 256 // envelopes hold at least this much, so that short things all look the same
const val BIGGEST = 2_000_000 // and at most this
const val TOP = 1L shl 52 // versions and numbers beyond this are nonsense

// --- small tools ---------------------------------------------------------------------------------------------

fun b64(raw: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(raw)

/** Accepts only what [b64] would have written, so that there's one way to write everything. */
fun unb64(s: Any?, size: Int? = null): ByteArray {
    val raw = try {
        Base64.getUrlDecoder().decode(s as? String ?: throw Broken("not base64url"))
    } catch (e: IllegalArgumentException) {
        throw Broken("not base64url")
    }
    if (b64(raw) != s || size != null && raw.size != size) throw Broken("not the right size")
    return raw
}

/** Ids are kept like this, because it sorts the way the bytes do. */
fun hex(raw: ByteArray): String = buildString(raw.size * 2) {
    for (b in raw) append("0123456789abcdef"[b.toInt() shr 4 and 15]).append("0123456789abcdef"[b.toInt() and 15])
}
fun unhex(s: String): ByteArray = ByteArray(s.length / 2) { (Character.digit(s[2 * it], 16) shl 4 or Character.digit(s[2 * it + 1], 16)).toByte() }

fun hash(raw: ByteArray, key: ByteArray = ByteArray(0)): ByteArray = Sodium.hash(raw, key) ?: throw Broken("not a key")
fun derive(key: ByteArray, n: Long, label: String): ByteArray = Sodium.derive(key, n, label.toByteArray()) ?: throw Broken("not a key")

internal fun u64(n: Long): ByteArray {
    number(n)
    return ByteArray(8) { (n ushr 8 * (7 - it)).toByte() }
}
/** A version, an epoch or a count, as it came from outside. */
internal fun number(n: Any?): Long = (n as? Long)?.takeIf { it in 0 until TOP } ?: throw Broken("not a number that makes sense")

/** Labels end with a zero byte. */
private fun label(s: String) = "$s\u0000".toByteArray()

internal fun lock(key: ByteArray, plain: ByteArray, bound: ByteArray, nonce: ByteArray? = null): ByteArray {
    val n = nonce ?: Sodium.random(24)
    return n + (Sodium.lock(key, n, plain, bound) ?: throw Broken("not a key"))
}

internal fun unlock(key: ByteArray, locked: ByteArray, bound: ByteArray): ByteArray {
    if (locked.size < 24 + 16) throw Broken("too short")
    return Sodium.unlock(key, locked.copyOf(24), locked.copyOfRange(24, locked.size), bound) ?: throw Broken("doesn't open")
}

private fun signedBy(public: ByteArray, label: String, body: ByteArray, sig: ByteArray) = Sodium.verify(public, label(label) + body, sig)

// --- keys -----------------------------------------------------------------------------------------------------

/** A device, or the recovery phrase: one pair of keys for signing, one for receiving. Known to others by [id]. */
class Keys(private val signSeed: ByteArray, private val boxSecret: ByteArray) {
    /** The public halves. */
    val sign: ByteArray = Sodium.signPublic(signSeed) ?: throw Broken("not a key")
    val box: ByteArray = Sodium.boxPublic(boxSecret) ?: throw Broken("not a key")
    val id = b64(sign)

    fun signature(label: String, body: ByteArray): ByteArray = Sodium.sign(signSeed, label(label) + body) ?: throw Broken("not a key")
    fun receive(sealed: ByteArray): ByteArray = Sodium.openSealed(box, boxSecret, sealed)?.takeIf { it.size == 32 } ?: throw Broken("the key isn't for this device")
    /** For whoever keeps them, and nobody else. */
    internal fun secrets() = mapOf("sign" to b64(signSeed), "box" to b64(boxSecret))
    override fun toString() = "Keys" // never what they are

    companion object {
        fun new() = Keys(Sodium.random(32), Sodium.random(32))
    }
}

// --- items ----------------------------------------------------------------------------------------------------

/** How long something of [n] bytes is made. Above the smallest size this is Padmé: at most 12% more. */
fun paddedSize(n: Int): Int {
    if (n <= SMALLEST) return SMALLEST
    val e = 31 - Integer.numberOfLeadingZeros(n)
    val low = (1 shl e - (32 - Integer.numberOfLeadingZeros(e))) - 1
    return n + low and low.inv()
}

private fun bound(account: ByteArray, id: ByteArray, version: Long, epoch: Long): ByteArray {
    if (account.size != 16 || id.size != 16) throw Broken("not an id")
    return label("sotto item 1") + account + id + u64(version) + u64(epoch)
}

/** Null: too long to sync. */
fun seal(contentKey: ByteArray, account: ByteArray, id: ByteArray, version: Long, epoch: Long, item: Map<String, Any?>, nonce: ByteArray? = null): ByteArray? {
    val plain = Json.bytes(item)
    if (plain.size + 1 > BIGGEST) return null
    val padded = plain.copyOf(paddedSize(plain.size + 1))
    padded[plain.size] = 0x80.toByte()
    return byteArrayOf(1) + lock(derive(contentKey, 1, "sottosyn"), padded, bound(account, id, version, epoch), nonce)
}

fun unseal(contentKey: ByteArray, account: ByteArray, id: ByteArray, version: Long, epoch: Long, envelope: ByteArray): Map<String, Any?> {
    if (envelope.isEmpty() || envelope[0] != 1.toByte()) throw Broken("an envelope of a kind that this version doesn't know")
    val plain = unlock(derive(contentKey, 1, "sottosyn"), envelope.copyOfRange(1, envelope.size), bound(account, id, version, epoch))
    val end = plain.indexOfLast { it != 0.toByte() }
    if (end < 0 || plain[end] != 0x80.toByte()) throw Broken("badly padded")
    return Json.readObject(plain.copyOf(end))
}

/** What is known of an envelope on the server. [mark]: the hash of it, in hex. */
data class Mark(val version: Long, val mark: String)

/** {id in hex: mark} as the list that pages and receipts are about. */
fun inventory(marks: Map<String, Mark>): ByteArray {
    val out = java.io.ByteArrayOutputStream(marks.size * 56)
    for ((id, m) in marks.toSortedMap()) {
        out.write(unhex(id))
        out.write(u64(m.version))
        out.write(unhex(m.mark))
    }
    return out.toByteArray()
}

fun readInventory(raw: ByteArray): Map<String, Mark> {
    if (raw.size % 56 != 0) throw Broken("not an inventory")
    val out = LinkedHashMap<String, Mark>(raw.size / 40)
    var last = ""
    for (at in raw.indices step 56) {
        val id = hex(raw.copyOfRange(at, at + 16))
        if (id <= last) throw Broken("not in order")
        last = id
        var version = 0L
        for (i in at + 16 until at + 24) version = version shl 8 or (raw[i].toLong() and 255)
        out[id] = Mark(version, hex(raw.copyOfRange(at + 24, at + 56)))
    }
    return out
}

// --- the register ---------------------------------------------------------------------------------------------

/** One device or way in on a page. [box]: its public key for receiving. [key]: the content key, locked for it. [kind]: of a way in. */
class Member(val box: ByteArray, val key: ByteArray, val kind: String = "")

/**
 * One page of the register, already checked for form. [follows] checks whether it may come after another.
 * @property devices public signing key -> who that is
 * @property ways the same, for other ways in: today that's the recovery phrase
 */
class Page(
    val body: ByteArray, val by: String, private val sig: ByteArray, private val proofs: Map<String, ByteArray>, val account: ByteArray, val n: Long, val before: ByteArray, val epoch: Long,
    val devices: Map<String, Member>, val ways: Map<String, Member>, val past: ByteArray, val seq: Long, val inventory: ByteArray,
) {
    val hash = hash(body)
    val everyone get() = devices.keys + ways.keys

    fun wire() = mapOf("body" to b64(body), "by" to by, "sig" to b64(sig), "proofs" to proofs.mapValues { b64(it.value) })

    private fun signedBySomeoneOn(page: Page) = by in page.everyone && signedBy(unb64(by), "sotto page 1", body, sig)

    /** Did the holder of this phrase take part in making this page? */
    fun proven(way: String) = way in ways && signedBy(unb64(way), "sotto way 1", body, proofs[way] ?: ByteArray(0))

    /** Broken unless this may come right after [page]. */
    fun follows(page: Page) {
        if (!account.contentEquals(page.account) || n != page.n + 1 || !before.contentEquals(page.hash)) throw Broken("doesn't belong after the page before it")
        if (!signedBySomeoneOn(page)) throw Broken("not signed by one of your devices")
        val gone = (page.devices.keys - devices.keys).isNotEmpty() || (page.ways.keys - ways.keys).isNotEmpty()
        if (epoch != page.epoch + 1 && (gone || epoch != page.epoch)) throw Broken("a device was removed without a new key")
        if (devices.any { (d, m) -> page.devices[d]?.box?.contentEquals(m.box) == false }) throw Broken("a device's key was swapped")
        if (!(ways.keys - page.ways.keys).all(::proven)) throw Broken("a way in was added without its proof")
    }

    /** All content keys by epoch, for a device or a phrase that is on this page. */
    fun contentKeys(me: Keys): Map<Long, ByteArray> {
        val key = me.receive((devices[me.id] ?: ways[me.id] ?: throw Broken("this device isn't on the page")).key)
        if (epoch == 1L) return mapOf(1L to key)
        val text = unlock(derive(key, 2, "sottosyn"), past, label("sotto past 1") + account + u64(epoch))
        val old = Json.read(String(text)) as? List<*> ?: throw Broken("the earlier keys can't be read")
        if (old.size.toLong() != epoch - 1) throw Broken("earlier keys are missing")
        return old.withIndex().associate { (i, k) -> i + 1L to unb64(k, 32) } + (epoch to key)
    }

    companion object {
        /** Only the form. Whether to trust it is up to [follows]. */
        fun read(wire: Any?): Page {
            val w = asObject(wire)
            val body = unb64(w["body"])
            val b = Json.readObject(body)
            if (b["v"] != 1L) throw Broken("This account was changed by a newer Sotto. Update this one")
            fun members(key: String, kinds: Boolean): Map<String, Member> {
                val rows = b.list(key).map(::asObject)
                val got = rows.associate { r -> r.text("sign").also { unb64(it, 32) } to Member(unb64(r["box"], 32), unb64(r["key"], 80), if (kinds) r.text("kind") else "") }
                if (got.size != rows.size || rows.size > 100) throw Broken("the same device twice")
                return got
            }
            return Page(
                body, w.text("by").also { unb64(it, 32) }, unb64(w["sig"], 64), w.obj("proofs").entries.associate { (k, v) -> unb64(k, 32); k to unb64(v, 64) }, unb64(b["account"], 16),
                number(b["n"]), unb64(b["before"]), number(b["epoch"]), members("devices", false), members("ways", true), unb64(b["past"]), number(b["seq"]), unb64(b["inventory"], 32),
            )
        }

        /** The page after [before]. [contents]: every content key so far, by epoch; the newest is handed to all [devices] and [ways]. */
        fun write(by: Keys, before: Page, contents: Map<Long, ByteArray>, devices: Map<String, ByteArray>, ways: Map<String, Pair<String, ByteArray>>, seq: Long, inventory: ByteArray): Page {
            val epoch = contents.keys.max()
            val newest = contents.getValue(epoch)
            val old = (1 until epoch).map { b64(contents.getValue(it)) }
            val past = if (old.isEmpty()) ByteArray(0) else lock(derive(newest, 2, "sottosyn"), Json.bytes(old), label("sotto past 1") + before.account + u64(epoch))
            fun entry(sign: String, box: ByteArray) = mapOf("sign" to sign, "box" to b64(box), "key" to b64(Sodium.sealTo(box, newest) ?: throw Broken("not a key")))
            val body = Json.bytes(
                mapOf(
                    "v" to 1, "account" to b64(before.account), "n" to before.n + 1, "before" to b64(before.hash), "epoch" to epoch, "devices" to devices.map { (s, box) -> entry(s, box) },
                    "ways" to ways.map { (s, w) -> mapOf("kind" to w.first) + entry(s, w.second) }, "past" to b64(past), "seq" to seq, "inventory" to b64(hash(inventory)),
                ),
            )
            return read(mapOf("body" to b64(body), "by" to by.id, "sig" to b64(by.signature("sotto page 1", body)), "proofs" to emptyMap<String, String>()))
        }
    }
}

// --- receipts and logging in ------------------------------------------------------------------------------------

/** What a device has signed for. Whether it still belongs is for the caller to check. */
class Receipt(val device: String, val page: Long, val pageHash: ByteArray, val seq: Long, val inventory: ByteArray, val at: Long) {
    companion object {
        fun write(me: Keys, page: Page, seq: Long, inventory: ByteArray, at: Long): Map<String, Any?> {
            val body = Json.bytes(
                mapOf("v" to 1, "account" to b64(page.account), "device" to me.id, "page" to page.n, "page_hash" to b64(page.hash), "seq" to seq, "inventory" to b64(hash(inventory)), "at" to at),
            )
            return mapOf("body" to b64(body), "sig" to b64(me.signature("sotto receipt 1", body)))
        }

        fun read(wire: Any?, account: ByteArray): Receipt {
            val w = asObject(wire)
            val body = unb64(w["body"])
            val r = Json.readObject(body)
            val device = unb64(r["device"], 32)
            if (r["v"] != 1L || !unb64(r["account"]).contentEquals(account) || !signedBy(device, "sotto receipt 1", body, unb64(w["sig"], 64))) throw Broken("a receipt that nobody signed")
            return Receipt(b64(device), number(r["page"]), unb64(r["page_hash"], 32), number(r["seq"]), unb64(r["inventory"], 32), number(r["at"]))
        }
    }
}

fun loginProof(me: Keys, challenge: ByteArray, host: String): ByteArray {
    if (challenge.size != 32) throw Broken("not a challenge")
    return me.signature("sotto login 1", challenge + host.lowercase().toByteArray())
}

// --- letting a device in ----------------------------------------------------------------------------------------

fun commitment(public: ByteArray): ByteArray = hash(label("sotto join commit 1") + public)

/** What two devices share once they have swapped keys. If someone sits in between, their numbers differ. */
class Joining(private val secret: ByteArray) {
    /** Six digits. */
    val number: String = derive(secret, 1, "sottojoi").take(8).fold(0L) { rest, b -> (rest * 256 + (b.toInt() and 255)) % 1_000_000 }.toString().padStart(6, '0')

    private fun key(fromNew: Boolean) = derive(secret, if (fromNew) 2 else 3, "sottojoi")
    fun lock(fromNew: Boolean, message: Map<String, Any?>, nonce: ByteArray? = null) = lock(key(fromNew), Json.bytes(message), label("sotto join message 1"), nonce)
    fun unlock(fromNew: Boolean, locked: ByteArray): Map<String, Any?> = Json.readObject(unlock(key(fromNew), locked, label("sotto join message 1")))

    companion object {
        /** [mine]: this side's secret. [there], [new]: the public keys of the device that is already in, and of the new one. */
        fun of(mine: ByteArray, room: String, there: ByteArray, new: ByteArray, linkKey: ByteArray): Joining {
            val other = if (Sodium.boxPublic(mine)?.contentEquals(there) == true) new else there
            val shared = Sodium.agree(mine, other) ?: throw Broken("not a key")
            return Joining(hash(label("sotto join 1") + room.toByteArray() + there + new + shared, linkKey))
        }
    }
}
