package sotto.core

import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URI
import java.security.MessageDigest
import kotlin.math.min

/** One file to fetch, from an address that never changes, and what its contents must add up to. */
class Piece(val name: String, val url: String, val sha256: String)

/** [archive]: one .tar.bz2 holding a folder. Otherwise [files] are fetched one by one. */
class Model(
    val id: String,
    val label: String,
    val detail: String,
    val mb: Int,
    val folder: String,
    val files: List<Piece> = emptyList(),
    val archive: Piece? = null,
    val englishOnly: Boolean = false,
    /** For phones with plenty of memory and a fast processor. */
    val big: Boolean = false,
) {
    /** The last file to arrive. Where it is, the whole model is. */
    internal val last get() = if (archive != null) "tokens.txt" else files.last().name
}

/** The same models, addresses and checksums as sotto/localstt.py and sotto/locallm.py. tools/parity.py compares them. */
object Models {
    private const val SMALL = "sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8"
    private const val UNIFIED = "sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming"
    private const val RIBBON = "sherpa-onnx-ribbon-1-int8"
    private const val UNIFIED_AT = "https://huggingface.co/csukuangfj2/$UNIFIED/resolve/8c3a10fb13408c7a7054f6898958bf1c64a8d6c7/"

    val all = listOf(
        Model(
            "parakeet-small", "Parakeet small", "Quick, and right for most phones. English only.", 108, SMALL, englishOnly = true,
            archive = Piece(
                "$SMALL.tar.bz2", "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$SMALL.tar.bz2",
                "f628312e9fdf8686374cb01a69425c41732529d540860311f16f37cbc32cfe9b",
            ),
        ),
        Model(
            "parakeet-en", "Parakeet Unified", "More accurate, for a recent phone with 8 GB of memory or more. English only.", 663, UNIFIED, englishOnly = true, big = true,
            files = listOf(
                Piece("encoder.int8.onnx", UNIFIED_AT + "encoder.int8.onnx", "6716910b7a0833997fec7a410494c995d70124001a0e9b66d6370d6aced577e0"),
                Piece("decoder.int8.onnx", UNIFIED_AT + "decoder.int8.onnx", "a5e223392c90e75f8144cdb5eb95af7625db389e39edef2bd1a9c872b3298fe6"),
                Piece("joiner.int8.onnx", UNIFIED_AT + "joiner.int8.onnx", "869f43f7d24595c55581ad3bf249a935fb8a71389fbdaa7504b9f46f93140f8a"),
                Piece("tokens.txt", UNIFIED_AT + "tokens.txt", "dc0b4584ab2e4ddbf888425c076c61b736e7356a015250db7d307e6f1a8188ff"),
            ),
        ),
        Model(
            "ribbon", "Ribbon 1", "25 European languages, picked up automatically. For a recent phone with 8 GB of memory or more.", 508, RIBBON, big = true,
            archive = Piece(
                "$RIBBON.tar.bz2", "https://huggingface.co/OpenWhispr/ribbon-1/resolve/54e728bc1eaa755c71c825240fd751088f534d08/onnx/$RIBBON.tar.bz2",
                "fddc7856f0d0bba14ce162963c0cb56001d0f1358c6fb56eb475161bf5e1c39c",
            ),
        ),
    )

    /** Tidies what was heard: "Friday, no wait, Thursday" becomes "Thursday". */
    val writer = Model(
        "text-edit-0.8b", "Text Edit 0.8B", "Takes in your corrections, and tidies punctuation.", 529, "openwhispr-text-edit-0.8b", big = true,
        files = listOf(
            Piece(
                "openwhispr-text-edit-0.8b-v1-Q4_K_M.gguf",
                "https://huggingface.co/OpenWhispr/openwhispr-text-edit-0.8b-GGUF/resolve/10d3c105d746f24f3ea7e18b151fef77ef62a39b/openwhispr-text-edit-0.8b-v1-Q4_K_M.gguf",
                "ff8c0e370a6be9cc4e0cc7937fe2cc14a3257a657d73e72c688e6de5248733a2",
            ),
        ),
    )

