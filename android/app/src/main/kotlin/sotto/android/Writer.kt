package sotto.android

import android.app.ActivityManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder
import android.os.Process
import android.os.RemoteException
import android.os.SystemClock
import androidx.annotation.VisibleForTesting
import sotto.core.Model
import sotto.core.ModelStore
import sotto.core.Models
import sotto.core.Question
import java.io.File

/**
 * Asks the clean-up model in [WriterService]'s process. It is a help and never a must: whatever goes wrong here, the answer
 * is null, and the text is finished by rules alone.
 */
class Writer(private val context: Context, private val models: ModelStore) : Helper<IWriter>(context, WriterService::class.java, IDLE_MS) {
    private val model: Model get() = Models.writer

    override fun open(binder: IBinder): IWriter = IWriter.Stub.asInterface(binder)
    override fun pidOf(there: IWriter) = there.pid()

    val installed get() = models.installed(model)

    @Volatile private var roomy = false

    /** Loading it into a phone that has no room would only push out what the user is doing. */
    private fun room(): Boolean {
        if (process != 0) return true
        val now = ActivityManager.MemoryInfo().also { context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        val free = if (now.lowMemory) 0 else now.availMem - now.threshold
        roomy = now.totalMem > 7_000_000_000 && free > 2 * NEEDS
        return free > NEEDS
    }

    private fun <T> writer(patienceMs: Long, queueMs: Long = Long.MAX_VALUE, job: (IWriter) -> T): T? = try {
        if (installed && room()) ask(patienceMs, 1, queueMs, job) else null
    } catch (e: Late) {
        null
    } catch (e: RemoteException) {
        null
    } catch (e: IllegalStateException) {
        null
    }

    fun warm(instructions: String) {
        loading = true
        try {
            val loaded = writer(30_000) { it.load(models.file(model).path, roomy, instructions) }
            ready = if (loaded == true) process else 0
        } finally {
            loading = false
        }
    }

    @Volatile private var ready = 0
    @Volatile private var loading = false
    /** Loaded, and waiting for something to do. */
    val awake get() = ready != 0 && ready == process && alive

    /** How often in a row it had no answer in time. Then nobody should wait for it each time, but now and then it gets another chance. */
    private var misses = 0
    val struggling get() = misses >= ENOUGH_MISSES

    /** Within [budgetMs], also when it is still being loaded. */
    fun write(q: Question, budgetMs: Long): String? {
        if (struggling && misses++ % 5 != 0) return null
        if (!awake && !loading) { // the phone needed the memory: don't make anyone wait for all of that again
            Thread({ warm(q.instructions) }, "sotto-warm").start()
            return null
        }
        val end = SystemClock.uptimeMillis() + budgetMs
        val answer = writer(budgetMs + GRACE_MS, budgetMs) {
            val left = end - SystemClock.uptimeMillis()
            if (left < 300) null else it.write(models.file(model).path, roomy, q.instructions, q.more, q.said, q.most, left)
        }
        if (answer != null) misses = 0 else if (!struggling) misses++
        return answer
    }

    fun stats(): String = writer(1000) { it.stats() }.orEmpty()

    companion object {
        private const val IDLE_MS = 3 * 60_000L
        /** It stops by itself when its time is up. This long after that it must have hung. */
        private const val GRACE_MS = 2000L
        private const val ENOUGH_MISSES = 4
        /** What it takes, in bytes: 230 MB of its own, and the model's file, which Android can drop and read again. With [roomy], 720 MB of its own. */
        const val NEEDS = 600_000_000L
        /** Phones with less memory aren't offered it, in bytes. "6 GB" phones report about 5.6. */
        @VisibleForTesting
        var smallest = 5_400_000_000L
    }
}

/** Runs the clean-up model, in a process of its own: when the phone runs out of memory, this goes and the speech model stays. */
class WriterService : Service() {
    private var handle = 0L
    private var current = ""

    private val binder = object : IWriter.Stub() {
        override fun pid() = Process.myPid()

        @Synchronized
        override fun load(file: String, roomy: Boolean, instructions: String) = ready(file, roomy) && Engine.prepare(handle, instructions.toByteArray())

        @Synchronized
        override fun write(file: String, roomy: Boolean, instructions: String, more: String, said: String, most: Int, budget: Long): String? {
            if (!ready(file, roomy)) return null
            return Engine.write(handle, instructions.toByteArray(), more.toByteArray(), said.toByteArray(), most, budget)?.let { String(it) }
        }

        @Synchronized
        override fun stats() = if (handle == 0L) "" else String(Engine.stats(handle))
    }

    private fun ready(file: String, roomy: Boolean): Boolean {
        if (current == file && handle != 0L) return true
        if (handle != 0L) Engine.close(handle)
        current = file
        handle = Engine.open(file.toByteArray(), fastCores(), roomy)
        return handle != 0L
    }

    override fun onBind(intent: Intent?): IBinder = binder

    override fun onDestroy() {
        super.onDestroy()
        Process.killProcess(Process.myPid()) // an empty process would linger with the model's memory still in it
    }
}

/** Phones pair a few fast cores with slow ones, and using the slow ones as well makes everyone wait for them. One stays free for the screen. */
fun fastCores(): Int {
    val speeds = (0 until Runtime.getRuntime().availableProcessors()).mapNotNull {
        runCatching { File("/sys/devices/system/cpu/cpu$it/cpufreq/cpuinfo_max_freq").readText().trim().toLong() }.getOrNull()
    }
    val fast = if (speeds.isEmpty()) Runtime.getRuntime().availableProcessors() else speeds.count { it >= speeds.max() * 0.7 }
    return (fast - 1).coerceIn(2, 4)
}

/** app/src/main/cpp. Text goes in and out as UTF-8. */
internal object Engine {
    /** Which processor library was chosen, for the tests. */
    val library: String

    init {
        System.loadLibrary("writer")
        val arm = listOf("armv8.0_1", "armv8.2_1", "armv8.2_2", "armv8.6_1", "armv9.0_1").map { "android_$it" }
        val names = (arm + listOf("x64", "sse42", "haswell")).map { "libggml-cpu-$it.so".toByteArray() }
        library = String(choose(names.toTypedArray()))
    }

    @JvmStatic external fun choose(names: Array<ByteArray>): ByteArray
    @JvmStatic external fun open(file: ByteArray, threads: Int, roomy: Boolean): Long
    @JvmStatic external fun close(handle: Long)
    @JvmStatic external fun prepare(handle: Long, instructions: ByteArray): Boolean
    @JvmStatic external fun write(handle: Long, instructions: ByteArray, more: ByteArray, said: ByteArray, most: Int, budget: Long): ByteArray?
    @JvmStatic external fun stats(handle: Long): ByteArray
    @JvmStatic external fun stop(handle: Long)
}
