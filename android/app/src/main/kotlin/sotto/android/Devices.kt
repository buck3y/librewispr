package sotto.android

import android.Manifest
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import androidx.annotation.VisibleForTesting
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import sotto.core.sync.ComeIn
import sotto.core.sync.Device
import sotto.core.sync.JoinLink
import sotto.core.sync.Sync
import sotto.core.sync.Trouble
import sotto.core.sync.isAtHome
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.TimeUnit

/**
 * The Devices page: runs [Sync] on a thread of its own, so that nothing here ever waits for the network. After sotto/devices.py.
 *
 * It looks for news when the app or the keyboard opens, once a minute while the app is open, a few seconds after something was changed here, and once an hour
 * in the background, when Android thinks it's a good moment. Nothing keeps the phone awake.
 */
class Devices(private val app: App) {
    /** [WAITING] for the other device, [CHECK] the number, or [FINISHING]. */
    enum class Stage { NONE, WAITING, CHECK, FINISHING }

    /** All that the page sees. [busy]: something was asked for and isn't done. [last]: when it last worked, in seconds since 1970. */
    data class State(
        val on: Boolean = false, val stage: Stage = Stage.NONE, val busy: Boolean = false, val error: String = "", val notices: List<String> = emptyList(), val server: String = "", val name: String = "",
        val devices: List<Device> = emptyList(), val history: Boolean = false, val recordings: Boolean = false, val last: Long = 0, val number: String = "", val agreed: Boolean = false,
        /** Android doesn't let us reach the server, because it's in the home network. */
        val blocked: Boolean = false,
        /** The server says that this phone was removed. That is only its word, so the user decides what happens to what came from the others. */
        val removed: Boolean = false,
    )

    private val vault = KeyVault(File(app.noBackupFilesDir, "devices"))
    var state by mutableStateOf(State(on = vault.used))
        private set
    /** What this phone is called, until its owner calls it something else. */
    val ownName: String by lazy { (Settings.Global.getString(app.contentResolver, Settings.Global.DEVICE_NAME) ?: Build.MODEL).take(60) }

    private val main = Handler(Looper.getMainLooper())
    private val clock = Executors.newSingleThreadScheduledExecutor { Thread(it, "sotto-sync") }
    private var asked = 0
    private var next: Future<*>? = null
    private var visible = false

    // Only on the thread for sync.
    private var sync: Sync? = null
    private var meeting: ComeIn? = null
    private var notices = emptyList<String>()
    private var error = ""
    private var last = 0L
    private var looked = 0L
    /** How much longer to wait after trouble, in ms. */
    private var wait = 0L
    /** Something is so wrong that only the user can go on. */
    private var halted = false
    private var blocked = false
    private var removed = false

    init {
        if (state.on) schedule()
    }

    // --- on the main thread ------------------------------------------------------------------------------------------

    /** Something the user wants now. */
    private fun ask(job: () -> Unit) {
        asked++
        state = state.copy(busy = true, error = "")
        clock.execute {
            error = ""
            blocked = false
            guarded(job)
            report(done = true)
        }
    }

    /** [link]: from the QR code or pasted. Otherwise [address] and [code], as typed. */
    fun join(link: String, address: String, code: String, name: String) {
        again = { join(link, address, code, name) }
        ask { comeIn(link, address, code, name) }
    }

    private var again: () -> Unit = {}

    /** Android lets us now. */
    fun tryAgain() = if (state.on) syncNow() else again()

    private fun comeIn(link: String, address: String, code: String, name: String) {
        meeting?.no()
        meeting = null
        val s = sync()
        if (s.on) throw Trouble("This device already syncs. Stop that first")
        val to = if (link.isNotEmpty()) JoinLink.read(link) else JoinLink(address, code, "")
        meeting = reaching(to.server) { ComeIn(s, to.server, to.room, name.ifBlank { ownName }, to.key) }
        lookThere()
    }

    /** Do both screens show the same number? */
    fun answer(yes: Boolean) = ask {
        val m = meeting ?: return@ask
        if (yes) {
            m.yes()
        } else {
            m.no()
            meeting = null
        }
    }

