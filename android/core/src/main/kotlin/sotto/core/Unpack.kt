package sotto.core

import java.io.File
import java.io.IOException
import java.io.InputStream

// Models come as .tar.bz2. Java and Android can't read either, and the usual library brings three more with it.

/** Decompresses bzip2, checking every block's checksum. */
class Bzip2(private val from: InputStream) : InputStream() {
    private var bits = 0L
    private var have = 0
    private val input = ByteArray(1 shl 16)
    private var inputAt = 0
    private var inputEnd = 0

    private var tt = IntArray(0)
    private var out = ByteArray(1 shl 16) // finished bytes
    private var outAt = 0
    private var outEnd = 0

    // Where the undoing of the current block has got to.
    private var left = 0
    private var pos = 0
    private var last = -1
    private var run = 0
    private var crc = 0
    private var expected = 0
    private var open = false // in the middle of a block
    private var ended = false

    init {
        header(first = true)
    }

    private fun byte(): Int {
        if (inputAt == inputEnd) {
            inputEnd = from.read(input, 0, input.size)
            inputAt = 0
            if (inputEnd <= 0) {
                inputEnd = 0
                return -1
            }
        }
        return input[inputAt++].toInt() and 255
    }

    private fun read(n: Int): Int {
        while (have < n) {
            val b = byte()
            if (b < 0) throw IOException("bzip2: ends early")
            bits = (bits shl 8) or b.toLong()
            have += 8
        }
        have -= n
        return (bits ushr have).toInt() and ((1L shl n) - 1).toInt()
    }

    private fun header(first: Boolean): Boolean {
        have -= have % 8 // a new stream starts on a whole byte
        val b = if (have >= 8) read(8) else byte()
        if (b < 0 && !first) return false
        if (b != 'B'.code || read(8) != 'Z'.code || read(8) != 'h'.code) throw IOException("bzip2: not a bzip2 file")
        val level = read(8) - '0'.code
        if (level !in 1..9) throw IOException("bzip2: not a bzip2 file")
        if (tt.size < level * 100_000) tt = IntArray(level * 100_000)
        return true
    }

    /** Reads and sorts out the next block. False at the end. */
    private fun block(): Boolean {
        while (true) {
            val magic = (read(24).toLong() shl 24) or read(24).toLong()
            expected = read(32)
            if (magic == 0x314159265359L) break
            if (magic != 0x177245385090L) throw IOException("bzip2: damaged")
            if (!header(first = false)) return false
        }
        if (read(1) != 0) throw IOException("bzip2: made by a version from before 1996")
        val origin = read(24)

        val groups = read(16)
        val symbols = ByteArray(256)
        var used = 0
        for (i in 0 until 16) {
            if (groups and (0x8000 ushr i) == 0) continue
            val some = read(16)
            for (j in 0 until 16) if (some and (0x8000 ushr j) != 0) symbols[used++] = (i * 16 + j).toByte()
        }
        if (used == 0) throw IOException("bzip2: damaged")
        val alphabet = used + 2

        val tables = read(3)
        val selectorCount = read(15)
        if (tables !in 2..6 || selectorCount == 0) throw IOException("bzip2: damaged")
        val order = IntArray(tables) { it }
        val selectors = ByteArray(selectorCount)
        for (i in 0 until selectorCount) {
            var j = 0
            while (read(1) == 1) if (++j >= tables) throw IOException("bzip2: damaged")
            val t = order[j]
            while (j > 0) order[j] = order[--j]
            order[0] = t
            selectors[i] = t.toByte()
        }

        val codes = Array(tables) {
            val lengths = IntArray(alphabet)
            var length = read(5)
            for (i in 0 until alphabet) {
                while (true) {
                    if (length !in 1..20) throw IOException("bzip2: damaged")
                    if (read(1) == 0) break
                    if (read(1) == 0) length++ else length--
                }
                lengths[i] = length
            }
            Code(lengths)
        }

        // Huffman codes, runs and move-to-front, straight into tt.
        val counts = IntArray(256)
        val tt = tt
        var size = 0
        var group = -1
        var inGroup = 0
        var code = codes[0]
        var runLength = 0
        var runBit = 1
        val end = alphabet - 1
        while (true) {
            if (inGroup == 0) {
                if (++group >= selectorCount) throw IOException("bzip2: damaged")
                code = codes[selectors[group].toInt()]
                inGroup = 50
            }
            inGroup--
            val symbol = symbol(code)
            if (symbol <= 1) {
                if (runBit > 1 shl 21) throw IOException("bzip2: damaged")
                runLength += runBit shl symbol
                runBit = runBit shl 1
                continue
            }
            if (runLength > 0) {
                if (runLength > tt.size - size) throw IOException("bzip2: damaged")
                val b = symbols[0].toInt() and 255
                counts[b] += runLength
                tt.fill(b, size, size + runLength)
                size += runLength
                runLength = 0
                runBit = 1
            }
            if (symbol == end) break
            if (size >= tt.size) throw IOException("bzip2: damaged")
            val at = symbol - 1
            val b = symbols[at]
            System.arraycopy(symbols, 0, symbols, 1, at)
            symbols[0] = b
            counts[b.toInt() and 255]++
            tt[size++] = b.toInt() and 255
        }
        if (origin >= size) throw IOException("bzip2: damaged")

        // The way back through the sorted text: each entry's upper bits say where the next byte is.
        var sum = 0
        for (i in 0 until 256) {
            val n = counts[i]
            counts[i] = sum
            sum += n
        }
        for (i in 0 until size) {
            val b = tt[i] and 255
            val to = counts[b]++
            tt[to] = tt[to] or (i shl 8)
        }
        pos = tt[origin] ushr 8
        left = size
        last = -1
        run = 0
        crc = -1
        return true
    }