    operator fun get(id: String): Model? = (all + writer).find { it.id == id }

    /** The best fit for this phone and the language it is set to. */
    fun recommended(language: String, memoryBytes: Long, cores: Int): Model {
        val strong = memoryBytes > 7_000_000_000 && cores >= 8 // "8 GB" phones report a little less
        return when {
            language != "en" -> all.first { !it.englishOnly }
            strong -> all.first { it.id == "parakeet-en" }
            else -> all.first()
        }
    }
}

/** The message is shown to the user. */
class DownloadError(message: String, val retry: Boolean = false) : Exception(message)

class Stopped : Exception()

/** Models on disk: fetched only when asked, checked, and removable. */
class ModelStore(val root: File, private val connect: (String) -> HttpURLConnection = { URI(it).toURL().openConnection() as HttpURLConnection }) {
    /** Tries again after a dropped connection, this often in a row without getting any further. */
    var patience = 4
    var wait: (Int) -> Unit = { Thread.sleep(1000L * it * it) }

    fun folder(m: Model) = File(root, m.folder)

    fun installed(m: Model) = File(folder(m), m.last).exists()

    /** The file of a model that is only one. */
    fun file(m: Model) = File(folder(m), m.last)

    /** The part of a model named [part], such as "encoder". */
    fun part(m: Model, part: String): File? =
        folder(m).listFiles { f -> f.name.startsWith(part) && f.name.endsWith(".onnx") }?.minByOrNull { it.name }

    fun remove(m: Model) {
        // The file that marks it as complete goes first, so half a model never looks like a whole one.
        File(folder(m), m.last).delete()
        folder(m).deleteRecursively()
    }

    /** What is left of a download that was stopped or failed. */
    fun removePartial(m: Model) {
        File(root, m.folder + ".new").deleteRecursively()
        m.archive?.let {
            File(root, it.name).delete()
            File(root, it.name + ".part").delete()
        }
    }

    private fun partialBytes(m: Model): Long =
        File(root, m.folder + ".new").listFiles().orEmpty().sumOf { it.length() } +
            (m.archive?.let { File(root, it.name).length() + File(root, it.name + ".part").length() } ?: 0L)

    fun hasPartial(m: Model) = !installed(m) && partialBytes(m) > 0

    /** Fetch, verify and put a model in place. Carries on where an earlier attempt stopped. Throws [DownloadError] or [Stopped]. */
    fun download(m: Model, progress: (Double, String) -> Unit, stopped: () -> Boolean = { false }) {
        root.mkdirs()
        // An archive needs room for itself and for what comes out of it.
        val need = (m.mb * (if (m.archive != null) 2.5 else 1.1)).toLong() * 1_000_000 - partialBytes(m)
        if (root.usableSpace < need) throw DownloadError("Not enough room. This needs %.1f GB free".format(java.util.Locale.ROOT, need / 1e9))
        var done = 0L
        val step = { n: Long ->
            done += n
            progress(min(0.99, done / (m.mb * 1_000_000.0)), "Downloading")
        }
        val tmp = File(root, m.folder + ".new")
        val ready: File
        if (m.archive != null) {
            val packed = File(root, m.archive.name)
            fetch(m.archive, packed, step, stopped)
            progress(0.0, "Unpacking")
            tmp.deleteRecursively()
            val size = packed.length().toDouble()
            try {
                packed.inputStream().buffered(1 shl 16).use { file ->
                    val counted = Counted(file) { if (stopped()) throw Stopped() else progress(min(0.99, it / size), "Unpacking") }
                    // Only what the recognizer reads; archives also hold sample recordings.
                    untar(Bzip2(counted), tmp) { name -> name.endsWith(".onnx") || name.endsWith(".txt") }
                }
            } catch (e: IOException) {
                tmp.deleteRecursively()
                throw DownloadError(if (root.usableSpace < 50_000_000) "Not enough room to unpack it" else "The download couldn't be unpacked. Please try again")
            }
            packed.delete()
            ready = File(tmp, m.folder)
        } else {
            tmp.mkdirs()
            for (f in m.files) {
                val to = File(tmp, f.name)
                if (to.exists()) step(to.length()) else fetch(f, to, step, stopped) // finished in an earlier attempt
            }
            ready = tmp
        }
        if (!File(ready, m.last).exists()) throw DownloadError("The download is incomplete. Please try again")
        remove(m)
        if (!ready.renameTo(folder(m))) throw DownloadError("The model couldn't be saved")
        tmp.deleteRecursively()
        progress(1.0, "Ready")
    }

