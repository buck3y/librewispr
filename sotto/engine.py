"""The dictation state machine: hotkey -> microphone -> transcript -> clean text -> paste."""
from __future__ import annotations

import os
import queue
import shlex
import subprocess
import sys
import tempfile
import threading
import time

from PySide6.QtCore import Property, QMimeData, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from . import audio, sounds, text
from .client import Client, ServerError
from .config import Config
from .store import Store
from .x11 import HOTKEYS, Desktop, KeyWatcher

TAP_S = 0.28          # shorter than this is a tap, not a hold
DOUBLE_TAP_MS = 380   # wait this long for the second tap
SHOW_AFTER_MS = 140   # don't flash the pill when the key is merely tapped
TAIL_MS = 130         # people let go during their last syllable
MAX_MINUTES = 20
BLOCK_WORDS = 30      # long dictations are cleaned up in blocks while the speaker is still talking


_T0 = time.monotonic()


def log(*what) -> None:
    """SOTTO_DEBUG=1 prints state changes. Never text, titles or keys."""
    if os.environ.get("SOTTO_DEBUG"):
        print(f"{time.monotonic() - _T0:8.3f}", *what, file=sys.stderr, flush=True)


class Session(threading.Thread):
    """Transcribes and cleans one dictation, starting while it is still being spoken."""

    def __init__(self, client: Client, target: dict | None, words: list[dict], snippets: list[dict], done):
        super().__init__(name="sotto-session", daemon=True)
        cfg = client.config
        self.client, self.done = client, done
        self.entries, self.snippets = words, snippets
        self.target = target or {}
        self.category = text.categorize(self.target.get("class", ""), self.target.get("title", ""))
        self.style = cfg["styles"].get(self.category, "formal")
        self.use_llm = bool(cfg["cleanup"] and cfg["llm_model"])
        self.offline = cfg["offline_command"]
        self.pcm: list[bytes] = []
        self.seconds = 0.0
        self.released = 0.0
        self.abandoned = self.unreachable = False
        self._q: queue.Queue = queue.Queue()

    def feed(self, pcm: bytes) -> None:
        self.pcm.append(pcm)
        self._q.put((pcm, False))

    def finish(self, pcm: bytes, released: float) -> None:
        self.pcm.append(pcm)
        self.seconds = sum(map(len, self.pcm)) / (audio.RATE * 2)
        self.released = released
        self._q.put((pcm, True))

    def abandon(self) -> None:
        self.abandoned = True
        self._q.put((b"", True))

    def _transcribe(self, pcm: bytes) -> str:
        if not (self.unreachable and self.offline):  # already known to be away: don't wait for timeouts
            try:
                return self.client.transcribe(pcm)
            except ServerError:
                if not self.offline:
                    raise
        if len(pcm) < 8000:
            return ""
        # Away from the server: a small model on this machine, via a RAM-backed file.
        with tempfile.NamedTemporaryFile(suffix=".wav", dir=os.environ.get("XDG_RUNTIME_DIR")) as f:
            f.write(audio.wav_bytes(pcm))
            f.flush()
            cmd = [os.path.expanduser(a).replace("{wav}", f.name) for a in shlex.split(self.offline)]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            except (OSError, subprocess.TimeoutExpired):
                raise ServerError("Can't reach the speech server") from None
        if r.returncode:
            raise ServerError("Can't reach the speech server")
        self.use_llm = False
        return " ".join(r.stdout.split())

    def _clean(self, raw: str, before: str) -> tuple[str, bool]:
        fixed = text.apply_dictionary(raw, self.entries)
        clean = None
        if self.use_llm and self.client.llm_ready:
            clean = (self.client.polish(fixed, self.category, self.style, [e["word"] for e in self.entries], before)
                     if text.needs_llm(fixed, self.style) else fixed)
        polished = clean is not None
        clean = text.apply_dictionary(clean if polished else text.quick_clean(fixed), self.entries)
        return text.expand_snippets(clean, self.snippets), polished

    def run(self) -> None:
        blocks: list[tuple[str, str, bool]] = []  # raw, clean, polished
        pending = ""
        try:
            self.unreachable = self.client.check().get("unreachable", False)
            last = False
            while not last:
                pcm, last = self._q.get()
                if self.abandoned:
                    return
                heard = self._transcribe(pcm)
                if heard and not pending and blocks and text.depends_on_previous(heard):
                    pending = blocks.pop()[0]  # "scratch that..." or "third, ...": redo them together
                pending = f"{pending} {heard}".strip()
                if pending and (last or len(pending.split()) >= BLOCK_WORDS):
                    blocks.append((pending, *self._clean(pending, " ".join(b[1] for b in blocks))))
                    pending = ""
            log("session: blocks", len(blocks))
            self.done(self, {"raw": " ".join(b[0] for b in blocks), "text": text.join(b[1] for b in blocks),
                             "polished": all(b[2] for b in blocks)})
        except ServerError as e:
            self.done(self, {"error": str(e)})
        except Exception as e:  # never leave the pill spinning
            self.done(self, {"error": f"Something went wrong: {type(e).__name__}"})


