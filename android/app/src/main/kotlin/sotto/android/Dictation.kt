package sotto.android

import android.Manifest
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import sotto.core.Model
import sotto.core.clean
import sotto.core.seconds
import sotto.core.split
import java.io.File
import java.util.concurrent.Executors

/** Turns recorded sound into finished text. Slow: not for the main thread. */
class Typist(private val app: App) {
    fun hear(model: Model, pcm: ByteArray) = app.recognizer.transcribe(model, pcm)

    fun tidy(raw: String) = clean(raw, app.store.personal(), app.prefs.tidy)

    /** Try again with the sound of a dictation that failed. True if it worked this time. */
    fun retry(id: Long): Boolean {
        val entry = app.store.entry(id) ?: return false
        val pcm = app.store.sound(entry)
        val model = app.model()
        val why = when {
            pcm == null -> "The sound is gone"
            model == null -> NO_MODEL
            else -> try {
                val raw = split(pcm).map { hear(model, it) }.filter(String::isNotEmpty).joinToString(" ")
                val text = tidy(raw)
                if (text.isNotEmpty()) {
                    app.store.recovered(id, raw, text)
                    return true
                }
                NO_WORDS
            } catch (e: SpeechError) {
                e.message!!
            }
        }
        app.store.stillFailed(id, why)
        return false
    }

    companion object {
        const val NO_MODEL = "There's no speech model yet"
        const val NO_WORDS = "Couldn't make out any words"
    }
}

/** Where the text goes: the text field that has the cursor. */
interface Place {
    /** The field as it is now. Text is only put where the dictation started. */
    val field: Field

    /** Puts [text] at the cursor. Returns exactly what was put there, or null if that didn't work. */
    fun insert(text: String): String?

    /** Takes back what [insert] put there, if it is still in front of the cursor. */
    fun takeBack(inserted: String): Boolean

    /** Something changed that should be shown. */
    fun show()
    fun level(bands: FloatArray)

    /** The text is in. */
    fun done()

    /** Open the app, to allow the microphone or get a model. */
    fun openApp()
}

/** @property secret a password: never listen here. @property private the app asked for nothing to be remembered. */
data class Field(val app: String, val id: Int, val type: Int, val secret: Boolean, val private: Boolean) {
    fun same(other: Field) = app == other.app && id == other.id && type == other.type
}

/**
 * From talking to text in the field, after sotto/engine.py. Lives as long as the app, because the keyboard can be closed
 * or changed while someone is talking, and what they said must not go with it. Everything here runs on the main thread,
 * except the parts of [Session] that listen and think.
 */
class Dictation(private val app: App) {
    enum class Mode { IDLE, RECORDING, PROCESSING, NOTICE }

    /** The keyboard, while there is one. */
    var place: Place? = null

    private val typist = Typist(app)
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor { Thread(it, "sotto-session") } // one at a time, so results arrive in order

    var mode = Mode.IDLE
        private set
    var notice = ""
        private set
    /** What the notice's button does, in a word or two. Empty: no button. */
    var action = ""
        private set
    private var onAction: (() -> Unit)? = null

    /** Hands-free: talking goes on after the finger is lifted. */
    var free = false
        private set
    /** Nothing has been heard for a while. */
    var quiet = false
        private set
    val seconds get() = recorder?.seconds ?: 0.0

    private var recorder: Recorder? = null
    private var session: Session? = null
    private var pressedAt = 0L
    private val waiting = ArrayList<Session>()
    /** Finished, but its text field was gone. */
    private var undelivered: String? = null
    /** Where the text went that "Undo" would take back. */
    private var typedIn: Field? = null

    private val fade = Runnable { settle() }
    private val watch = object : Runnable {
        override fun run() {
            val rec = recorder ?: return
            val was = quiet
            quiet = rec.seconds > QUIET_S && !rec.spoke
            if (free || quiet != was) place?.show()
            if (rec.seconds > MAX_MINUTES * 60) stop() else main.postDelayed(this, 250)
        }
    }

