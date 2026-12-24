package sotto.core

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

// Ported from sotto/audio.py: 16 kHz mono 16-bit sound, cut at pauses, plus levels for the waveform.
// Keep the two in step: tools/parity.py compares them.

const val RATE = 16_000
const val BYTES_PER_SECOND = RATE * 2
const val CHUNK = 640 // bytes: 20 ms
const val BANDS = 7

fun seconds(bytes: Int) = bytes / BYTES_PER_SECOND.toDouble()

/** Decides, chunk by chunk, whether someone is talking, relative to the room's own noise. */
class PauseDetector {
    private var floor = Double.NaN
    var quietMs = 0
        private set
    var spoke = false
        private set
    var peak = -90.0
        private set

    fun feed(db: Double) {
        floor = if (floor.isNaN()) db else max(-75.0, min(db, floor + 0.05))
        peak = max(peak, db)
        if (db > floor + 9 && db > -66) {
            spoke = true
            quietMs = 0
        } else {
            quietMs += 20
        }
    }
}

/**
 * Takes sound in chunks and hands back finished stretches of speech, cut at pauses, so that a long dictation is
 * turned into text while the speaker is still talking. Use from one thread; [spoke], [muted] and [bytes] can be read from any.
 */
class Listener(private val onSegment: (ByteArray) -> Unit, private val onLevel: (FloatArray) -> Unit = {}) {
    private val pauses = PauseDetector()
    private var held = ByteArray(BYTES_PER_SECOND * 16)
    private var size = 0
    private val bands = Bands()
    private var chunks = 0

    @Volatile var bytes = 0
        private set

    @Volatile var spoke = false
        private set

    /** How long nobody has said anything, in ms. */
    @Volatile var quietMs = 0
        private set

    @Volatile private var peak = -90.0

    /** The microphone is on but there isn't even a hiss: something is blocking it. */
    val muted get() = bytes > RATE && peak <= -85

    /** [chunk] is exactly [CHUNK] bytes. */
    fun feed(chunk: ByteArray) {
        require(chunk.size == CHUNK)
        if (size + CHUNK > held.size) held = held.copyOf(held.size * 2)
        chunk.copyInto(held, size)
        size += CHUNK
        bytes += CHUNK
        val x = FloatArray(CHUNK / 2) { ((chunk[2 * it].toInt() and 255) or (chunk[2 * it + 1].toInt() shl 8)).toFloat() }
        if (bytes > BYTES_PER_SECOND / 10) { // ignore the microphone's switch-on pop
            pauses.feed(20 * log10(sqrt(x.sumOf { (it * it).toDouble() } / x.size) / 32768 + 1e-9))
            spoke = pauses.spoke
            quietMs = pauses.quietMs
            peak = pauses.peak
        }
        bands.push(x)
        if (++chunks % 2 == 0) onLevel(bands.levels())
        if (pauses.quietMs >= pauseNeeded(size / BYTES_PER_SECOND.toDouble())) {
            // Leave half the pause on each side so no word loses its edge.
            val keep = max(CHUNK, min(pauses.quietMs, 600) / 40 * CHUNK)
            val segment = held.copyOf(size - keep)
            held.copyInto(held, 0, size - keep, size)
            size = keep
            onSegment(segment)
        }
    }

    /** Whatever hasn't been handed to onSegment yet. */
    fun rest(): ByteArray = held.copyOf(size).also { size = 0 }

    companion object {
        const val MIN_SEGMENT_S = 12
        const val MAX_SEGMENT_S = 60

        /** How long a pause (ms) ends a segment. Fussy at first, then less so as the segment grows. */
        fun pauseNeeded(seconds: Double): Double = when {
            seconds < MIN_SEGMENT_S -> Double.POSITIVE_INFINITY
            seconds < 15 -> 600.0
            seconds < 25 -> 400.0
            seconds < 40 -> 240.0
            seconds < MAX_SEGMENT_S -> 60.0
            else -> 0.0
        }
    }
}

