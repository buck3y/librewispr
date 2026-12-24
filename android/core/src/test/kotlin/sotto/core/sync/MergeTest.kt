package sotto.core.sync

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

/** What happens to two changes of the same thing, and to items that make no sense: core/src/sharedTest/resources/sotto/sync-more-vectors.json. */
class MergeTest {
    private val v = asObject(Json.read(MergeTest::class.java.getResource("/sotto/sync-more-vectors.json")!!.readText()))
    private fun rows(key: String) = v.list(key).map(::asObject)

    @Test fun twoChanges() {
        for (m in rows("merges")) {
            val base = if (m["base"] == null) emptyMap() else agreed(m.obj("base"))
            assertEquals(m.text("what"), m["becomes"] to m["beside"], merge(m.text("kind"), base, m.obj("here"), m.obj("there")))
        }
    }

    @Test fun itemsThatMakeNoSense() {
        JdbcDb(null).use { db ->
            val items = Items(db)
            items.start("cC1Z2SgNaJwZgkejgefG-HN1RZjpLh-Ru91j8O6eB8A", "Phone", listOf("words"))
            for ((n, r) in rows("items_refused").withIndex()) {
                assertThrows(r.text("why"), Broken::class.java) { items.together { items.take(hex(ByteArray(16) { n.toByte() }), 1, "00", r.obj("item")) } }
            }
            assertEquals("and nothing of them is left", 0, db.all("SELECT 1 FROM sync_items UNION ALL SELECT 1 FROM snippets") {}.size)
        }
    }

    @Test fun theNextVersion() {
        for (r in rows("next_version")) JdbcDb(null).use { db ->
            val items = Items(db)
            items.start("x", "Phone", listOf("words"))
            db.run("INSERT INTO snippets(trigger, text) VALUES('a', 'b')")
            val newest = r.whole("newest_seen")
            val id = db.all("SELECT id FROM sync_items") { it.text(0) }.single()
            if (newest > 0) db.run("UPDATE sync_items SET version=?, mark='00' WHERE id=?", newest, id)
            val there = r.whole("on_the_server")
            val out = items.outgoing(if (there == newest) emptyMap() else mapOf(id to there)).next().single()
            assertEquals(r["over"] to r["version"], out.over to out.version)
        }
    }
}