    /** Canonical Huffman codes, with a table that answers the short ones at once. */
    private class Code(lengths: IntArray) {
        val limit = IntArray(22)
        val base = IntArray(22)
        val symbols = IntArray(lengths.size)
        val quick = ShortArray(1 shl QUICK) // length * 512 + symbol, or 0

        init {
            var at = 0
            var code = 0
            for (length in 1..20) {
                base[length] = at - code
                for (s in lengths.indices) {
                    if (lengths[s] != length) continue
                    if (length <= QUICK) {
                        val from = code shl (QUICK - length)
                        val until = from + (1 shl (QUICK - length))
                        if (until > quick.size) throw IOException("bzip2: damaged")
                        for (i in from until until) quick[i] = (length * 512 + s).toShort()
                    }
                    symbols[at++] = s
                    code++
                }
                limit[length] = code
                code = code shl 1
            }
        }

        companion object {
            const val QUICK = 10
        }
    }

    private fun symbol(code: Code): Int {
        while (have < 20) {
            val b = byte()
            if (b < 0) return slow(code)
            bits = (bits shl 8) or b.toLong()
            have += 8
        }
        val q = code.quick[(bits ushr (have - Code.QUICK)).toInt() and ((1 shl Code.QUICK) - 1)].toInt()
        if (q != 0) {
            have -= q shr 9
            return q and 511
        }
        return slow(code)
    }

    private fun slow(code: Code): Int {
        var value = 0
        for (length in 1..20) {
            value = (value shl 1) or read(1)
            if (value < code.limit[length]) {
                val at = value + code.base[length]
                if (at < 0 || at >= code.symbols.size) break
                return code.symbols[at]
            }
        }
        throw IOException("bzip2: damaged")
    }

    /** Fills [out]. False at the end. */
    private fun fill(): Boolean {
        outAt = 0
        outEnd = 0
        val tt = tt
        val out = out
        while (outEnd < out.size - 260) {
            if (left == 0) {
                if (open && crc.inv() != expected) throw IOException("bzip2: damaged")
                open = !ended && block()
                if (!open) {
                    ended = true
                    return outEnd > 0
                }
            }
            var n = outEnd
            var c = crc
            var l = left
            var p = pos
            while (l > 0 && n < out.size - 260) {
                val entry = tt[p]
                p = entry ushr 8
                val b = entry and 255
                l--
                if (run == 4) { // after four of the same: how many more
                    for (i in 0 until b) {
                        out[n++] = last.toByte()
                        c = (c shl 8) xor CRC[((c ushr 24) xor last) and 255]
                    }
                    run = 0
                    last = -1
                    continue
                }
                if (b == last) run++ else {
                    last = b
                    run = 1
                }
                out[n++] = b.toByte()
                c = (c shl 8) xor CRC[((c ushr 24) xor b) and 255]
            }
            outEnd = n
            crc = c
            left = l
            pos = p
        }
        return true
    }