class ClipboardText(QMimeData):
    """Remembers when apps asked what is on the clipboard, and when one actually fetched the text."""

    def __init__(self, value: str):
        super().__init__()
        self.asked = self.served = 0.0
        self.setText(value)
        self.setData("x-kde-passwordManagerHint", b"secret")  # clipboard managers skip this entry

    def formats(self):
        self.asked = time.monotonic()
        return super().formats()

    def retrieveData(self, mime, type_):
        self.served = time.monotonic()
        return super().retrieveData(mime, type_)


class Engine(QObject):
    changed = Signal()
    bandsChanged = Signal()
    delivered = Signal()
    raisePill = Signal()
    _key = Signal(str, float)
    _done = Signal(object, dict)
    _level = Signal(list)
    _micError = Signal(str)

    def __init__(self, config: Config, store: Store, client: Client):
        super().__init__()
        self.config, self.store, self.client = config, store, client
        self.desktop = Desktop()
        self._state = "idle"  # idle | recording | processing | notice
        self._armed = False   # microphone on, pill not shown yet
        self._free = False
        self._notice = self._action = ""
        self._bands = [0.0] * audio.BANDS
        self.recorder: audio.Recorder | None = None
        self.session: Session | None = None
        self.last: Session | None = None  # kept in memory for Undo / Retry
        self.pending: list[Session] = []
        self.outbox: list[tuple[Session, dict]] = []
        self._pressed_at = self._started = 0.0
        self._caret: tuple | None = None  # (window class, time) of our last paste, while untouched
        self._saved: QMimeData | None = None
        self._ours: ClipboardText | None = None
        self._pasting = False

        self._show = self._timer(SHOW_AFTER_MS, self._reveal)
        self._tap = self._timer(DOUBLE_TAP_MS, lambda: self.cancel(silent=True))
        self._clear = self._timer(3500, self._dismiss)
        self._watch = self._timer(500, self._watchdog, single=False)
        self._key.connect(self._on_key)
        self._done.connect(self._on_done)
        self._level.connect(self._on_level)
        self._micError.connect(self._on_mic_error)
        self.keys = KeyWatcher(config["hotkey"], self._key.emit)
        self.keys.start()

    def _timer(self, ms, fn, single=True) -> QTimer:
        t = QTimer(self, interval=ms, singleShot=single)
        t.timeout.connect(fn)
        return t

    # --- what the UI sees ---------------------------------------------------------------------------
    state = Property(str, lambda s: s._state, notify=changed)
    free = Property(bool, lambda s: s._free, notify=changed)
    notice = Property(str, lambda s: s._notice, notify=changed)
    action = Property(str, lambda s: s._action, notify=changed)
    hotkeyLabel = Property(str, lambda s: HOTKEYS.get(s.config["hotkey"], s.config["hotkey"]), notify=changed)
    idlePill = Property(bool, lambda s: s.config["idle_pill"], notify=changed)
    bands = Property(list, lambda s: s._bands, notify=bandsChanged)

    def _set(self, state: str, notice: str = "", action: str = "") -> None:
        self._state, self._notice, self._action = state, notice, action
        log("state", state, notice)
        self._clear.stop()
        if state == "notice":
            self._clear.setInterval(6000 if action else 2600)
            self._clear.start()
        if state != "idle":
            self.raisePill.emit()
        self.changed.emit()

    def _dismiss(self) -> None:
        self._set("processing" if self.pending else "idle")

    def _on_level(self, bands: list) -> None:
        self._bands = bands
        self.bandsChanged.emit()

    # --- keys -----------------------------------------------------------------------------------------
    def _on_key(self, what: str, at: float) -> None:
        active = self.recorder is not None
        log("key", what, "recording" if active else "")
        if what == "down":
            if not active:
                self._pressed_at = at
                self._start(free=False)
            elif self._tap.isActive():  # second tap
                self._tap.stop()
                self._free = True
                self._reveal()
            elif self._free:
                self.stop()
        elif what == "up":
            if active and not self._free and not self._tap.isActive():
                if at - self._pressed_at < TAP_S:
                    self._show.stop()
                    self._tap.start()
                else:
                    self.stop()
        elif what == "escape":
            self.cancel()
        else:
            self._caret = None
            # Hotkey plus another key is an ordinary shortcut, not dictation.
            if what == "other" and active and not self._free and self.config["hotkey"].endswith("_R"):
                self.cancel(silent=True)

    def _watchdog(self) -> None:
        if not self.recorder:
            return
        if time.monotonic() - self._started > MAX_MINUTES * 60:
            self.stop()
        elif not self._free and not self._tap.isActive() and not self.desktop.key_down(self.config["hotkey"]):
            self.stop()  # the release was missed

    # --- recording --------------------------------------------------------------------------------------
    def _new_session(self, target: dict | None) -> Session:
        return Session(self.client, target, self.store.words(), self.store.snippets(), self._done.emit)

    def _start(self, free: bool) -> None:
        self._free = free
        self._started = time.monotonic()
        session = self._new_session(self.desktop.focused())
        try:
            rec = audio.Recorder(audio.record_command(self.config["mic"], self.config["mic_command"]),
                                 session.feed, self._level.emit, self._micError.emit)
            rec.start()
        except (OSError, RuntimeError) as e:
            self._set("notice", str(e) if isinstance(e, RuntimeError) else "Can't open the microphone")
            return
        self.recorder, self.session, self.last = rec, session, None
        session.start()
        self._watch.start()
        if free:
            self._reveal()
        else:
            self._show.start()

    def _reveal(self) -> None:
        if self.recorder and self._state != "recording":
            self._on_level([0.0] * audio.BANDS)
            self._set("recording")
            self.keys.capture_escape(True)
            if self.config["sounds"]:
                sounds.play("start")
        else:
            self.changed.emit()

    def _end_recording(self) -> tuple[audio.Recorder, Session]:
        rec, session = self.recorder, self.session
        self.recorder = self.session = None
        self._free = False
        for t in (self._show, self._tap, self._watch):
            t.stop()
        self.keys.capture_escape(False)
        return rec, session

    @Slot()
    def toggle(self) -> None:
        """The pill was clicked, or `sotto toggle` was run."""
        self.stop() if self.recorder else self._start(free=True)

    @Slot()
    def stop(self) -> None:
        if not self.recorder:
            return
        released = time.monotonic()
        rec, session = self._end_recording()
        self.pending.append(session)
        self._set("processing")
        if self.config["sounds"]:
            sounds.play("stop")

        def finish():
            tail = rec.stop()
            if rec.muted:
                session.abandon()
                self._done.emit(session, {"error": "Your microphone is muted", "final": True})
            else:
                session.finish(tail, released)
        QTimer.singleShot(TAIL_MS, lambda: threading.Thread(target=finish, daemon=True).start())

    @Slot()
    def cancel(self, silent: bool = False) -> None:
        if not self.recorder:
            return
        rec, session = self._end_recording()
        session.abandon()
        seconds = rec.seconds

        def finish():
            session.pcm.append(rec.stop())
        threading.Thread(target=finish, daemon=True).start()
        if silent or seconds < 1:
            self._dismiss()
        else:
            self.last = session
            self._set("notice", "Cancelled", "Undo")
        self._flush()

    @Slot()
    def act(self) -> None:
        """The notice's button: Undo a cancel, or Retry after a failure. Both reprocess the audio."""
        old, self.last = self.last, None
        if not old:
            return self._dismiss()
        session = self._new_session(old.target)
        self.pending.append(session)
        session.start()
        session.finish(b"".join(old.pcm), time.monotonic())
        self._set("processing")

    def _on_mic_error(self, message: str) -> None:
        if self.recorder:
            _, session = self._end_recording()
            session.abandon()
            self._set("notice", message)

    # --- results ------------------------------------------------------------------------------------------
    def _on_done(self, session: Session, result: dict) -> None:
        if session not in self.pending:
            return
        self.pending.remove(session)
        self.outbox.append((session, result))
        self._flush()

    def _flush(self) -> None:
        # Don't paste into the middle of the next dictation while its key is held down.
        if self.recorder and not self._free:
            return
        while self.outbox and not self._pasting:  # one paste at a time: they share the clipboard
            self._deliver(*self.outbox.pop(0))

    def _deliver(self, session: Session, result: dict) -> None:
        def show(state, *a):
            if not self.recorder:
                self._set("processing" if state == "idle" and self.pending else state, *a)

        if "error" in result:
            if not result.get("final"):
                self.last = session
            return show("notice", result["error"], "" if result.get("final") else "Retry")
        out = result["text"]
        if not out.strip():
            return show("notice", "Didn't catch that")
        target = self.desktop.focused()
        latency = round((time.monotonic() - session.released) * 1000)
        self.store.add(result["raw"], out, (target or {}).get("class", ""), session.seconds, latency,
                       result["polished"], self.config["history"])
        self.delivered.emit()
        if target is None:
            QGuiApplication.clipboard().setText(out)
            return show("notice", "No text box in focus. Copied instead")
        if self._caret and self._caret[0] == target["class"] and time.monotonic() - self._caret[1] < 120:
            out = " " + out
        self._paste(out, target)
        show("idle")

    def _paste(self, out: str, target: dict, waited: int = 0) -> None:
        self._pasting = True
        if self.desktop.modifiers_down() and waited < 800:
            QTimer.singleShot(15, lambda: self._paste(out, target, waited + 15))
            return
        log("paste: start", "terminal" if target.get("terminal") else "")
        board = QGuiApplication.clipboard()
        if self._ours is None:  # otherwise a previous paste still holds the user's real clipboard
            self._saved = QMimeData()
            current = board.mimeData()
            for f in (current.formats() if current else []):
                self._saved.setData(f, current.data(f))
        self._ours = mine = ClipboardText(out)
        board.setMimeData(mine)
        self._send_keys(mine, target, time.monotonic())

    def _send_keys(self, mine: ClipboardText, target: dict, since: float) -> None:
        # GTK apps ask what a new clipboard holds as soon as it changes. Until they have the answer they
        # believe it is empty, and Ghostty then passes Ctrl+Shift+V to the program instead of pasting.
        # So let those questions come in and be answered before pressing the keys.
        now = time.monotonic()
        if now - max(since, mine.asked) < 0.05 and now - since < 0.25:
            QTimer.singleShot(10, lambda: self._send_keys(mine, target, since))
            return
        self.keys.ignore_for(0.25)
        self.desktop.paste(target)
        log("paste: keys sent")
        now = time.monotonic()
        self._caret = (target["class"], now)
        self._restore(mine, now)

    def _restore(self, mine: ClipboardText, since: float) -> None:
        def step():
            if self._ours is not mine:
                return  # a newer paste took over
            board = QGuiApplication.clipboard()
            now = time.monotonic()
            if self._pasting and (mine.served > since or now - since > 0.4):
                self._pasting = False
                if self.outbox:
                    return self._flush() if not self.recorder or self._free else QTimer.singleShot(60, step)
            if not board.ownsClipboard():
                self._ours = self._saved = None  # the user copied something meanwhile
                return
            if (mine.served and now - mine.served > 0.3 and now - since > 0.4) or now - since > 2:
                log("clipboard: restoring, was read:", bool(mine.served))
                saved, self._ours, self._saved = self._saved, None, None
                board.setMimeData(saved) if saved.formats() else board.clear()
            else:
                QTimer.singleShot(60, step)
        QTimer.singleShot(60, step)

    def apply_config(self) -> None:
        self.keys.set_hotkey(self.config["hotkey"])
        self.changed.emit()

    def shutdown(self) -> None:
        if self.recorder:
            self.recorder.stop()
        self.keys.stop()