    fun remove(device: String) = ask {
        sync().remove(device)
        round()
    }

    fun switch(group: String, on: Boolean) = ask {
        sync().switch(group, on)
        round()
    }

    fun syncNow() = ask(::round)

    fun move(address: String) = ask {
        sync().move(address)
        round()
    }

    fun noticed() = ask { notices = emptyList() }

    /** What came from the others goes from this phone. */
    fun stop() = ask {
        notices = emptyList()
        meeting?.no()
        meeting = null
        if (sync?.on == false) return@ask
        try {
            sync().leave()
        } catch (e: Trouble) {
            if (sync?.on != false) Sync.abandon(app.database, vault) // the keys couldn't even be read
            sync = null
            throw Trouble("${e.message}. Sync has stopped on this phone, but your other devices still list it. Remove it there")
        } finally {
            gone()
        }
    }

    /** This phone was removed, and the user has decided. What was said or added here stays in any case. */
    fun afterRemoval(takeAway: Boolean) = ask {
        if (!removed) return@ask // the server has changed its mind
        sync().forget(takeAway)
        gone()
    }

    /** The app or the keyboard is on the screen: what was said on the laptop should be here. Not again if that was looked at in the last [freshMs]. */
    fun open(freshMs: Long) {
        if (!state.on) return
        clock.execute { if (looked == 0L || SystemClock.elapsedRealtime() - looked > maxOf(freshMs, wait)) byItself(::round) }
    }

    /** The app is open, so what others do shows up by itself. */
    fun watch(on: Boolean) {
        visible = on
        main.removeCallbacks(minute)
        if (on) {
            open(0)
            main.postDelayed(minute, EVERY_MS)
        }
    }
    private val minute = Runnable { if (visible) watch(true) }

    /** Something was changed here. After a few seconds without more of it, it goes to the others. */
    fun nudge() {
        if (!state.on) return
        main.removeCallbacks(soon)
        main.postDelayed(soon, SOON_MS)
    }
    private val soon = Runnable { if (state.on) clock.execute { if (wait == 0L && sync?.waiting() != false) byItself(::round) } }

    // --- on the thread for sync ----------------------------------------------------------------------------------------

    private fun sync(): Sync = sync ?: try {
        Sync(app.database, vault) { if (it !in notices) notices = (notices + it).takeLast(5) }.also { sync = it }
    } catch (e: Exception) { // Android's keystore doesn't always work, or has lost its key
        throw Trouble("The keys for sync can't be read. If this doesn't go away by itself, stop sync here and join again")
    }

    /** Remembers when it was Android that didn't let us through. It only says that nobody answers. */
    private fun <T> reaching(server: String, job: () -> T): T = try {
        job()
    } catch (e: Trouble) {
        if (e.why == "offline" && !mayReachHome() && isAtHome(server)) {
            blocked = true
            throw Trouble("Android doesn't let ${app.appName} reach your home network yet", e.why)
        }
        throw e
    }

    /** Since Android 17, apps have to ask before they talk to anything in the house. */
    fun mayReachHome() = Build.VERSION.SDK_INT < 37 || app.checkSelfPermission(Manifest.permission.ACCESS_LOCAL_NETWORK) == PackageManager.PERMISSION_GRANTED

    private fun guarded(job: () -> Unit) {
        try {
            job()
        } catch (e: Trouble) {
            wait = (wait * 2).coerceIn(EVERY_MS, AT_MOST_MS)
            if (e.why == "signed out") { // one of the user's own devices has said so, and signed it
                sync?.forget()
                gone()
                notices = notices + "This phone was removed from your devices by another one: what came from them is gone, and what you said or added here stays."
            } else if (e.why == "removed") {
                removed = true
            } else {
                error = e.message.orEmpty()
                halted = e.why == "forged"
            }
        } catch (e: Exception) { // never leave the page waiting
            wait = AT_MOST_MS
            error = "Something went wrong: ${e.javaClass.simpleName}"
        }
    }

