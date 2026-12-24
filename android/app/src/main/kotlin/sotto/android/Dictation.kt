package sotto.android

import android.Manifest
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import androidx.annotation.VisibleForTesting
import sotto.core.Draft
import sotto.core.Finisher
import sotto.core.Model
import sotto.core.Question
import sotto.core.seconds
import sotto.core.split
import java.io.File
import java.util.concurrent.Executors

/** Turns recorded sound into finished text. Slow: not for the main thread. */
class Typist(private val app: App) {
    fun hear(model: Model, pcm: ByteArray) = app.recognizer.transcribe(model, pcm)

    private val writes get() = app.prefs.tidy && app.prefs.writer && app.writer.installed

    /** Gets the clean-up model ready while someone is talking. */
    fun warm() {
        if (writes) app.writer.warm(Question.instructions(app.store.personal()))
    }

    /** [into]: the app it is for. [budget]: how long the clean-up model may take, in ms. After that, the rules do it alone. */
    fun finisher(into: String = "", budget: () -> Long = { patience }) = Finisher(
        app.store.personal(), app.store.snippets(), app.prefs.tidy, tools = TECHNICAL.containsMatchIn(into),
        ask = if (writes) { q -> app.writer.write(q, budget()) } else null,
    )

    /** Try again with the sound of a dictation that failed. True if it worked this time. */
    fun retry(id: Long): Boolean {
        val entry = app.store.entry(id) ?: return false
        val pcm = app.store.sound(entry)
        val model = app.model()
        val why = when {
            pcm == null -> "The sound is gone"
            model == null -> NO_MODEL
            else -> try {
                val draft = Draft(finisher())
                val parts = split(pcm)
                parts.forEachIndexed { i, part -> draft.hear(hear(model, part), last = i == parts.size - 1) }
                val text = draft.text
                if (text.isNotEmpty()) {
                    app.store.recovered(id, draft.raw, text)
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
        /** Terminals, code and AI chats, by their application ID: there, "engine x" is nginx. Anywhere else it may be an engine. */
        private val TECHNICAL = Regex("termux|connectbot|juicessh|termius|openai|anthropic|claude|chatgpt|bard|gemini|copilot|perplexity|deepseek|mistral|github|gitlab|acode|\\.spck")
        /** Waiting longer than this for finished text is worse than correcting it by hand, in ms. */
        @VisibleForTesting
        var patience = 3000L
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

    /** Back to the keyboard that was there before. */
    fun goBack()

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
    /** Another keyboard opened us with its microphone key: one dictation, and back to it. */
    var visiting = false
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

    private val fade = Runnable {
        settle()
        if (mode == Mode.IDLE) bye()
    }
    private val watch = object : Runnable {
        override fun run() {
            val rec = recorder ?: return
            val was = quiet
            quiet = rec.seconds > QUIET_S && !rec.spoke
            if (free || quiet != was) place?.show()
            if (visiting && !rec.spoke && rec.seconds > SILENT_S) return cancel()
            if (visiting && app.prefs.stopAtPause && rec.spoke && rec.quietMs > PAUSE_MS) return stop()
            if (rec.seconds > MAX_MINUTES * 60) stop() else main.postDelayed(this, 250)
        }
    }

    /** One dictation, turned into text while it is still being spoken. */
    private inner class Session(val model: Model, val field: Field, val live: File?) {
        val pcm = ArrayList<ByteArray>() // main thread
        @Volatile var releasedAt = 0L
        var remark = "" // shown after the text arrives
        var keptAs = 0L // the history entry that holds the sound after a failure
        @Volatile var abandoned = false
        /** Nobody is waiting yet while they are still talking. */
        @Volatile private var ending = false
        private val draft by lazy { // the worker's
            Draft(typist.finisher(field.app) {
                if (!ending) 2 * Typist.patience
                else (releasedAt + Typist.patience + 500 - SystemClock.uptimeMillis()).coerceAtLeast(Typist.patience / 2) // the speech model has had a part of it
            })
        }
        private var error: String? = null

        val seconds get() = seconds(pcm.sumOf { it.size })

        fun feed(segment: ByteArray, last: Boolean = false) {
            pcm += segment
            worker.execute {
                if (abandoned || error != null) return@execute
                try {
                    draft.hear(typist.hear(model, segment), last)
                } catch (e: SpeechError) {
                    error = e.message
                } catch (e: RuntimeException) { // never leave the wave going round for ever
                    error = "Something went wrong: ${e.javaClass.simpleName}"
                }
            }
        }

        fun finish(rest: ByteArray) {
            ending = true
            feed(rest, last = true)
            worker.execute {
                val why = error
                val raw = if (why == null && !abandoned) draft.raw else ""
                val text = if (why == null && !abandoned) draft.text else ""
                main.post { arrived(this, raw, text, why) }
            }
        }
    }

    // --- what the keyboard calls --------------------------------------------------------------------------------

    /** Get the clean-up model ready: loading it can take longer than a sentence. */
    fun warm() = Thread({ typist.warm() }, "sotto-warm").start()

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

    /** Listen at once, for another keyboard's microphone key, and go back to it afterwards. */
    fun visit() {
        if (recorder != null) return
        visiting = true
        if (start()) {
            free = true
            place?.show()
        } else if (mode != Mode.NOTICE) {
            main.postDelayed(::bye, 2500) // a password field: time to read why nothing happens
        }
    }

    private fun bye() {
        if (!visiting) return
        visiting = false
        place?.goBack()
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
        warm() // again, in case the phone needed the memory in the meantime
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
        if (visiting) {
            settle()
            return bye()
        }
        if (rec.seconds < 1) settle() else tell("Cancelled", "Undo") { again(gone) }
    }

    /** The keyboard was closed, or another text field was chosen: the microphone goes off at once. */
    fun leave() {
        visiting = false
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
        if (visiting) bye() else place?.done()
    }

    private fun deliver(text: String) {
        val put = place?.insert(text) ?: return tell("There's no text field here")
        undelivered = null
        typed(put)
    }

    private companion object {
        const val TAP_MS = 280L // shorter than this is a tap, not a hold
        const val TAIL_MS = 130L // people let go during their last syllable
        const val PAUSE_MS = 2500 // after this much silence, a visit is over
        const val SILENT_S = 8 // and after this much, when nobody ever spoke
        const val QUIET_S = 6 // recording this long without hearing anyone is worth a warning
        const val MAX_MINUTES = 20
        const val MUTED = "Your microphone is muted"
    }
}
