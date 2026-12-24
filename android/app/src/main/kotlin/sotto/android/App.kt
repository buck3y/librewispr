package sotto.android

import android.app.ActivityManager
import android.app.Application
import android.content.Context
import android.database.sqlite.SQLiteException
import android.icu.text.IDNA
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import sotto.core.ModelStore
import sotto.core.Models
import sotto.core.sync.networkName
import java.io.File
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit

/** What the keyboard and the app's own screens share. */
class App : Application() {
    val prefs by lazy { Prefs(this) }
    val database by lazy { Database(this) }
    val store by lazy { PhoneStore(database, File(noBackupFilesDir, "sound")) { devices.nudge() } }
    val devices by lazy { Devices(this) }
    val models by lazy { ModelStore(File(noBackupFilesDir, "models")) }
    val recognizer by lazy { Recognizer(this, models) }
    val writer by lazy { Writer(this, models) }
    val dictation by lazy { Dictation(this) }
    val downloads by lazy { Downloads(this) }
    val updates by lazy { Updates(this) }

    /** For the database and files, one thing at a time. When the phone is full, something isn't kept, and that's no reason to take the keyboard away. */
    val background: ExecutorService = object : ThreadPoolExecutor(1, 1, 0, TimeUnit.SECONDS, LinkedBlockingQueue(), { Thread(it, "sotto-files") }) {
        override fun execute(job: Runnable) = super.execute {
            try {
                job.run()
            } catch (e: SQLiteException) {
                Log.w("sotto", "Not kept: ${e.javaClass.simpleName}") // never what
            }
        }
    }

    /** A list of words that another app shared with us, until the Dictionary page has taken it. Android can restart the page at any time. */
    var shared by mutableStateOf("")

    override fun onCreate() {
        super.onCreate()
        if (getProcessName() != packageName) return // the speech process needs none of this
        networkName = { name ->
            val info = IDNA.Info()
            NAMES.nameToASCII(name, StringBuilder(), info).toString().takeUnless { info.hasErrors() }
        }
        background.execute {
            store.recover("${getString(R.string.app_name)} stopped while you were talking", keep = prefs.history)
            store.prune(prefs.keepDays)
        }
    }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level < TRIM_MEMORY_BACKGROUND || getProcessName() != packageName) return
        writer.rest()
        recognizer.rest()
    }

    private val memory by lazy { ActivityManager.MemoryInfo().also { getSystemService(ActivityManager::class.java).getMemoryInfo(it) }.totalMem }
    val recommended by lazy { Models.recommended(Locale.getDefault().language, memory, Runtime.getRuntime().availableProcessors()) }

    /** Is there room for the clean-up model? */
    val canWrite get() = memory >= Writer.smallest

    /** The model to listen with, or null when there is none yet. */
    fun model() = Models[prefs.model]?.takeIf(models::installed) ?: Models.all.firstOrNull(models::installed)
}

private val NAMES = IDNA.getUTS46Instance(IDNA.NONTRANSITIONAL_TO_ASCII or IDNA.CHECK_BIDI or IDNA.CHECK_CONTEXTJ)

val Context.app get() = applicationContext as App
val Context.appName get() = getString(R.string.app_name)
