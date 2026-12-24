package sotto.core.sync

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** The formats of sync against the examples in docs/sync-vectors.json, and what must never be accepted. After tests/test_sealed.py. */
class VectorsTest {
    private val v = asObject(Json.read(VectorsTest::class.java.getResourceAsStream("/sotto/sync-vectors.json")!!.bufferedReader().readText()))
    private val account = unb64(v["account"])
    private val keys = v.obj("content_keys").entries.associate { (e, k) -> e.toLong() to unb64(k) }
    private val who = (v.obj("devices").values + v.list("phrase")).map(::asObject).associate { it.text("sign") to Keys(unb64(it["sign_seed"]), unb64(it["box_secret"])) }
    private fun rows(key: String, of: Map<String, Any?> = v) = of.list(key).map(::asObject)
    private fun refused(why: String, job: () -> Unit) {
        assertThrows(why, Broken::class.java) { job() }
    }

    @Test fun hashesAndKeys() {
        for (h in rows("hash")) assertEquals(h["out"], b64(hash(unb64(h["in"]), unb64(h["key"] ?: ""))))
        for (k in rows("kdf")) assertEquals(k["out"], b64(derive(unb64(k["key"]), k.whole("n"), k.text("label"))))
        for (d in v.obj("devices").values.map(::asObject)) assertEquals(d["sign"] to d["box"], who.getValue(d.text("sign")).let { it.id to b64(it.box) })
    }

    /** The phone has no use for the phrase, but its keys are on the pages. */
    @Test fun theKeysOfAPhrase() {
        for (p in rows("phrase")) {
            val master = hash("sotto recovery 1\u0000".toByteArray() + unb64(p["entropy"]))
            assertEquals(p["sign_seed"], b64(derive(master, 1, "sottorec")))
            assertEquals(p["sign"] to p["box"], who.getValue(p.text("sign")).let { it.id to b64(it.box) })
        }
    }

    @Test fun envelopes() {
        for (p in v.list("padding")) (p as List<*>).let { (n, size) -> assertEquals((size as Long).toInt(), paddedSize((n as Long).toInt())) }
        for (e in rows("envelopes")) {
            val key = keys.getValue(e.whole("epoch"))
            assertEquals(e["item"], unseal(key, account, unb64(e["id"]), e.whole("version"), e.whole("epoch"), unb64(e["envelope"])))
            assertEquals(e["envelope"], b64(seal(key, account, unb64(e["id"]), e.whole("version"), e.whole("epoch"), e.obj("item"), unb64(e["nonce"]))!!))
            assertEquals(e["mark"], b64(hash(unb64(e["envelope"]))))
        }
        for (e in rows("envelopes_refused")) refused(e.text("why")) { unseal(keys.getValue(e.whole("epoch")), account, unb64(e["id"]), e.whole("version"), e.whole("epoch"), unb64(e["envelope"])) }
        val first = rows("envelopes")[0]
        refused("another account") { unseal(keys.getValue(1), ByteArray(16), unb64(first["id"]), 3, 1, unb64(first["envelope"])) }
        val made = listOf("I", "I", "Kubernetes").map { seal(keys.getValue(1), account, ByteArray(16), 1, 1, mapOf("kind" to "word", "data" to mapOf("word" to it)))!! }
        assertEquals("short things all have the same size", 1, made.map { it.size }.toSet().size)
        assertEquals("and never the same bytes", 3, made.map(::b64).toSet().size)
        assertEquals("too long", null, seal(keys.getValue(1), account, ByteArray(16), 1, 1, mapOf("text" to "x".repeat(BIGGEST))))
    }

    @Test fun whoseChangesAreInIt() {
        for (s in rows("seen")) {
            fun counts(o: Map<String, Any?>) = o.mapValues { it.value as Long }
            val here = counts(s.obj("here"))
            val there = counts(s.obj("there"))
            assertEquals(s["is"], when (lacks(here, there) to lacks(there, here)) {
                false to false -> "the same"
                true to false -> "newer"
                false to true -> "older"
                else -> "both"
            })
        }
    }