    /** One dictation, turned into text while it is still being spoken. */
    private inner class Session(val model: Model, val field: Field, val live: File?) {
        val pcm = ArrayList<ByteArray>() // main thread
        var releasedAt = 0L
        var remark = "" // shown after the text arrives
        var keptAs = 0L // the history entry that holds the sound after a failure
        @Volatile var abandoned = false
        private val heard = ArrayList<String>() // the worker's
        private var error: String? = null

        val seconds get() = seconds(pcm.sumOf { it.size })

        fun feed(segment: ByteArray) {
            pcm += segment
            worker.execute {
                if (abandoned || error != null) return@execute
                try {
                    typist.hear(model, segment).let { if (it.isNotEmpty()) heard += it }
                } catch (e: SpeechError) {
                    error = e.message
                } catch (e: RuntimeException) { // never leave the wave going round for ever
                    error = "Something went wrong: ${e.javaClass.simpleName}"
                }
            }
        }

        fun finish(rest: ByteArray) {
            if (rest.isNotEmpty()) feed(rest)
            worker.execute {
                val raw = heard.joinToString(" ")
                val text = if (error == null && !abandoned) typist.tidy(raw) else ""
                val why = error
                main.post { arrived(this, raw, text, why) }
            }
        }
    }

    // --- what the keyboard calls --------------------------------------------------------------------------------

    /** A finger on the talk button. */
    fun press() {
        if (recorder != null) return // hands-free: lifting it will stop
        if (start()) pressedAt = SystemClock.uptimeMillis()
    }

    /** The finger is gone again. After a tap, talking goes on until [stop]. */
    fun release() {
        if (recorder == null) return
        if (free) return stop()
        if (SystemClock.uptimeMillis() - pressedAt < TAP_MS) {
            free = true
            place?.show()
        } else {
            stop()
        }
    }

    /** Tap to start, tap to stop: for screen readers and switches, where holding is hard. */
    fun toggle() {
        if (recorder != null) stop() else if (start()) {
            free = true
            place?.show()
        }
    }

    private fun start(): Boolean {
        val field = place?.field ?: return false
        if (field.secret) return false
        if (app.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            tell("${app.appName} may not use the microphone yet", "Allow") { place?.openApp() }
            return false
        }
        val model = app.model()
        if (model == null) {
            tell(Typist.NO_MODEL, "Get one") { place?.openApp() }
            return false
        }
        val keeps = app.prefs.history && !field.private
        val new = Session(model, field, if (keeps) app.store.live() else null)
        val rec = Recorder(
            new.live,
            onSegment = { segment -> main.post { new.feed(segment) } },
            onLevel = { bands -> main.post { if (session == new) place?.level(bands) } },
            onEnd = { rest, problem -> main.post { ended(new, rest, problem) } },
        )
        undelivered = null
        session = new
        recorder = rec
        free = false
        quiet = false
        set(Mode.RECORDING)
        rec.start()
        main.postDelayed(watch, 250)
        return true
    }

    /** Stop and type what was said. */
    fun stop() {
        val rec = recorder ?: return
        val done = session!!
        letGo()
        done.releasedAt = SystemClock.uptimeMillis()
        waiting += done
        set(Mode.PROCESSING)
        main.postDelayed({
            if (rec.muted) done.remark = MUTED
            rec.stop()
        }, TAIL_MS)
    }

    fun cancel() {
        val rec = recorder ?: return
        val gone = session!!
        letGo()
        gone.abandoned = true
        rec.stop()
        if (rec.seconds < 1) settle() else tell("Cancelled", "Undo") { again(gone) }
    }

    /** The keyboard was closed, or another text field was chosen: the microphone goes off at once. */
    fun leave() {
        val rec = recorder ?: return
        if (rec.seconds < 1) cancel() else stop()
    }

    /** Back in a text field: offer what couldn't be put anywhere. */
    fun arrive() {
        if (mode == Mode.NOTICE && typedIn?.same(place?.field ?: return) == false) settle() // "Undo" belongs to the other one
        val text = undelivered ?: return
        if (place?.field?.secret != false || recorder != null) return
        tell("Your last dictation is still here", "Insert") { deliver(text) }
    }

    /** The notice's button. */
    fun act() {
        val job = onAction
        settle()
        job?.invoke()
    }

    // --- what happens next ----------------------------------------------------------------------------------------

    private fun letGo() {
        recorder = null
        session = null
        free = false
        quiet = false
        main.removeCallbacks(watch)
    }

    private fun set(new: Mode, says: String = "", button: String = "", job: (() -> Unit)? = null) {
        mode = new
        notice = says
        action = button
        onAction = job
        typedIn = null
        main.removeCallbacks(fade)
        if (new == Mode.NOTICE) main.postDelayed(fade, if (button.isEmpty()) 3000 else 7000)
        place?.show()
    }

