package sotto.core.sync

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URI
import java.net.URLDecoder
import java.net.URLEncoder
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLException

/** Sync can't go on now. The message is for the user; [why] is for the program. */
class Trouble(message: String, val why: String = "") : Exception(message)

/** What the server's refusals mean. */
private val SAYS = mapOf(
    "removed" to "The server says that this phone was removed from your devices",
    "unknown" to "The server doesn't know this phone. If it was restored from a backup, let your other devices sync first. If that doesn't help, stop sync here and join again",
    "signature" to "The server didn't accept this phone's signature. If there's a proxy in front of it, it has to pass on the host name",
    "room" to "That code isn't valid any more. Start again on the other device",
    "busy" to "The server is busy. Sotto will try again", "slow down" to "The server asks to go slower. Sotto will try again",
    "too big" to "The server refused something as too big", "server trouble" to "The server has a problem of its own. Its log may say more",
)
internal fun busy() = Trouble(SAYS.getValue("busy"), "busy")
/** The server's word for it has nothing signed with it, so nobody may delete anything because of that. This is different: one of the user's devices has signed it. */
internal fun signedOut() = Trouble("This phone was removed from your devices by another one", "signed out")

private val ADDRESS = Regex("(https?)://(\\[[0-9a-f:.]+]|[^/:@?#\\s\\[\\]]+)(?::([0-9]{1,5}))?(/[^?#\\s]*)?", RegexOption.IGNORE_CASE)

/**
 * A server's name with other letters than a to z, as it goes over the network: its xn-- form, or null if it isn't a name. It has to be IDNA 2008, where "ß" isn't "ss": with
 * the older way that Java has, the phone would talk to another server than the desktop. Android has ICU for that, so the app sets this when it starts.
 */
@Volatile var networkName: (String) -> String? = { null }

/** https://host[:port][/path], or http:// for a server in this house or in a private network. */
fun checkAddress(typed: String): String {
    val t = typed.trim()
    val m = ADDRESS.matchEntire(if ("://" in t) t else "https://$t")
    val port = m?.groupValues?.get(3).orEmpty()
    // The name as it goes over the network, because that is what the server compares when somebody logs in.
    val host = m?.groupValues?.get(2)?.let { if (it.all { c -> c.code < 128 }) it else networkName(it.lowercase()) } // in small letters, because older versions of ICU make "ss" of a capital ẞ
    if (m == null || host.isNullOrEmpty() || port.isNotEmpty() && port.toInt() !in 1..65535) throw Trouble("That doesn't look like the address of a server")
    val scheme = m.groupValues[1].lowercase()
    if (scheme == "http" && !private(host.lowercase().removeSurrounding("[", "]"))) throw Trouble("Use an address that starts with https:// so that others on the network can't watch or interfere")
    return "$scheme://$host${if (port.isEmpty()) "" else ":$port"}${m.groupValues[4].trimEnd('/')}"
}

private fun private(host: String): Boolean {
    if (host == "localhost" || host.endsWith(".localhost") || host.endsWith(".local")) return true
    if (!Regex("[0-9]{1,3}(\\.[0-9]{1,3}){3}|[0-9a-f:.]*:[0-9a-f:.]*").matches(host)) return false // a name: nobody is asked what it stands for
    return try {
        private(InetAddress.getByName(host))
    } catch (e: IOException) {
        false
    }
}

/** Is this server in the house, or in a private network? Asks what its name stands for, so it may take a while. */
fun isAtHome(address: String): Boolean {
    val host = hostOf(address)
    return private(host) || try {
        InetAddress.getAllByName(host).any(::private)
    } catch (e: IOException) {
        false
    }
}

private fun private(ip: InetAddress): Boolean {
    val b = ip.address
    return ip.isLoopbackAddress || ip.isSiteLocalAddress && b.size == 4 || ip.isLinkLocalAddress || b.size == 16 && b[0].toInt() and 0xfe == 0xfc ||
        b.size == 4 && b[0].toInt() == 100 && b[1].toInt() and 0xc0 == 64 // the last one is Tailscale's
}

/** What is signed when logging in: as the server hears it from the Host header, without the port. */
fun hostOf(address: String): String = URI(address).host.lowercase().removeSurrounding("[", "]")