    @Test fun theInventory() {
        val i = v.obj("inventory")
        val items = rows("items", i).associate { hex(unb64(it["id"])) to Mark(it.whole("version"), hex(unb64(it["mark"]))) }
        val raw = inventory(items)
        assertEquals(i["list"], b64(raw))
        assertEquals(i["hash"], b64(hash(raw)))
        assertEquals(items, readInventory(raw))
        for (wrong in listOf(raw.copyOf(raw.size - 1), raw.copyOfRange(56, raw.size) + raw.copyOf(56), raw.copyOf(56) + raw.copyOf(56))) refused("a wrong list") { readInventory(wrong) }
    }

    @Test fun theRegister() {
        val r = v.obj("register")
        val pages = r.list("pages").map(Page::read)
        assertEquals(r["hashes"], pages.map { b64(it.hash) })
        assertEquals(r["pages"], pages.map(Page::wire))
        for ((before, page) in pages.zipWithNext()) page.follows(before)
        for (o in rows("opens", r)) {
            val got = pages[o.whole("page").toInt() - 1].contentKeys(who.getValue(o.text("who")))
            assertEquals((1..o.whole("epochs")).associateWith { b64(keys.getValue(it)) }, got.mapValues { b64(it.value) })
        }
        for (o in rows("stays_closed", r)) refused("page ${o["page"]}") { pages[o.whole("page").toInt() - 1].contentKeys(who.getValue(o.text("who"))) }
        for (x in rows("refused", r)) refused(x.text("why")) { Page.read(x["page"]).follows(pages[x.whole("after").toInt() - 1]) }
        val (phrase, second) = rows("phrase").map { it.text("sign") }
        assertEquals(listOf(true, false, false, false), pages.map { it.proven(phrase) })
        assertTrue(pages[3].proven(second))
    }

    @Test fun aPageOfOurOwn() {
        val before = Page.read(v.obj("register").list("pages")[1])
        val phone = who.getValue(v.obj("devices").obj("phone").text("sign"))
        val laptop = who.getValue(v.obj("devices").obj("laptop").text("sign"))
        val later = Keys.new()
        val ways = before.ways.mapValues { it.value.kind to it.value.box }
        val contents = mapOf(1L to keys.getValue(1), 2L to keys.getValue(2))
        val page = Page.write(phone, before, contents, mapOf(phone.id to phone.box), ways, 7, ByteArray(0))
        page.follows(before)
        assertEquals(contents.mapValues { b64(it.value) }, page.contentKeys(phone).mapValues { b64(it.value) })
        assertArrayEquals(ways.keys.toTypedArray(), page.ways.keys.toTypedArray())
        refused("the laptop is out") { page.contentKeys(laptop) }
        refused("and can't come back by itself") { Page.write(laptop, page, contents, mapOf(laptop.id to laptop.box), ways, 7, ByteArray(0)).follows(page) }
        refused("somebody who was never there") { Page.write(later, before, contents, mapOf(later.id to later.box), ways, 7, ByteArray(0)).follows(before) }
        refused("without a new key") { Page.write(phone, before, mapOf(1L to keys.getValue(1)), mapOf(phone.id to phone.box), ways, 7, ByteArray(0)).follows(before) }
        // A way in that this version doesn't know is kept, and gets the new key.
        val more = Page.write(phone, page, contents, mapOf(phone.id to phone.box), ways.mapValues { "password" to it.value.second }, 7, ByteArray(0))
        assertEquals(setOf("password"), more.ways.values.map { it.kind }.toSet())
    }

    @Test fun receiptsAndLoggingIn() {
        val r = Receipt.read(v["receipt"], account)
        assertEquals(v.obj("receipt")["device"], r.device)
        assertEquals(3L, r.page)
        assertEquals(v.obj("inventory")["hash"], b64(r.inventory))
        for (wrong in rows("refused", v.obj("receipt"))) refused("a changed signature") { Receipt.read(wrong, account) }
        refused("another account") { Receipt.read(v["receipt"], ByteArray(16)) }
        val page = Page.read(v.obj("register").list("pages")[1])
        val mine = who.values.first()
        assertEquals(12L, Receipt.read(Receipt.write(mine, page, 12, ByteArray(0), 1_700_000_000), account).seq)
        val got = v.obj("login")
        assertEquals(got["sig"], b64(loginProof(who.getValue(got.text("device")), unb64(got["challenge"]), got.text("host"))))
    }