/** Cut a long stretch of sound at its pauses, the way a live recording is cut. Speech models lose words when given minutes at once. */
fun split(pcm: ByteArray): List<ByteArray> {
    if (pcm.size <= 45 * BYTES_PER_SECOND) return listOf(pcm)
    val out = ArrayList<ByteArray>()
    val listener = Listener({ out += it })
    for (at in 0..pcm.size - CHUNK step CHUNK) listener.feed(pcm.copyOfRange(at, at + CHUNK))
    val rest = listener.rest() + pcm.copyOfRange(pcm.size / CHUNK * CHUNK, pcm.size)
    if (rest.isNotEmpty()) out += rest
    return out
}

/** Loudness in seven bands, from low voices to consonants, each 0 to 1. */
internal class Bands {
    private val recent = FloatArray(SIZE)
    private var ref = 1.0 // loudest band seen recently, for scaling the waveform

    fun push(x: FloatArray) {
        recent.copyInto(recent, 0, SIZE / 2, SIZE)
        x.copyInto(recent, SIZE / 2)
    }

    fun levels(): FloatArray {
        val x = DoubleArray(SIZE) { recent[it] * WINDOW[it] }
        val loud = DoubleArray(BANDS) { band ->
            val bins = BINS[band]
            sqrt(bins.sumOf { power(x, it) } / bins.size) / SIZE * (1 + 2.2 * band / (BANDS - 1)) // speech tilts down
        }
        ref = max(loud.max(), max(ref * 0.995, 12.0))
        return FloatArray(BANDS) { (loud[it] / ref).pow(0.6).coerceIn(0.0, 1.0).toFloat() }
    }

    /** The squared size of one frequency (Goertzel's method). Only about 200 are needed, so a full transform would be wasteful. */
    private fun power(x: DoubleArray, bin: Int): Double {
        val c = COS[bin]
        var a = 0.0
        var b = 0.0
        for (v in x) {
            val next = v + c * a - b
            b = a
            a = next
        }
        return max(0.0, a * a + b * b - c * a * b)
    }

    private companion object {
        const val SIZE = 640
        const val STEP = RATE / SIZE.toDouble() // Hz between bins
        val WINDOW = DoubleArray(SIZE) { 0.5 - 0.5 * cos(2 * PI * it / (SIZE - 1)) }
        val COS = DoubleArray(SIZE / 2 + 1) { 2 * cos(2 * PI * it / SIZE) }
        val EDGES = DoubleArray(BANDS + 1) { if (it == BANDS) 5200.0 else 110.0 * (5200.0 / 110.0).pow(it / BANDS.toDouble()) }
        val BINS = Array(BANDS) { band -> (0..SIZE / 2).filter { it * STEP >= EDGES[band] && it * STEP < EDGES[band + 1] }.toIntArray() }
    }
}

/** A playable file around the raw sound. */
fun wav(pcm: ByteArray): ByteArray {
    val out = java.nio.ByteBuffer.allocate(44 + pcm.size).order(java.nio.ByteOrder.LITTLE_ENDIAN)
    out.put("RIFF".toByteArray()).putInt(36 + pcm.size).put("WAVEfmt ".toByteArray())
    out.putInt(16).putShort(1).putShort(1).putInt(RATE).putInt(BYTES_PER_SECOND).putShort(2).putShort(16)
    return out.put("data".toByteArray()).putInt(pcm.size).put(pcm).array()
}

/** The sound inside a 16 kHz mono 16-bit WAV file, or null if it is something else. */
fun pcmOf(wav: ByteArray): ByteArray? {
    if (wav.size < 12 || String(wav, 0, 4) != "RIFF" || String(wav, 8, 4) != "WAVE") return null
    val b = java.nio.ByteBuffer.wrap(wav).order(java.nio.ByteOrder.LITTLE_ENDIAN)
    var at = 12
    var ok = false
    while (at + 8 <= wav.size) {
        val name = String(wav, at, 4)
        val length = b.getInt(at + 4)
        at += 8
        if (length < 0) return null
        if (name == "fmt " && length >= 16 && at + 16 <= wav.size) ok = b.getShort(at).toInt() == 1 && b.getShort(at + 2).toInt() == 1 && b.getInt(at + 4) == RATE && b.getShort(at + 14).toInt() == 16
        if (name == "data") return if (ok) wav.copyOfRange(at, min(wav.size.toLong(), at.toLong() + length).toInt()) else null
        at += length + (length and 1)
    }
    return null
}
