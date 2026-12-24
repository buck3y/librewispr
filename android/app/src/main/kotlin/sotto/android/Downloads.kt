package sotto.android

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import androidx.compose.runtime.mutableStateMapOf
import sotto.core.DownloadError
import sotto.core.Model
import sotto.core.Models
import sotto.core.Stopped
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/** Speech models on their way here. Screens that show [jobs] are redrawn as they move. */
class Downloads(private val app: App) {
    class Job(val progress: Float, val stage: String, val error: String = "")

    val jobs = mutableStateMapOf<String, Job>()
    private val stopped: MutableSet<String> = ConcurrentHashMap.newKeySet()

    fun start(m: Model) {
        if (jobs[m.id]?.error?.isEmpty() == true) return
        stopped -= m.id
        jobs[m.id] = Job(0f, "Starting")
        app.startForegroundService(Intent(app, DownloadService::class.java).putExtra(DownloadService.MODEL, m.id))
    }

    /** What has arrived is kept, so that [start] can carry on. */
    fun pause(m: Model) {
        stopped += m.id
        jobs -= m.id
    }

    fun pauseAll(why: String) = jobs.keys.toList().forEach {
        stopped += it
        jobs[it] = Job(0f, "", why)
    }

    /** On a worker thread. */
    fun run(m: Model, tell: (Job) -> Unit) {
        var shown = 0L
        fun show(job: Job, always: Boolean = false) {
            val now = System.nanoTime() / 1_000_000
            if (m.id in stopped || !always && now - shown < 200) return
            shown = now
            jobs[m.id] = job
            tell(job)
        }
        try {
            if (m.id in stopped) return
            app.models.download(m, { p, stage -> show(Job(p.toFloat(), stage)) }, { m.id in stopped })
            if (m == Models.writer) app.prefs.writer = true else app.prefs.model = m.id
            (if (m == Models.writer) app.writer else app.recognizer).stop() // it may still have an older copy open
            jobs -= m.id
        } catch (e: DownloadError) {
            show(Job(0f, "", e.message!!), always = true)
        } catch (e: Stopped) {
            // The one who stopped it has seen to the rest.
        }
    }
}

/** Keeps a download going while the app is in the background. Runs only during a download that was asked for. */
class DownloadService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val model = intent?.getStringExtra(MODEL)?.let { Models[it] }
        val first = note(model, null)
        if (Build.VERSION.SDK_INT >= 29) startForeground(NOTE, first, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(NOTE, first)
        if (model != null) worker.execute {
            val awake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "sotto:download")
            awake.acquire(3 * 60 * 60_000L)
            try {
                app.downloads.run(model) { job -> if (job.error.isEmpty()) getSystemService(NotificationManager::class.java).notify(NOTE, note(model, job)) }
            } finally {
                awake.release()
                main.post { stopSelf(startId) } // unless another one was asked for since
            }
        }
        return START_NOT_STICKY
    }

    /** Android gives background downloads six hours a day. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        app.downloads.pauseAll("Android paused the download. Try again to carry on")
        stopSelf()
    }

    override fun onDestroy() {
        worker.shutdown()
        super.onDestroy()
    }

    private fun note(model: Model?, job: Downloads.Job?): Notification {
        val channel = NotificationChannel(CHANNEL, "Downloads", NotificationManager.IMPORTANCE_LOW)
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.notification)
            .setContentTitle(model?.label ?: appName)
            .setContentText(job?.stage ?: "Starting")
            .setProgress(100, ((job?.progress ?: 0f) * 100).toInt(), job == null)
            .setContentIntent(open)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()
    }

    companion object {
        const val MODEL = "model"
        private const val CHANNEL = "downloads"
        private const val NOTE = 1
    }
}