    private fun settle() = set(if (recorder != null) Mode.RECORDING else if (waiting.isNotEmpty()) Mode.PROCESSING else Mode.IDLE)

    private fun tell(what: String, button: String = "", job: (() -> Unit)? = null) {
        if (recorder == null) set(Mode.NOTICE, what, button, job) // never over the waveform
    }

    /** The microphone is off. [rest] is what came after the last cut. */
    private fun ended(s: Session, rest: ByteArray, problem: String?) {
        if (s == session) { // it stopped by itself
            letGo()
            if (s.seconds + seconds(rest.size) < 1) {
                s.live?.delete()
                return tell(problem ?: "The microphone stopped")
            }
            s.remark = "$problem. This is what it heard"
            s.releasedAt = SystemClock.uptimeMillis()
            waiting += s
            set(Mode.PROCESSING)
        }
        if (s.abandoned) {
            s.pcm += rest // for Undo
            s.live?.delete()
            return
        }
        if (s.remark == MUTED) {
            s.live?.delete()
            waiting -= s
            return tell(MUTED)
        }
        s.finish(rest)
    }

    /** Go over the same sound again: Undo after a cancel, Try again after a failure. */
    private fun again(old: Session) {
        val model = app.model() ?: return tell(Typist.NO_MODEL, "Get one") { place?.openApp() }
        val new = Session(model, place?.field?.copy(private = old.field.private) ?: old.field, null)
        new.keptAs = old.keptAs
        new.releasedAt = SystemClock.uptimeMillis()
        waiting += new
        set(if (recorder != null) Mode.RECORDING else Mode.PROCESSING)
        val pcm = old.pcm.fold(java.io.ByteArrayOutputStream()) { all, part -> all.apply { write(part) } }.toByteArray()
        val parts = split(pcm)
        parts.dropLast(1).forEach(new::feed)
        new.finish(parts.last())
    }

    private fun arrived(s: Session, raw: String, text: String, error: String?) {
        if (!waiting.remove(s)) return
        val keeps = app.prefs.history && !s.field.private
        val wordless = error == null && text.isEmpty() && s.seconds > 3 // someone talked, and it came to nothing
        if (error != null || wordless) {
            val why = error ?: Typist.NO_WORDS
            app.background.execute {
                if (keeps && s.keptAs == 0L) s.keptAs = app.store.keepFailed(s.pcm, s.live, why)
            }
            tell(if (keeps) "$why. Your words are kept" else why, "Try again") { again(s) }
            if (!keeps) main.removeCallbacks(fade) // this notice is the only way back to what was said
            return
        }
        app.background.execute {
            s.live?.delete()
            if (s.keptAs != 0L) app.store.forget(s.keptAs)
        }
        if (text.isEmpty()) return tell("Didn't catch that")
        val waited = (SystemClock.uptimeMillis() - s.releasedAt).toInt()
        val here = place?.field?.takeIf { !it.secret }
        val put = if (here != null && here.same(s.field)) place?.insert(text) else null
        if (BuildConfig.DEBUG) Log.d("sotto", "%.1f s of sound, text %d ms after release".format(s.seconds, waited)) // never what was said
        app.background.execute {
            app.store.add(raw, text, s.seconds, waited, keeps)
            if (app.prefs.learn && !s.field.private) app.store.learnUse(text)
            app.store.prune(app.prefs.keepDays)
        }
        when {
            put == null -> {
                undelivered = text
                if (here != null) tell("That text field is gone", "Insert here") { deliver(text) } else settle()
            }
            s.remark.isNotEmpty() -> tell(s.remark)
            else -> typed(put)
        }
    }

    private fun typed(inserted: String) {
        tell("Typed", "Undo") { if (place?.takeBack(inserted) != true) tell("The text has changed since") }
        typedIn = place?.field
        place?.done()
    }

    private fun deliver(text: String) {
        val put = place?.insert(text) ?: return tell("There's no text field here")
        undelivered = null
        typed(put)
    }

    private companion object {
        const val TAP_MS = 280L // shorter than this is a tap, not a hold
        const val TAIL_MS = 130L // people let go during their last syllable
        const val QUIET_S = 6 // recording this long without hearing anyone is worth a warning
        const val MAX_MINUTES = 20
        const val MUTED = "Your microphone is muted"
    }
}
