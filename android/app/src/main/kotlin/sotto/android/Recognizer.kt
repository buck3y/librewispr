package sotto.android

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Process
import android.os.RemoteException
import android.os.SharedMemory
import android.system.ErrnoException
import sotto.core.Model
import sotto.core.ModelStore
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** The message is shown to the user. */
class SpeechError(message: String) : Exception(message)

/**
 * Turns sound into text in [SpeechService]'s process, which is started when first needed and ended after a while
 * without use. Never call [warm] or [transcribe] from the main thread.
 */
class Recognizer(private val context: Context, private val models: ModelStore) {
    private class Link : ServiceConnection {
        val ready = CountDownLatch(1)
        @Volatile var speech: ISpeech? = null
        override fun onServiceConnected(name: ComponentName, service: IBinder) {
            speech = ISpeech.Stub.asInterface(service)
            ready.countDown()
        }
        override fun onServiceDisconnected(name: ComponentName) {
            speech = null
        }
        override fun onNullBinding(name: ComponentName) = ready.countDown()
    }

    private val main = Handler(Looper.getMainLooper())
    private val lock = Any()
    private var link: Link? = null
    private var pid = 0
    private val idle = Runnable { Thread(::stop, "sotto-rest").start() }

    /** The process running the model, or 0. */
    val process get() = pid

    private fun connect(): ISpeech {
        // Android starts the process again by itself when it has crashed, so ask each time which one it is.
        link?.speech?.let { if (it.asBinder().pingBinder()) return it.also { pid = it.pid() } }
        disconnect()
        val new = Link()
        val bound = context.bindService(Intent(context, SpeechService::class.java), new, Context.BIND_AUTO_CREATE or Context.BIND_IMPORTANT)
        link = new
        if (!bound || !new.ready.await(20, TimeUnit.SECONDS)) throw RemoteException()
        val speech = new.speech ?: throw RemoteException()
        pid = speech.pid()
        return speech
    }

    private fun disconnect() {
        link?.let(context::unbindService)
        if (pid != 0) Process.killProcess(pid)
        link = null
        pid = 0
    }

    /** Give the memory back. */
    fun stop() = synchronized(lock) { disconnect() }

    /** Give the memory back unless it is being used at this moment. */
    fun rest() {
        main.removeCallbacks(idle)
        main.post(idle)
    }

    private fun <T> ask(job: (ISpeech) -> T): T = synchronized(lock) {
        main.removeCallbacks(idle)
        try {
            for (attempt in 1..2) {
                var late = false
                try {
                    val speech = connect()
                    val running = pid
                    val giveUp = Runnable {
                        late = true
                        Process.killProcess(running)
                    }
                    main.postDelayed(giveUp, PATIENCE_MS)
                    try {
                        return job(speech)
                    } finally {
                        main.removeCallbacks(giveUp)
                    }
                } catch (e: RemoteException) { // it crashed, or the phone needed the memory
                    disconnect()
                    if (late) throw SpeechError("The speech model took too long")
                } catch (e: IllegalStateException) {
                    throw SpeechError(e.message ?: "The speech model failed")
                } catch (e: IllegalArgumentException) { // how sherpa-onnx says that it can't read a file
                    throw SpeechError(SpeechService.INCOMPLETE)
                } catch (e: ErrnoException) {
                    throw SpeechError("The phone is out of memory")
                }
            }
            throw SpeechError("The speech model stopped working. The phone may be short of memory")
        } finally {
            main.postDelayed(idle, IDLE_MS)
        }
    }

    /** Get a model ready. If that fails, the dictation that follows will say why. */
    fun warm(m: Model) {
        try {
            ask { it.load(models.folder(m).path) }
        } catch (_: SpeechError) {
        }
    }

    fun transcribe(m: Model, pcm: ByteArray): String {
        if (pcm.size < sotto.core.BYTES_PER_SECOND / 10) return ""
        return ask { speech ->
            SharedMemory.create("sotto", pcm.size).use { memory ->
                val to = memory.mapReadWrite()
                to.put(pcm)
                SharedMemory.unmap(to)
                speech.transcribe(models.folder(m).path, memory, pcm.size)
            }
        }
    }

    private companion object {
        const val PATIENCE_MS = 120_000L
        /** Loading again takes a second or two, and phones have other uses for the memory. */
        const val IDLE_MS = 5 * 60_000L
    }
}
