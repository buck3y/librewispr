package sotto.android

import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Process
import android.os.RemoteException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/**
 * One of our services that runs a model in a process of its own. It is started when first needed and ended after a while
 * without use, and that is how its memory is given back. Use it from worker threads only.
 */
abstract class Helper<S>(private val context: Context, private val service: Class<out Service>, private val idleMs: Long) {
    private class Link<S>(private val open: (IBinder) -> S) : ServiceConnection {
        val ready = CountDownLatch(1)
        @Volatile var there: S? = null
        @Volatile var binder: IBinder? = null
        override fun onServiceConnected(name: ComponentName, service: IBinder) {
            binder = service
            there = open(service)
            ready.countDown()
        }
        override fun onServiceDisconnected(name: ComponentName) {
            there = null
        }
        override fun onNullBinding(name: ComponentName) = ready.countDown()
    }

    protected abstract fun open(binder: IBinder): S
    protected abstract fun pidOf(there: S): Int

    private val main = Handler(Looper.getMainLooper())
    private val lock = ReentrantLock()
    @Volatile private var link: Link<S>? = null
    @Volatile private var pid = 0
    private val idle = Runnable { Thread(::stop, "sotto-rest").start() }

    /** The process running the model, or 0. */
    val process get() = pid

    /** Is that process really there? */
    protected val alive get() = link?.let { it.there != null && it.binder?.pingBinder() == true } == true

    private fun connect(): S {
        // Android starts the process again by itself when it has crashed, so ask each time which one it is.
        link?.let { l -> l.there?.takeIf { l.binder?.pingBinder() == true }?.let { pid = pidOf(it); return it } }
        disconnect()
        val new = Link(::open)
        val bound = context.bindService(Intent(context, service), new, Context.BIND_AUTO_CREATE or Context.BIND_IMPORTANT)
        link = new
        if (!bound || !new.ready.await(20, TimeUnit.SECONDS)) throw RemoteException()
        val there = new.there ?: throw RemoteException()
        pid = pidOf(there)
        return there
    }

    private fun disconnect() {
        link?.let(context::unbindService)
        if (pid != 0) Process.killProcess(pid)
        link = null
        pid = 0
    }

    /** Give the memory back. */
    fun stop() = lock.withLock { disconnect() }

    /** Give the memory back unless it is being used at this moment. */
    fun rest() {
        main.removeCallbacks(idle)
        main.post(idle)
    }

    /** It didn't answer in time. */
    protected class Late : Exception()

    /**
     * Waits [queueMs] for an earlier question to be answered, and [patienceMs] for this one before it ends the process:
     * both end in [Late]. Tries again after a crash, [tries] times in all, and then throws [RemoteException].
     */
    protected fun <T> ask(patienceMs: Long, tries: Int, queueMs: Long = Long.MAX_VALUE, job: (S) -> T): T {
        if (!lock.tryLock(queueMs, TimeUnit.MILLISECONDS)) throw Late()
        main.removeCallbacks(idle)
        try {
            for (attempt in 1..tries) {
                var late = false
                try {
                    val there = connect()
                    val running = pid
                    val giveUp = Runnable {
                        late = true
                        Process.killProcess(running)
                    }
                    main.postDelayed(giveUp, patienceMs)
                    try {
                        return job(there)
                    } finally {
                        main.removeCallbacks(giveUp)
                    }
                } catch (e: RemoteException) { // it crashed, or the phone needed the memory
                    disconnect()
                    if (late) throw Late()
                }
            }
            throw RemoteException()
        } finally {
            main.postDelayed(idle, idleMs)
            lock.unlock()
        }
    }
}
