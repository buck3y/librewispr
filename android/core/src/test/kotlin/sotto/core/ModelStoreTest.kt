package sotto.core

import com.sun.net.httpserver.HttpExchange
import com.sun.net.httpserver.HttpServer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.net.InetSocketAddress
import java.security.MessageDigest
import kotlin.random.Random

/** Downloads, against a server on this computer that can be told to misbehave. */
class ModelStoreTest {
    @get:Rule val tmp = TemporaryFolder()
    private lateinit var server: HttpServer
    private val asked = ArrayList<String>() // path and Range of each request
    private val served = HashMap<String, ByteArray>()
    private var dropAfter = -1 // bytes, once
    private var ignoreRange = false
    private var status = 200

    @Before fun start() {
        server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/", ::answer)
        server.start()
    }

    @After fun stop() = server.stop(0)

    private fun answer(x: HttpExchange) {
        val range = x.requestHeaders.getFirst("Range")
        asked += x.requestURI.path + " " + (range ?: "all")
        if (x.requestURI.path.startsWith("/moved/")) {
            x.responseHeaders.add("Location", "/" + x.requestURI.path.removePrefix("/moved/"))
            x.sendResponseHeaders(302, -1)
            return x.close()
        }
        val body = served[x.requestURI.path.trim('/')]
        if (body == null || status != 200) {
            x.sendResponseHeaders(if (body == null) 404 else status, -1)
            return x.close()
        }
        val from = if (range == null || ignoreRange) 0 else range.removePrefix("bytes=").removeSuffix("-").toInt()
        if (from >= body.size) {
            x.sendResponseHeaders(416, -1)
            return x.close()
        }
        x.sendResponseHeaders(if (from > 0) 206 else 200, (body.size - from).toLong())
        val until = if (dropAfter >= 0) minOf(body.size, from + dropAfter) else body.size
        dropAfter = -1
        x.responseBody.write(body, from, until - from)
        x.responseBody.flush()
        x.close()
    }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }
    private fun url(path: String) = "http://127.0.0.1:${server.address.port}/$path"
    private fun store() = ModelStore(tmp.root).apply { wait = {} }

    private val encoder = Random(1).nextBytes(300_000)
    private fun pieces(vararg files: Pair<String, ByteArray>, prefix: String = ""): Model {
        files.forEach { (n, b) -> served[n] = b }
        return Model("t", "T", "", 1, "t-folder", files = files.map { (n, b) -> Piece(n, url(prefix + n), sha(b)) })
    }

    private val archive = ModelStoreTest::class.java.getResourceAsStream("/tiny.tar.bz2")!!.readBytes()
    private fun packed(sha: String = sha(archive)): Model {
        served["tiny.tar.bz2"] = archive
        return Model("p", "P", "", 1, "tiny", archive = Piece("tiny.tar.bz2", url("tiny.tar.bz2"), sha))
    }

    @Test fun filesArriveWholeAndInPlace() {
        val m = pieces("encoder.int8.onnx" to encoder, "tokens.txt" to "a 1\n".toByteArray(), prefix = "moved/")
        val seen = ArrayList<Pair<Double, String>>()
        store().download(m, { p, s -> seen += p to s })
        assertTrue(store().installed(m))
        assertArrayEquals(encoder, store().part(m, "encoder")!!.readBytes())
        assertEquals(listOf("encoder.int8.onnx", "tokens.txt"), store().folder(m).list()!!.sorted())
        assertEquals(1.0 to "Ready", seen.last())
        assertEquals(seen.map { it.first }.sorted(), seen.map { it.first })
        assertEquals(listOf("t-folder"), tmp.root.list()!!.toList())
        store().remove(m)
        assertFalse(store().installed(m))
        assertEquals(0, tmp.root.list()!!.size)
    }

    @Test fun aDroppedConnectionIsPickedUpWhereItStopped() {
        val m = pieces("encoder.int8.onnx" to encoder, "tokens.txt" to byteArrayOf(1))
        dropAfter = 100_000
        store().download(m, { _, _ -> })
        assertEquals("/encoder.int8.onnx all", asked[0])
        assertTrue(asked[1], Regex("/encoder.int8.onnx bytes=[1-9]\\d+-").matches(asked[1]))
        assertArrayEquals(encoder, store().part(m, "encoder")!!.readBytes())
    }

    @Test fun anotherDayItCarriesOn() {
        val m = pieces("decoder.int8.onnx" to encoder.copyOf(5000), "encoder.int8.onnx" to encoder, "tokens.txt" to byteArrayOf(1))
        var n = 0.0
        assertThrows(Stopped::class.java) { store().download(m, { p, _ -> n = p }, { n > 0.1 }) }
        assertTrue(store().hasPartial(m))
        assertFalse(store().installed(m))
        asked.clear()
        store().download(m, { _, _ -> })
        assertFalse("a finished file is fetched again", asked.any { "decoder" in it })
        assertTrue(asked[0], "bytes=" in asked[0])
        assertArrayEquals(encoder, store().part(m, "encoder")!!.readBytes())
        assertFalse(store().hasPartial(m))
    }

    @Test fun aServerThatCannotCarryOnStartsAgain() {
        val m = pieces("encoder.int8.onnx" to encoder, "tokens.txt" to byteArrayOf(1))
        dropAfter = 100_000
        ignoreRange = true
        var last = 0.0
        store().download(m, { p, _ -> last = p })
        assertArrayEquals(encoder, store().part(m, "encoder")!!.readBytes())
        assertEquals(1.0, last, 0.0)
    }

    @Test fun aWholeFileWaitingToBeCheckedIsNotFetchedAgain() {
        val m = pieces("encoder.int8.onnx" to encoder, "tokens.txt" to byteArrayOf(1))
        File(tmp.root, "t-folder.new").mkdirs()
        File(tmp.root, "t-folder.new/encoder.int8.onnx.part").writeBytes(encoder)
        store().download(m, { _, _ -> })
        assertTrue(store().installed(m))
    }

    @Test fun aDamagedFileIsRefusedAndForgotten() {
        val m = pieces("encoder.int8.onnx" to encoder, "tokens.txt" to byteArrayOf(1))
        served["encoder.int8.onnx"] = encoder.copyOf().also { it[7]++ }
        val e = assertThrows(DownloadError::class.java) { store().download(m, { _, _ -> }) }
        assertTrue(e.message!!, "damaged" in e.message!!)
        assertFalse(store().installed(m))
        served["encoder.int8.onnx"] = encoder
        store().download(m, { _, _ -> })
        assertTrue(store().installed(m))
    }

    @Test fun troubleIsReportedInWords() {
        val m = pieces("encoder.int8.onnx" to encoder, "tokens.txt" to byteArrayOf(1))
        status = 503
        assertTrue("503" in assertThrows(DownloadError::class.java) { store().download(m, { _, _ -> }) }.message!!)
        assertEquals("one try and four more", 5, asked.size)
        served.clear()
        asked.clear()
        assertTrue("404" in assertThrows(DownloadError::class.java) { store().download(m, { _, _ -> }) }.message!!)
        assertEquals("a missing file won't appear by asking again", 1, asked.size)
        server.stop(0)
        assertTrue("connection" in assertThrows(DownloadError::class.java) { store().download(m, { _, _ -> }) }.message!!)
        val huge = Model("h", "H", "", 1_000_000_000, "h", files = m.files)
        assertTrue("room" in assertThrows(DownloadError::class.java) { store().download(huge, { _, _ -> }) }.message!!)
    }

    @Test fun archivesAreUnpackedWithoutTheirExtras() {
        val m = packed()
        store().download(m, { _, _ -> })
        assertEquals(listOf("encoder.int8.onnx", "tokens.txt"), store().folder(m).list()!!.sorted())
        assertEquals("hello 0\nworld 1\n", File(store().folder(m), "tokens.txt").readText())
        assertEquals(listOf("tiny"), tmp.root.list()!!.toList())
        assertThrows(DownloadError::class.java) { store().download(packed(sha(byteArrayOf())), { _, _ -> }) }
        assertTrue("a failed update keeps the old one", store().installed(m))
    }

    @Test fun anArchiveThatWasFetchedButNotUnpackedIsNotFetchedAgain() {
        File(tmp.root, "tiny.tar.bz2").writeBytes(archive)
        store().download(packed(), { _, _ -> })
        assertEquals(0, asked.size)
        assertTrue(store().installed(packed()))
    }

    @Test fun leftoversCanBeThrownAway() {
        File(tmp.root, "tiny.tar.bz2.part").writeBytes(byteArrayOf(1))
        assertTrue(store().hasPartial(packed()))
        store().removePartial(packed())
        assertEquals(0, tmp.root.list()!!.size)
    }

    @Test fun theRightModelForThePhone() {
        assertEquals("parakeet-small", Models.recommended("en", 6_000_000_000, 8).id)
        assertEquals("parakeet-en", Models.recommended("en", 7_800_000_000, 8).id)
        assertEquals("parakeet-small", Models.recommended("en", 12_000_000_000, 4).id)
        assertEquals("ribbon", Models.recommended("de", 6_000_000_000, 8).id)
        assertTrue(Models.all.all { m -> (m.files + listOfNotNull(m.archive)).all { it.url.startsWith("https://") && it.sha256.length == 64 } })
    }
}