    /** Nobody asked, so it keeps quiet about anything that solves itself. */
    private fun byItself(job: () -> Unit) {
        if (halted) return
        blocked = false
        guarded(job)
        report()
    }

    private fun round() {
        val s = sync()
        if (!s.on) return
        halted = false
        looked = SystemClock.elapsedRealtime()
        try {
            reaching(s.address) { s.round() }
            last = System.currentTimeMillis() / 1000
            wait = 0
            error = ""
            removed = false
        } finally {
            for (c in s.clashes()) if (c !in notices) notices = (notices + c).takeLast(5)
            if (s.touched().isNotEmpty()) app.store.reread()
        }
    }

    private fun gone() {
        last = 0
        wait = 0
        halted = false
        removed = false
        app.store.reread()
        main.post { app.getSystemService(JobScheduler::class.java).cancel(JOB) }
    }

    /** Looks what the other device says, again and again until it's done. */
    private fun lookThere() {
        val m = meeting ?: return
        try {
            m.look()
        } catch (e: Trouble) {
            meeting = null
            throw e
        }
        if (m.stage == ComeIn.Stage.DONE) {
            meeting = null
            report()
            main.post { schedule() }
            round()
        } else {
            clock.schedule({
                if (meeting === m) {
                    guarded(::lookThere)
                    report()
                }
            }, LOOK_MS, TimeUnit.MILLISECONDS)
        }
    }

    private fun report(done: Boolean = false) {
        val s = sync
        val m = meeting
        val stage = when (m?.stage) {
            null, ComeIn.Stage.DONE -> Stage.NONE
            ComeIn.Stage.WAITING -> Stage.WAITING
            ComeIn.Stage.CHECK -> Stage.CHECK
            ComeIn.Stage.FINISHING -> Stage.FINISHING
        }
        val new = State(stage = stage, error = error, notices = notices, number = if (stage == Stage.CHECK) m!!.number.chunked(3).joinToString(" ") else "", agreed = m?.agreed == true, last = last, blocked = blocked, removed = removed)
        val more = if (s == null) new.copy(on = vault.used) else if (s.on) new.copy(on = true, server = s.address, name = s.name, devices = s.devices(), history = s.has("history"), recordings = s.has("recordings")) else new
        main.post {
            if (done) asked--
            state = more.copy(busy = asked > 0)
        }
    }

    // --- in the background ------------------------------------------------------------------------------------------------

    /** Once an hour, when Android thinks it's a good moment: never while the phone sleeps deeply. */
    fun schedule(again: Boolean = false) {
        val job = JobInfo.Builder(JOB, ComponentName(app, SyncJob::class.java)).setPeriodic(HOUR_MS)
            .setRequiredNetworkType(if (app.prefs.syncOnWifi) JobInfo.NETWORK_TYPE_UNMETERED else JobInfo.NETWORK_TYPE_ANY).setRequiresBatteryNotLow(true)
            .setEstimatedNetworkBytes(100_000, 100_000).build()
        val jobs = app.getSystemService(JobScheduler::class.java)
        if (again || jobs.getPendingJob(JOB) == null) jobs.schedule(job) // not every time, or its hour would start over
    }

    internal fun fromJob(done: () -> Unit) {
        clock.execute {
            try {
                byItself(::round)
            } finally {
                done()
            }
        }
    }

    companion object {
        const val JOB = 1
        private const val HOUR_MS = 3_600_000L
        private const val EVERY_MS = 60_000L
        private const val AT_MOST_MS = 900_000L
        private const val LOOK_MS = 1200L
        @VisibleForTesting
        var SOON_MS = 3000L
    }
}

/** See [Devices.schedule]. */
class SyncJob : JobService() {
    override fun onStartJob(params: JobParameters): Boolean {
        if (!app.devices.state.on) return false
        app.devices.fromJob { jobFinished(params, false) }
        return true
    }

    override fun onStopJob(params: JobParameters) = false // the next one comes within the hour
}