    @Test fun joining() {
        val j = v.obj("joining")
        val there = unb64(j["there"])
        val new = unb64(j["new"])
        assertEquals(j["commit"], b64(commitment(new)))
        for (way in listOf("link", "typed")) {
            val w = j.obj(way)
            for (mine in listOf("there_secret", "new_secret")) {
                val got = Joining.of(unb64(j[mine]), j.text("room"), there, new, unb64(w["link_key"]))
                assertEquals(w["number"], got.number)
                assertEquals(j["hello"], got.unlock(true, unb64(w["from_new"])))
                assertEquals(j["welcome"], got.unlock(false, unb64(w["from_there"])))
                assertEquals(j["hello"], got.unlock(true, got.lock(true, j.obj("hello"))))
                refused("a message sent back to where it came from") { got.unlock(false, unb64(w["from_new"])) }
            }
        }
        refused("a public key that would make the secret zero") { Joining.of(unb64(j["there_secret"]), j.text("room"), there, ByteArray(32), ByteArray(0)) }
    }

    /** Examples for what the document left open. The merges among them are in MergeTest. */
    @Test fun moreExamples() {
        val more = asObject(Json.read(VectorsTest::class.java.getResourceAsStream("/sotto/sync-more-vectors.json")!!.bufferedReader().readText()))
        for (e in rows("envelopes", more)) {
            val key = keys.getValue(e.whole("epoch"))
            assertEquals(e.whole("json").toInt(), Json.bytes(e["item"]).size)
            assertEquals(e.whole("padded").toInt(), paddedSize(e.whole("json").toInt() + 1))
            assertEquals(e["envelope"], b64(seal(key, account, unb64(e["id"]), e.whole("version"), e.whole("epoch"), e.obj("item"), unb64(e["nonce"]))!!))
            assertEquals(e["item"], unseal(key, account, unb64(e["id"]), e.whole("version"), e.whole("epoch"), unb64(e["envelope"])))
        }
        for (n in rows("numbers", more)) assertEquals(n["number"], Joining(unb64(n["secret"])).number)
        for ((typed, address) in more.obj("addresses").obj("good")) assertEquals(address, checkAddress(typed))
        for (wrong in more.obj("addresses").list("wrong")) assertThrows("$wrong", Trouble::class.java) { checkAddress(wrong as String) }
        for (h in rows("login_hosts", more)) assertEquals(h["host"], hostOf(checkAddress(h.text("address"))))
        for (r in rows("rooms", more)) assertEquals(r["room"], roomOf(r.text("typed")))
    }

    @Test fun onlyOneWayToWriteBytes() {
        assertArrayEquals(byteArrayOf(0, 1), unb64("AAE"))
        for (wrong in listOf("AAE=", "AAF", "AA E", "A", "AA+/", null, 5L, "\u00e9")) refused("$wrong") { unb64(wrong) }
        assertNotEquals(b64(Sodium.random(32)), b64(Sodium.random(32)))
    }

    @Test fun json() {
        for (same in listOf("{}", "[]", "[1,-2,1.5,true,false,null,\"\"]", "{\"a\":{\"b\":[{\"c\":\"d\"}]}}", "\"\\n\\t\\\"\\\\\u00e9\u2615\\u0001\"", "4503599627370495")) assertEquals(same, Json.write(Json.read(same)))
        assertEquals("\u00e9/\ud83d\ude00", Json.read(" \"\\u00e9\\/\\ud83d\\ude00\" "))
        assertEquals(1.0, Json.read("1.0"))
        assertEquals(1766570000.123, Json.read(Json.write(1766570000.123)))
        for (wrong in listOf("", "{", "[1,]", "{\"a\"}", "{a:1}", "01", "1.", ".5", "+1", "NaN", "Infinity", "1e999", "'a'", "\"a", "\"\\x\"", "\"\\u12g4\"", "tru", "[1] 2", "\"\n\"", "[".repeat(100_000))) refused(wrong.take(20)) { Json.read(wrong) }
        refused("not an object") { Json.readObject("[]".toByteArray()) }
        refused("not UTF-8") { Json.readObject(byteArrayOf('{'.code.toByte(), 0xff.toByte(), '}'.code.toByte())) }
        assertFalse("keys don't show up in messages", b64(keys.getValue(1)) in who.values.joinToString { "$it" })
    }
}
