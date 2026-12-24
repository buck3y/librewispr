package sotto.android

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlin.reflect.KProperty

/** Settings. Screens that read one are redrawn when it changes. */
class Prefs(context: Context) {
    private val file = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    private inner class Kept<T : Any>(private val key: String, default: T) {
        @Suppress("UNCHECKED_CAST")
        private var now by mutableStateOf(file.all[key] as? T ?: default)
        operator fun getValue(of: Any?, property: KProperty<*>): T = now
        operator fun setValue(of: Any?, property: KProperty<*>, value: T) {
            now = value
            file.edit().apply {
                when (value) {
                    is Boolean -> putBoolean(key, value)
                    is Int -> putInt(key, value)
                    is Long -> putLong(key, value)
                    else -> putString(key, value.toString())
                }
            }.apply()
        }
    }

    var model by Kept("model", "")
    var history by Kept("history", true)
    /** Delete history after this many days. 0: keep it. */
    var keepDays by Kept("keep_days", 0)
    /** Drop "um" and repeated words. */
    var tidy by Kept("tidy", true)
    /** Let the clean-up model finish the text, when it is there. */
    var writer by Kept("writer", true)
    /** Pick up words from dictations. */
    var learn by Kept("learn", true)
    var vibrate by Kept("vibrate", true)
    /** Return to the other keyboard once the text is in. */
    var goBack by Kept("go_back", false)
    /** Opened by another keyboard's microphone key: stop by itself after a pause. */
    var stopAtPause by Kept("stop_at_pause", true)
    /** system, light or dark */
    var theme by Kept("theme", "system")
    var setUp by Kept("set_up", false)
    /** In the background, sync only where data costs nothing. */
    var syncOnWifi by Kept("sync_on_wifi", true)
    /** Look for a new version once a day. */
    var updates by Kept("updates", false)
    var lookedAt by Kept("looked_at", 0L)
    var newer by Kept("newer", "")
    var newerPage by Kept("newer_page", "")
}