    override fun read(): Int = if (outAt < outEnd || fill()) out[outAt++].toInt() and 255 else -1

    override fun read(b: ByteArray, off: Int, len: Int): Int {
        if (len == 0) return 0
        if (outAt == outEnd && !fill()) return -1
        val n = minOf(len, outEnd - outAt)
        System.arraycopy(out, outAt, b, off, n)
        outAt += n
        return n
    }

    override fun close() = from.close()

    private companion object {
        val CRC = IntArray(256) {
            var c = it shl 24
            repeat(8) { c = if (c < 0) (c shl 1) xor 0x04C11DB7 else c shl 1 }
            c
        }
    }
}

/** Unpacks the files for which [wanted] says so. Nothing can end up outside [to]. */
fun untar(tar: InputStream, to: File, wanted: (String) -> Boolean = { true }) {
    val header = ByteArray(512)
    val buffer = ByteArray(1 shl 16)
    val root = to.canonicalFile
    var longName: String? = null

    fun full(b: ByteArray, size: Int): Boolean {
        var n = 0
        while (n < size) {
            val r = tar.read(b, n, size - n)
            if (r < 0) return if (n == 0) false else throw IOException("tar: ends early")
            n += r
        }
        return true
    }

    fun text(at: Int, length: Int): String {
        var end = at
        while (end < at + length && header[end] != 0.toByte()) end++
        return String(header, at, end - at, Charsets.UTF_8)
    }

    fun copy(size: Long, sink: (ByteArray, Int) -> Unit) {
        var left = (size + 511) / 512 * 512
        var useful = size
        while (left > 0) {
            val n = tar.read(buffer, 0, minOf(left, buffer.size.toLong()).toInt())
            if (n < 0) throw IOException("tar: ends early")
            if (useful > 0) sink(buffer, minOf(useful, n.toLong()).toInt())
            useful -= n
            left -= n
        }
    }

    while (full(header, 512)) {
        if (header.all { it == 0.toByte() }) return
        val sum = text(148, 8).trim().toIntOrNull(8)
        if (sum != header.indices.sumOf { if (it in 148..155) 32 else header[it].toInt() and 255 }) throw IOException("tar: damaged")
        val size = text(124, 12).trim().ifEmpty { "0" }.toLongOrNull(8) ?: throw IOException("tar: damaged")
        val kind = header[156].toInt().toChar()
        val prefix = if (text(257, 5) == "ustar" && header[262] == 0.toByte()) text(345, 155) else ""
        val name = longName ?: if (prefix.isEmpty()) text(0, 100) else prefix + "/" + text(0, 100)
        if (kind == 'L' || kind == 'x') { // the next entry's name, when it is long: GNU's way and the standard one
            if (size > 1 shl 20) throw IOException("tar: damaged")
            val bytes = java.io.ByteArrayOutputStream()
            copy(size) { b, n -> bytes.write(b, 0, n) }
            val said = String(bytes.toByteArray(), Charsets.UTF_8)
            if (kind == 'L') longName = said.trimEnd('\u0000')
            else Regex("(?:^|\n)\\d+ path=([^\n]*)\n").find(said)?.let { longName = it.groupValues[1] }
            continue
        }
        longName = null
        if (kind != '0' && kind != '\u0000' || !wanted(name)) {
            copy(size) { _, _ -> }
            continue
        }
        val file = File(root, name).canonicalFile
        if (!file.path.startsWith(root.path + File.separator)) throw IOException("tar: reaches outside its folder")
        file.parentFile!!.mkdirs()
        file.outputStream().use { f -> copy(size) { b, n -> f.write(b, 0, n) } }
    }
}