    private fun fetch(piece: Piece, to: File, step: (Long) -> Unit, stopped: () -> Boolean) {
        if (to.exists()) { // fetched and checked before, but not unpacked
            if (sha256(to, stopped) == piece.sha256) return step(to.length())
            to.delete()
        }
        val part = File(to.path + ".part")
        var counted = 0L // what `step` has been told about so far
        var failures = 0
        while (true) {
            val before = part.length()
            try {
                stream(piece.url, part, { counted += it; step(it) }, { counted }, stopped)
                break
            } catch (e: DownloadError) {
                if (!e.retry) throw e
                failures = if (part.length() > before) 1 else failures + 1
                if (failures > patience) throw e
                wait(failures)
                if (stopped()) throw Stopped()
            }
        }
        if (sha256(part, stopped) != piece.sha256) {
            part.delete()
            throw DownloadError("The download was damaged. Please try again")
        }
        if (!part.renameTo(to)) throw DownloadError("The download couldn't be saved")
    }

    private fun stream(url: String, part: File, step: (Long) -> Unit, counted: () -> Long, stopped: () -> Boolean) {
        var have = if (part.exists()) part.length() else 0L
        val c = connect(url)
        try {
            c.connectTimeout = 30_000
            c.readTimeout = 30_000
            c.instanceFollowRedirects = true
            c.setRequestProperty("User-Agent", "Sotto")
            c.setRequestProperty("Accept-Encoding", "identity")
            if (have > 0) c.setRequestProperty("Range", "bytes=$have-")
            val status = c.responseCode
            if (status == 416) return // nothing left to fetch
            if (status != 200 && status != 206) throw DownloadError("The download isn't available right now ($status)", retry = status >= 500 || status == 429)
            if (status != 206) have = 0
            step(have - counted())
            var left = c.contentLengthLong // -1: the server doesn't say
            java.io.FileOutputStream(part, have > 0).use { out ->
                val buffer = ByteArray(1 shl 16)
                val body = c.inputStream
                while (true) {
                    if (stopped()) throw Stopped()
                    val n = try {
                        body.read(buffer)
                    } catch (e: IOException) {
                        throw DownloadError("The download was interrupted. Try again to carry on", retry = true)
                    }
                    if (n < 0) break
                    out.write(buffer, 0, n)
                    step(n.toLong())
                    left -= n
                }
            }
            // Some systems report a dropped connection as an ordinary end.
            if (left > 0) throw DownloadError("The download was interrupted. Try again to carry on", retry = true)
        } catch (e: DownloadError) {
            throw e
        } catch (e: IOException) {
            if (part.parentFile!!.usableSpace < 5_000_000) throw DownloadError("Not enough room")
            throw DownloadError("Can't reach the download. Check your connection and try again to carry on", retry = true)
        } finally {
            c.disconnect()
        }
    }
}

private fun sha256(f: File, stopped: () -> Boolean): String {
    val digest = MessageDigest.getInstance("SHA-256")
    f.inputStream().use {
        val buffer = ByteArray(1 shl 16)
        while (true) {
            if (stopped()) throw Stopped()
            val n = it.read(buffer)
            if (n < 0) break
            digest.update(buffer, 0, n)
        }
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
}

/** Reports how far a stream has been read. */
private class Counted(private val from: InputStream, private val tell: (Long) -> Unit) : InputStream() {
    private var at = 0L
    override fun read(): Int = from.read().also { if (it >= 0) at++ }
    override fun read(b: ByteArray, off: Int, len: Int): Int = from.read(b, off, len).also {
        if (it > 0) at += it
        tell(at)
    }
    override fun close() = from.close()
}
