package sotto.android

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Process
import androidx.annotation.VisibleForTesting
import sotto.core.CHUNK
import sotto.core.Listener
import sotto.core.RATE
import java.io.File
import java.io.FileOutputStream
import java.io.IOException

/** 16 kHz mono 16-bit sound, in chunks of 20 ms. */
interface AudioSource {
    /** The next [CHUNK] bytes, or null when there are no more. Waits for them. */
    fun read(): ByteArray?

    /** Makes [read] return null. */
    fun stop()
    fun close()
}

/** The phone's microphone. On from here until [close]. */
class Microphone : AudioSource {
    @SuppressLint("MissingPermission") // checked before a dictation starts
    private val record = AudioRecord(
        MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
        maxOf(AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), RATE * 2),
    )

    @Volatile private var stopped = false

    init {
        try {
            if (record.state != AudioRecord.STATE_INITIALIZED) throw IOException()
            record.startRecording()
            if (record.recordingState != AudioRecord.RECORDSTATE_RECORDING) throw IOException()
        } catch (e: Exception) {
            record.release()
            throw IOException(e)
        }
    }

    override fun read(): ByteArray? {
        val chunk = ByteArray(CHUNK)
        var n = 0
        while (n < CHUNK) {
            if (stopped) return null
            val got = record.read(chunk, n, CHUNK - n)
            if (got <= 0) return null
            n += got
        }
        return chunk
    }

    override fun stop() {
        stopped = true
    }

    override fun close() {
        try {
            record.stop()
        } catch (_: IllegalStateException) { // it had stopped by itself
        }
        record.release()
    }

    companion object {
        /** The tests put a recorded sentence here. Nothing in the app itself does. */
        @VisibleForTesting
        var open: () -> AudioSource = ::Microphone
    }
}

/** Records on a thread of its own. The callbacks come from that thread. */
class Recorder(
    private val spool: File?, // a copy on disk, in case the app doesn't live to finish
    onSegment: (ByteArray) -> Unit,
    onLevel: (FloatArray) -> Unit,
    private val onEnd: (rest: ByteArray, problem: String?) -> Unit,
) {
    private val listener = Listener(onSegment, onLevel)
    @Volatile private var source: AudioSource? = null
    @Volatile private var stopping = false

    val seconds get() = sotto.core.seconds(listener.bytes)
    val spoke get() = listener.spoke
    val muted get() = listener.muted
    val quietMs get() = listener.quietMs

    fun start() = Thread(::run, "sotto-mic").start()

    private fun run() {
        Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
        var problem: String? = null
        var copy: FileOutputStream? = null
        try {
            val from = Microphone.open()
            source = from
            try {
                copy = try {
                    spool?.let(::FileOutputStream)
                } catch (e: IOException) { // not even room for that
                    null
                }
                while (!stopping) {
                    val chunk = from.read() ?: break
                    listener.feed(chunk)
                    try {
                        copy?.write(chunk)
                    } catch (e: IOException) { // the phone is full: go on without the copy
                        copy = null
                    }
                }
            } finally {
                from.close()
                source = null
                copy?.close()
            }
            if (!stopping) problem = if (listener.bytes > 0) "The microphone stopped" else "Can't open the microphone"
        } catch (e: Exception) { // a microphone in a state its maker didn't expect
            problem = if (listener.bytes > 0) "The microphone stopped" else "Can't open the microphone"
        }
        onEnd(listener.rest(), problem)
    }

    /** Ends with a call to onEnd. */
    fun stop() {
        stopping = true
        source?.stop()
    }
}
