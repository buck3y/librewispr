package sotto.android

import org.json.JSONArray
import org.json.JSONException
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI

/**
 * Looks for a new version when the app is opened: at most once a day, and only when the user has turned it on. Sotto says that
 * it doesn't contact anyone by itself, so this is off by default. Nothing is sent but the question.
 */
class Updates(private val app: App) {
    class Version(val name: String, val page: String)

    /** On the main thread. */
    fun look() {
        val prefs = app.prefs
        val now = System.currentTimeMillis()
        if (!prefs.updates || now - prefs.lookedAt in 0 until DAY) return
        prefs.lookedAt = now
        Thread({
            val found = ask()?.let { newest(it, BuildConfig.VERSION_NAME) }
            prefs.newer = found?.name.orEmpty()
            prefs.newerPage = found?.page.orEmpty()
        }, "sotto-updates").start()
    }

    private fun ask(): String? {
        val c = URI("https://api.github.com/repos/${BuildConfig.REPOSITORY}/releases?per_page=30").toURL().openConnection() as HttpURLConnection
        return try {
            c.connectTimeout = 15_000
            c.readTimeout = 15_000
            c.setRequestProperty("User-Agent", "Sotto")
            c.setRequestProperty("Accept", "application/vnd.github+json")
            if (c.responseCode == 200) c.inputStream.bufferedReader().readText() else null
        } catch (e: IOException) { // tomorrow, then
            null
        } finally {
            c.disconnect()
        }
    }

    companion object {
        private const val DAY = 24 * 60 * 60_000L
        private val APK = Regex("sotto-android-(\\d+(?:\\.\\d+)*)\\.apk", RegexOption.IGNORE_CASE)

        private fun parts(version: String) = version.split(".").map { it.toIntOrNull() ?: 0 }

        private fun later(a: String, b: String): Boolean {
            val x = parts(a)
            val y = parts(b)
            for (i in 0 until maxOf(x.size, y.size)) (x.getOrElse(i) { 0 } - y.getOrElse(i) { 0 }).let { if (it != 0) return it > 0 }
            return false
        }

        /** The newest finished release with an app for Android in it, if it is newer than [mine]. The desktop app is released in the same place. */
        fun newest(releases: String, mine: String): Version? = try {
            val all = JSONArray(releases)
            var best: Version? = null
            for (i in 0 until all.length()) {
                val release = all.getJSONObject(i)
                val page = release.getString("html_url")
                if (release.optBoolean("draft") || release.optBoolean("prerelease") || !page.startsWith("https://github.com/")) continue
                val files = release.getJSONArray("assets")
                for (j in 0 until files.length()) {
                    val name = APK.matchEntire(files.getJSONObject(j).getString("name"))?.groupValues?.get(1) ?: continue
                    if (later(name, best?.name ?: mine)) best = Version(name, page)
                }
            }
            best
        } catch (e: JSONException) {
            null
        }
    }
}
