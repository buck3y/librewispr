package sotto.android

import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import sotto.android.Phone.app
import sotto.core.Models

/** The two models for strong phones. Downloads more than a gigabyte, so it only runs when asked: tools/phone.sh models. */
@RunWith(AndroidJUnit4::class)
class BigModelsTest {
    @Test fun parakeetUnified() = hears("parakeet-en")

    @Test fun ribbon() = hears("ribbon")

    private fun hears(id: String) {
        val m = Models[id]!!
        val stages = LinkedHashSet<String>()
        if (!app.models.installed(m)) app.models.download(m, { _, stage -> stages += stage })
        try {
            val from = SystemClock.uptimeMillis()
            app.recognizer.warm(m)
            val ready = SystemClock.uptimeMillis()
            val heard = app.recognizer.transcribe(m, Phone.speech)
            val done = SystemClock.uptimeMillis()
            Phone.report(
                "$id heard" to heard, "$id, s of sound" to Phone.speech.size / 32_000.0, "$id, ms to load" to ready - from, "$id, ms to listen" to done - ready,
                "$id, MB of memory" to Phone.memory(app.recognizer.process),
            )
            assertTrue(heard, Regex("(?i)report.*thursday").containsMatchIn(heard))
        } finally {
            app.recognizer.stop()
            app.models.remove(m)
        }
        assertFalse(app.models.installed(m))
        assertEquals(0, app.recognizer.process)
    }
}
