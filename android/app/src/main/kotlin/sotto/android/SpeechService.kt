package sotto.android

import android.app.Service
import android.content.Intent
import android.os.Process
import android.os.SharedMemory
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineTransducerModelConfig
import java.io.File
import java.nio.ByteOrder

/** Runs a speech model. Started by [Recognizer] when first needed, and gone after a while without use. */
class SpeechService : Service() {
    private var current = ""
    private var model: OfflineRecognizer? = null

    private val binder = object : ISpeech.Stub() {
        override fun pid() = Process.myPid()

        @Synchronized
        override fun load(folder: String) {
            open(folder)
        }

        @Synchronized
        override fun transcribe(folder: String, sound: SharedMemory, bytes: Int): String {
            val rec = open(folder)
            val samples = FloatArray(bytes / 2)
            val memory = sound.mapReadOnly()
            try {
                val shorts = memory.order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
                for (i in samples.indices) samples[i] = shorts.get(i) / 32768f
            } finally {
                SharedMemory.unmap(memory)
                sound.close()
            }
            val stream = rec.createStream()
            try {
                stream.acceptWaveform(samples, sotto.core.RATE)
                rec.decode(stream)
                return rec.getResult(stream).text.trim()
            } finally {
                stream.release()
            }
        }
    }

    private fun open(folder: String): OfflineRecognizer {
        model?.takeIf { current == folder }?.let { return it }
        model?.release() // free the old one first
        model = null
        fun part(name: String) = File(folder).listFiles { f -> f.name.startsWith(name) && f.name.endsWith(".onnx") }?.minOrNull()?.path
        val encoder = part("encoder")
        val decoder = part("decoder")
        val joiner = part("joiner")
        val tokens = File(folder, "tokens.txt")
        // Only some kinds of exception can travel to the other process. This is one.
        if (encoder == null || decoder == null || joiner == null || !tokens.exists()) throw IllegalStateException(INCOMPLETE)
        val config = OfflineRecognizerConfig(
            featConfig = FeatureConfig(sampleRate = sotto.core.RATE),
            modelConfig = OfflineModelConfig(
                transducer = OfflineTransducerModelConfig(encoder = encoder, decoder = decoder, joiner = joiner),
                tokens = tokens.path,
                modelType = "nemo_transducer",
                // Phones pair a few fast cores with slow ones. Using the slow ones as well makes everyone wait for them.
                numThreads = (Runtime.getRuntime().availableProcessors() / 2).coerceIn(2, 4),
            ),
        )
        return OfflineRecognizer(assetManager = null, config = config).also {
            model = it
            current = folder
        }
    }

    override fun onBind(intent: Intent?) = binder

    override fun onDestroy() {
        super.onDestroy()
        // An empty process would linger with the model's memory still in it.
        Process.killProcess(Process.myPid())
    }

    companion object {
        const val INCOMPLETE = "The speech model is damaged. Please download it again"
    }
}
