package sotto.core

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import kotlin.random.Random

class UnpackTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun run(vararg command: String, input: ByteArray? = null): ByteArray {
        val p = ProcessBuilder(*command).redirectError(ProcessBuilder.Redirect.DISCARD).start()
        val feed = Thread { p.outputStream.use { o -> input?.let(o::write) } }.apply { start() }
        return p.inputStream.readBytes().also { feed.join(); check(p.waitFor() == 0) }
    }

    private fun have(program: String) = System.getenv("PATH").split(File.pathSeparator).any { File(it, program).canExecute() }

    /** Against the real thing, with contents that reach every part of the format. */
    @Test fun readsWhatBzip2Writes() {
        assumeTrue(have("bzip2"))
        val r = Random(3)
        val samples = listOf(
            ByteArray(0), ByteArray(1), "banana".toByteArray(), ByteArray(3) { 7 }, ByteArray(4) { 7 }, ByteArray(5) { 7 }, ByteArray(255) { 7 }, ByteArray(259) { 7 }, ByteArray(260) { 7 },
            ByteArray(5_000_000), r.nextBytes(2_000_000), ByteArray(1_500_000) { (it / 7 % 256).toByte() }, ByteArray(300_000) { r.nextInt(2).toByte() },
            ByteArray(1_000_000) { if (r.nextInt(50) == 0) r.nextInt().toByte() else 65 }, "one two three four five ".repeat(90_000).toByteArray(),
        )
        for ((i, data) in samples.withIndex()) for (level in listOf("-1", "-9")) {
            assertArrayEquals("sample $i $level", data, Bzip2(ByteArrayInputStream(run("bzip2", "-c", level, input = data))).readBytes())
        }
        // Several files after one another count as one.
        val two = run("bzip2", "-c", input = samples[2]) + run("bzip2", "-c", input = samples[12])
        assertArrayEquals(samples[2] + samples[12], Bzip2(ByteArrayInputStream(two)).readBytes())
    }

    @Test fun damageIsNoticed() {
        val good = UnpackTest::class.java.getResourceAsStream("/tiny.tar.bz2")!!.readBytes()
        val whole = Bzip2(ByteArrayInputStream(good)).readBytes()
        val r = Random(5)
        repeat(400) {
            val bad = good.copyOf()
            val at = r.nextInt(4, good.size - 10)
            bad[at] = (bad[at].toInt() xor (1 shl r.nextInt(8))).toByte()
            val out = try {
                Bzip2(ByteArrayInputStream(bad)).readBytes()
            } catch (e: IOException) {
                null
            }
            assertFalse("a flipped bit at $at went unnoticed", out != null && !out.contentEquals(whole))
        }
        assertThrows(IOException::class.java) { Bzip2(ByteArrayInputStream(good.copyOf(good.size / 2))).copyTo(java.io.ByteArrayOutputStream()).let {} }
        assertThrows(IOException::class.java) { Bzip2(ByteArrayInputStream("PK not this".toByteArray())).close() }
    }

    @Test fun nothingLandsOutsideTheFolder() {
        assumeTrue(have("tar"))
        val from = tmp.newFolder("from")
        File(from, "a.txt").writeText("a")
        val long = "deep/".repeat(30) + "b.txt"
        File(from, long).apply { parentFile!!.mkdirs() }.writeText("b")
        for (format in listOf("gnu", "pax", "ustar")) {
            val to = tmp.newFolder("to-$format")
            untar(ByteArrayInputStream(run("tar", "--format=$format", "-C", from.path, "-cf", "-", ".")), to)
            assertEquals(format, "a", File(to, "a.txt").readText())
            assertEquals(format, "b", File(to, long).readText())
        }
        val evil = run("tar", "-P", "--transform=s,^,../,", "-C", from.path, "-cf", "-", "a.txt")
        assertThrows(IOException::class.java) { untar(ByteArrayInputStream(evil), tmp.newFolder("safe")) }
        assertFalse(File(tmp.root, "a.txt").exists())
    }

    /** `SOTTO_ARCHIVE=file.tar.bz2` unpacks a real model and compares it with what tar makes of it. */
    @Test fun aRealModel() {
        val archive = System.getenv("SOTTO_ARCHIVE")
        assumeTrue(archive != null)
        val from = System.nanoTime()
        File(archive!!).inputStream().buffered(1 shl 16).use { untar(Bzip2(it), tmp.root) }
        println("unpacked in %.1f s".format((System.nanoTime() - from) / 1e9))
        val theirs = tmp.newFolder("theirs")
        run("tar", "-xjf", archive, "-C", theirs.path)
        val files = theirs.walk().filter { it.isFile }.toList()
        for (f in files) assertArrayEquals(f.path, f.readBytes(), File(tmp.root, f.relativeTo(theirs).path).readBytes())
        println("${files.size} files are the same")
    }
}
