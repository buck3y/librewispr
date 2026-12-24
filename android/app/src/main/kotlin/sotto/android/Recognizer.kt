package sotto.android

import android.content.Context
import android.os.IBinder
import android.os.RemoteException
import android.os.SharedMemory
import android.system.ErrnoException
import sotto.core.Model
import sotto.core.ModelStore

/** The message is shown to the user. */
class SpeechError(message: String) : Exception(message)

/** Turns sound into text in [SpeechService]'s process. */
class Recognizer(context: Context, private val models: ModelStore) : Helper<ISpeech>(context, SpeechService::class.java, IDLE_MS) {
    override fun open(binder: IBinder): ISpeech = ISpeech.Stub.asInterface(binder)
    override fun pidOf(there: ISpeech) = there.pid()

    private fun <T> speech(job: (ISpeech) -> T): T = try {
        ask(PATIENCE_MS, 2, job = job)
    } catch (e: Late) {
        throw SpeechError("The speech model took too long")
    } catch (e: RemoteException) {
        throw SpeechError("The speech model stopped working. The phone may be short of memory")
    } catch (e: IllegalStateException) {
        throw SpeechError(e.message ?: "The speech model failed")
    } catch (e: IllegalArgumentException) { // how sherpa-onnx says that it can't read a file
        throw SpeechError(SpeechService.INCOMPLETE)
    } catch (e: ErrnoException) {
        throw SpeechError("The phone is out of memory")
    }

    /** Get a model ready. If that fails, the dictation that follows will say why. */
    fun warm(m: Model) {
        try {
            speech { it.load(models.folder(m).path) }
        } catch (_: SpeechError) {
        }
    }

    fun transcribe(m: Model, pcm: ByteArray): String {
        if (pcm.size < sotto.core.BYTES_PER_SECOND / 10) return ""
        return speech { there ->
            SharedMemory.create("sotto", pcm.size).use { memory ->
                val to = memory.mapReadWrite()
                to.put(pcm)
                SharedMemory.unmap(to)
                there.transcribe(models.folder(m).path, memory, pcm.size)
            }
        }
    }

    private companion object {
        const val PATIENCE_MS = 120_000L
        /** Loading again takes a second or two, and phones have other uses for the memory. */
        const val IDLE_MS = 5 * 60_000L
    }
}
