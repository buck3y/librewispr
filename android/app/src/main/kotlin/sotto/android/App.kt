package sotto.android

import android.app.ActivityManager
import android.app.Application
import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import sotto.core.ModelStore
import sotto.core.Models
import java.io.File
import java.util.Locale
import java.util.concurrent.Executors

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

    /** For the database and files, one thing at a time. */
    val background = Executors.newSingleThreadExecutor { Thread(it, "sotto-files") }

    /** A list of words that another app shared with us, until the Dictionary page has taken it. Android can restart the page at any time. */
    var shared by mutableStateOf("")

    override fun onCreate() {
        super.onCreate()
        if (getProcessName() != packageName) return // the speech process needs none of this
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

val Context.app get() = applicationContext as App
val Context.appName get() = getString(R.string.app_name)
