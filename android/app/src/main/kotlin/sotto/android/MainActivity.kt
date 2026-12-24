package sotto.android

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.inputmethod.InputMethodManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.platform.LocalConfiguration
import androidx.core.content.IntentCompat
import sotto.android.ui.Look
import sotto.android.ui.Screens
import sotto.android.ui.Themed

/** The page goes on behind the clock and the buttons for going back. */
fun ComponentActivity.bars(colours: Palette) {
    val bars = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { colours.dark }
    enableEdgeToEdge(bars, bars)
    if (Build.VERSION.SDK_INT >= 29) window.isNavigationBarContrastEnforced = false // no pale strip behind the buttons
    window.decorView.setBackgroundColor(colours.paper)
}

class MainActivity : ComponentActivity() {
    /** What the phone still has to allow. Looked at again whenever the app comes to the front. */
    class Ready(val microphone: Boolean, val enabled: Boolean, val chosen: Boolean)

    var ready by mutableStateOf(Ready(microphone = false, enabled = false, chosen = false))
        private set

    /** The user said no often enough that Android stopped asking. */
    private var refused = false
    private val ask = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        refused = !ok && !shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)
        look()
    }
    private val askToNotify = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        look()
        if (savedInstanceState == null) receive(intent)
        setContent {
            val colours = Palette.of(app.prefs.theme, LocalConfiguration.current)
            val look = remember(colours) { Look(colours, assets) }
            SideEffect { bars(colours) }
            Themed(look) { Screens(this) }
        }
    }

    override fun onResume() {
        super.onResume()
        look()
        app.updates.look()
    }

    override fun onStart() {
        super.onStart()
        app.devices.watch(true)
    }

    override fun onStop() {
        super.onStop()
        app.devices.watch(false)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receive(intent)
    }

    private fun receive(intent: Intent) {
        if (intent.action != Intent.ACTION_SEND) return
        val file = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
        if (file != null) app.background.execute { read(file) } else app.shared = intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty().take(MOST)
    }

    /** Puts a list from a file on the Dictionary page, for the user to look over. Slow: not for the main thread. */
    fun read(file: Uri) {
        val text = runCatching {
            contentResolver.openInputStream(file)!!.use { from ->
                val some = ByteArray(MOST)
                var n = 0
                while (n < some.size) n += from.read(some, n, some.size - n).takeIf { it > 0 } ?: break
                // Spreadsheets on Windows save "Unicode text" as UTF-16.
                val wide = n > 1 && (some[0] == 0xFF.toByte() && some[1] == 0xFE.toByte() || some[0] == 0xFE.toByte() && some[1] == 0xFF.toByte())
                String(some, 0, n, if (wide) Charsets.UTF_16 else Charsets.UTF_8)
            }
        }.getOrDefault("")
        runOnUiThread { app.shared = text }
    }

    fun look() {
        val imm = getSystemService(InputMethodManager::class.java)
        val now = Ready(
            microphone = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED,
            enabled = imm.enabledInputMethodList.any { it.packageName == packageName },
            chosen = Settings.Secure.getString(contentResolver, Settings.Secure.DEFAULT_INPUT_METHOD).orEmpty().startsWith("$packageName/"),
        )
        if (now.microphone != ready.microphone || now.enabled != ready.enabled || now.chosen != ready.chosen) ready = now
    }

    private companion object {
        const val MOST = 1_000_000
    }

    fun allowMicrophone() {
        if (refused) startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", packageName, null)))
        else ask.launch(Manifest.permission.RECORD_AUDIO)
    }

    fun enableKeyboard() = startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))

    fun chooseKeyboard() = getSystemService(InputMethodManager::class.java).showInputMethodPicker()

    /** A large download goes on in the background, and its progress is shown in a notification if that's allowed. */
    fun download(m: sotto.core.Model) {
        if (m.big && Build.VERSION.SDK_INT >= 33) askToNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
        app.downloads.start(m)
    }
}