/** What a link or a QR code from the other device says. */
class JoinLink(val server: String, val room: String, val key: String) {
    companion object {
        /** sotto:join?server=…&room=…&key=… */
        fun read(link: String): JoinLink {
            val t = link.trim()
            if (t.startsWith("sotto:setup?")) throw Trouble("That link is an invitation for a new account. Set it up on a computer, and then join it here")
            if (!t.startsWith("sotto:join?")) throw Trouble("That isn't a link from Sotto")
            val q = t.substringAfter('?').split('&').associate { URLDecoder.decode(it.substringBefore('='), "UTF-8") to runCatching { URLDecoder.decode(it.substringAfter('=', ""), "UTF-8") }.getOrDefault("") }
            if (q["server"].isNullOrEmpty() || q["room"].isNullOrEmpty()) throw Trouble("Part of the link is missing. Copy all of it")
            return JoinLink(checkAddress(q.getValue("server")), q.getValue("room"), q["key"].orEmpty())
        }
    }
}

/** The network side. Whatever comes back is checked: nothing here trusts the server to behave. [slowMs]: for one request, however slowly the answer trickles in. */
internal class Server(val address: String, private val slowMs: Long = 60_000) {
    @Volatile var token = ""
    private val host = hostOf(address)

    fun call(method: String, path: String, body: Map<String, Any?>? = null, vararg query: Pair<String, Any>): Map<String, Any?> {
        // The list of everything that a page of the register is about may be long. The server takes as much.
        val (most, limit) = if (path == "/v1/inventory" || path == "/v1/pages" && method == "POST") 40_000_000 to 5 * slowMs else 12_000_000 to slowMs
        val url = URI(address + path + if (query.isEmpty()) "" else query.joinToString("&", "?") { (k, v) -> "$k=${URLEncoder.encode(v.toString(), "UTF-8")}" }).toURL()
        val c = url.openConnection() as HttpURLConnection
        var late = false
        // A server that sends one byte now and then never runs into an ordinary time limit.
        val end = CLOCK.schedule({
            late = true
            c.disconnect()
        }, limit, TimeUnit.MILLISECONDS)
        val status: Int
        val raw: ByteArray
        try {
            c.requestMethod = method
            c.connectTimeout = 8000
            c.readTimeout = 20_000
            c.instanceFollowRedirects = false
            c.useCaches = false
            c.setRequestProperty("User-Agent", "Sotto")
            if (token.isNotEmpty()) c.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                val out = Json.bytes(body)
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
                c.setFixedLengthStreamingMode(out.size) // and Java doesn't send it twice by itself
                c.outputStream.use { it.write(out) }
            }
            status = c.responseCode
            raw = (if (status < 400) c.inputStream else c.errorStream)?.use { from ->
                val all = ByteArrayOutputStream()
                val some = ByteArray(65536)
                while (true) {
                    val n = from.read(some)
                    if (n < 0) break
                    all.write(some, 0, n)
                    if (all.size() > most) throw Trouble("The server's answer was far too long or slow", "offline")
                }
                all.toByteArray()
            } ?: ByteArray(0)
        } catch (e: SSLException) {
            throw Trouble("The connection to the server isn't secure, or its certificate isn't valid", "offline")
        } catch (e: IOException) {
            throw Trouble(if (late) "The server's answer was far too long or slow" else "Can't reach the server", "offline")
        } catch (e: RuntimeException) { // what Java makes of an answer that isn't HTTP
            throw Trouble("Can't talk to the server: ${e.javaClass.simpleName}", "offline")
        } finally {
            end.cancel(false)
            if (late) c.disconnect()
        }
        val data = try {
            Json.readObject(raw)
        } catch (e: Broken) {
            throw Trouble(if (status in setOf(200, 404, 405)) "There's something at that address, but it isn't a Sotto sync server" else "The server isn't answering properly", "offline")
        }
        if (status == 200) return data
        val why = data["error"] as? String ?: ""
        if (why == "full") throw Trouble("There's no room left for you on the server. Its limit is ${data["mb"] as? Long ?: "?"} MB for each account", why)
        throw Trouble(SAYS[why] ?: "The server didn't understand. One of the two may need an update", why)
    }

    /** Returns the account. */
    fun logIn(me: Keys): ByteArray {
        token = ""
        val challenge = unb64(call("POST", "/v1/challenge", emptyMap())["challenge"], 32)
        val got = call("POST", "/v1/login", mapOf("device" to me.id, "challenge" to b64(challenge), "sig" to b64(loginProof(me, challenge, host))))
        val account = unb64(got["account"], 16)
        token = got.text("token").takeIf { t -> t.isNotEmpty() && t.length < 1000 && t.all { it in '!'..'~' } } ?: throw Broken("no token")
        return account
    }

    private companion object {
        val CLOCK = Executors.newSingleThreadScheduledExecutor { Thread(it, "sotto-sync-clock").apply { isDaemon = true } }
    }
}
