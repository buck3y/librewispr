"""A person's own words, right from the first day: they type their name and a few words, and say them once.

A few sentences are far too little to train a speech model, and nothing here does that. What they do show is what the model makes of just these words in this voice.
That is compared with what was typed, and goes into the dictionary: the word, and what was heard in its place. From then on, learn.py puts it right."""
from __future__ import annotations

import os
import re
import subprocess
import threading

import numpy as np
from PySide6.QtCore import Property, QObject, Signal, Slot

from .audio import CHUNK, RATE
from .learn import WORD, alike, everydayness, sound
from .system import LINUX, WINDOWS, microphones

FAINT_DB = -45  # somebody who speaks up and still isn't louder than this is hard to understand
RARE = 0.4      # everydayness of a word that can always be replaced. More than that, and it may well be what was meant
MOST = 40       # words at once
_AROUND = set("a an and the um uh er so i i'm am my name names is it's that's this use also then or okay ok done".split())  # said around the words
_NOBODY = set("user admin administrator owner root guest test tester default home pc desktop laptop computer office student account live session ubuntu debian fedora mint linux windows mac".split())


# --- the name on the account ----------------------------------------------------------------------------

def own_name(full: str) -> str:
    """The name, if it looks like a person's. If not, the field is better left empty."""
    parts = full.split(",")[0].split()
    good = 0 < len(parts) <= 4 and parts[0][:1].isupper() and all(re.fullmatch(r"[^\W\d_]+(?:[-'\u2019][^\W\d_]+)*\.?", p) and p.lower() not in _NOBODY for p in parts)
    return " ".join(parts) if good and len(parts[0]) > 1 else ""


def account_name() -> str:
    try:
        if not WINDOWS:
            import pwd
            return own_name(pwd.getpwuid(os.getuid()).pw_gecos)
        import ctypes
        name, size = ctypes.create_unicode_buffer(256), ctypes.c_ulong(256)
        return own_name(name.value) if ctypes.windll.secur32.GetUserNameExW(3, name, ctypes.byref(size)) else ""  # 3: the one that is shown to people. Not every account has it
    except (ImportError, KeyError, OSError, AttributeError):
        return ""


def words_of(name: str, others: str) -> list[str]:
    """What to teach. First and last name are said alone as well, so each is a word of its own. "van der Berg" is one."""
    names: list[str] = []
    small = ""
    for part in (name.title() if name.islower() else name).split():
        if part.endswith("."):  # "Dr." and "J." aren't what anybody is called
            continue
        small = f"{small} {part}".strip()
        if not part.islower():
            names.append(small)
            small = ""
    out: dict[str, str] = {}
    for w in [*names, *re.split(r"[,;\n\u3001\uff0c]", others)]:
        w = " ".join(w.split()).strip(".")
        if re.search(r"\w\w", w) and len(w) <= 60:
            out.setdefault(w.lower(), w)
    return list(out.values())[:MOST]


# --- what was heard for each word -----------------------------------------------------------------------

def _plain(t: str) -> str:
    return re.sub(r"[\W_]", "", t.lower())


def match(words: list[str], heard: str) -> list[str]:
    """For each word, what was heard in its place. They were said once, in this order, perhaps with something in between. Empty where that can't be told."""
    spots = list(WORD.finditer(heard))
    said = [m[0] for m in spots]
    breaks = [bool(re.search(r"[.,;:!?\n]", heard[a.end():b.start()])) for a, b in zip(spots, spots[1:])]
    extra = [0.05 if t.lower() in _AROUND else 0.35 for t in said]

    def like(w: str, i: int, j: int) -> float:
        span = " ".join(said[i:j])
        return 1.0 if _plain(span) == _plain(w) else alike(sound(span), sound(w))
    # The best way to give each word a stretch of what was heard, in order. at[j]: value, and the stretches so far
    at: list[tuple[float, tuple]] = [(0.0, ())]
    for cost in extra:
        at.append((at[-1][0] - cost, ()))
    for w in words:
        longest = max(3, len(WORD.findall(w)) + 2, len(w) // 3)  # "post gress Q L"
        now: list[tuple[float, tuple]] = []
        for j in range(len(said) + 1):
            options = [(at[j][0] - 0.5, (*at[j][1], None))]
            if j:
                options.append((now[-1][0] - extra[j - 1], now[-1][1]))
            for i in range(max(0, j - longest), j):
                options.append((at[i][0] + like(w, i, j) - 0.15 * sum(breaks[i:j - 1]), (*at[i][1], (i, j))))
            now.append(max(options, key=lambda o: o[0]))
        at = now
    spans = list(at[-1][1])
    for n, s in enumerate(spans):  # two words in one breath: "Kirawin" is neither Kyra nor Nguyen
        for near in (n - 1, n + 1):
            if s and 0 <= near < len(words) and not spans[near] and (like(" ".join(words[min(n, near):max(n, near) + 1]), *s) > like(words[n], *s)
                                                                     or len(sound(" ".join(said[slice(*s)]))) >= len(sound(words[n])) + 3):
                s = spans[n] = None
    for n, s in enumerate(spans):  # "Tom and Gozi" must not lose its "and"
        while s and s[1] - s[0] > 1 and said[s[0]].lower() in _AROUND:
            s = (s[0] + 1, s[1])
        while s and s[1] - s[0] > 1 and said[s[1] - 1].lower() in _AROUND:
            s = (s[0], s[1] - 1)
        spans[n] = None if s and s[1] - s[0] == 1 and said[s[0]].lower() in _AROUND and like(words[n], *s) < 1 else s
    used = {n for s in spans if s for n in range(*s)}
    # What sounds quite different is only believed if most of the others are plainly there, or if there are just one or two words and nothing else was said.
    alone = all(spans) and all(t.lower() in _AROUND for n, t in enumerate(said) if n not in used)
    close = [like(w, *s) if s else 0.0 for w, s in zip(words, spans)]
    most = sum(c >= 0.7 for c in close) * 2 >= len(words)
    enough = (0.25 if alone else 0.5) if most else 0.25 if alone and len(words) < 3 else 0.7
    return [" ".join(said[slice(*s)]) if s and c >= enough else "" for s, c in zip(spans, close)]


# --- into the dictionary --------------------------------------------------------------------------------

def keep(store, word: str, heard: str) -> str:
    """Adds the word, and what was heard for it. Says what comes of it: "right" (nothing was wrong), "sure" (it's put right from now on), "fits" (where the sentence fits),
    "left" (it can't be told from an everyday word) or "missed"."""
    old = next((w for w in store.words() if w["word"].lower() == word.lower()), None)
    sounds = [s.strip() for s in old["sounds"].split(",") if s.strip()] if old else []
    wrong = heard and heard.lower() != word.lower()
    everyday = wrong and min(everydayness(w) for w in heard.split()) >= RARE
    if wrong and not everyday and heard.lower() not in (s.lower() for s in sounds):
        sounds.append(heard)
    store.change_word(old["id"], word, ", ".join(sounds)) if old else store.add_word(word, ", ".join(sounds))
    if everyday:
        store.add_fix(heard, word)
    if not wrong:
        return "right" if heard else "missed"
    out, hints = store.personal().fix(f"Ask {heard} about it.")
    return "sure" if out == f"Ask {word} about it." and not (everyday and " " not in heard) else "fits" if word in out or any(h.word == word for h in hints) else "left"


def loudness(pcm: bytes) -> float:
    """The loudest tenth of a second, in dB below the most there can be. The beginning is left out, where a microphone may click."""
    a = np.frombuffer(pcm[:len(pcm) & ~1], "<i2").astype(np.float32)[RATE // 10:]
    a = a[:len(a) // (CHUNK // 2) * (CHUNK // 2)].reshape(-1, CHUNK // 2)
    return float(20 * np.log10(np.sort(np.sqrt(np.square(a).mean(1)))[-5:].mean() / 32768 + 1e-9)) if len(a) >= 5 else -180.0


def microphone(chosen: str) -> str:
    """What the microphone in use is called. "System default" would help nobody to find it."""
    try:
        if not chosen and LINUX:
            chosen = subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True, timeout=3).stdout.strip()
        elif not chosen:
            import sounddevice as sd
            return str(sd.query_devices(kind="input")["name"])
    except Exception:  # no sound system, or none that can say
        return ""
    return next((m["label"] for m in microphones() if m["value"] == chosen and chosen), "")


class Teach(QObject):
    """The step in the window. While it's open with words in it, the dictation key is for saying them, and nothing is typed anywhere."""
    changed = Signal()
    learned = Signal()
    accountChanged = Signal()  # its own, because the name goes into a field, and what is in the field changes the rest
    _named = Signal(str)
    _known = Signal(str)

    def __init__(self, config, store, engine, parent=None):
        super().__init__(parent)
        self.config, self.store, self.engine = config, store, engine
        self._on, self._name, self._words = False, "", []
        self._began, self._mine = False, None  # the dictation in which they are said
        self._rows: list[dict] = []
        self._trouble, self._deaf, self._mic, self._stage = "", False, "", ""  # deaf: it may be the microphone
        self._named.connect(self._set_mic)
        self._known.connect(self._set_account)
        self._account = config["name"]
        if not self._account and not config["setup_done"]:  # in the background: a company's computer may have to ask another one
            threading.Thread(target=lambda: self._known.emit(account_name()), daemon=True).start()
        engine.changed.connect(self._follow)
        engine.lesson = self._take

    def _set_on(self, on: bool) -> None:
        if on and not self._on:
            self.findMicrophone()
        self._on = on

    on = Property(bool, lambda s: s._on, _set_on, notify=changed)
    words = Property(list, lambda s: s._words, notify=changed)
    rows = Property(list, lambda s: s._rows, notify=changed)          # what came of each word: {"word", "heard", "how"}
    trouble = Property(str, lambda s: s._trouble, notify=changed)     # why nothing did
    deaf = Property(bool, lambda s: s._deaf, notify=changed)          # it may be the microphone's fault: offer another one
    stage = Property(str, lambda s: s._stage, notify=changed)         # empty, "hearing" or "working"
    accountName = Property(str, lambda s: s._account, notify=accountChanged)

    @Slot()
    def findMicrophone(self) -> None:
        chosen = self.config["mic"]
        threading.Thread(target=lambda: self._named.emit(microphone(chosen)), daemon=True).start()

    def _set_account(self, name: str) -> None:
        self._account = name
        self.accountChanged.emit()

    def _set_mic(self, name: str) -> None:
        self._mic = name

    @Slot()
    def begin(self) -> None:
        """The step is opened, perhaps again."""
        self._rows, self._trouble, self._deaf = [], "", False
        self.changed.emit()

    @Slot(str, str)
    def prepare(self, name: str, others: str) -> None:
        """What is in the two fields now."""
        self._name, words = name.strip(), words_of(name, others)
        if words != self._words:
            self._words, self._rows, self._trouble, self._deaf = words, [], "", False
            self.changed.emit()

    @Slot()
    def save(self) -> None:
        """Without saying them. It helps all the same: what sounds like one of them is put right."""
        for w in self._words:
            if not any(r["word"] == w for r in self._rows):
                keep(self.store, w, "")
        self._keep_name()

    def _keep_name(self) -> None:
        if self._name and (first := words_of(self._name, "")[:1]):
            self.config.set("name", first[0])
        self.learned.emit()

    def _follow(self) -> None:
        engine, session, was = self.engine, self.engine.session, (self._stage, self._trouble)
        if session and self._on and self._words and not (session.reply or session.editing) and session is not self._mine:
            self._mine, session.as_heard, self._trouble, self._deaf = session, True, "", False
        waiting = any(self._mine is s for s in (*engine.pending, *(s for s, _ in engine.outbox)))
        if not session and engine.state in ("idle", "notice") and not waiting:  # only a tap, or it was cancelled, or the microphone is gone
            if self._began and engine.state == "notice" and not engine.last:
                self._deaf, self._trouble = True, self._about_microphone(engine.notice)
            self._mine = None
        self._began = engine.state == "recording" and self._on and bool(self._words)
        self._stage = "" if not self._mine else "hearing" if session is self._mine else "working"
        if was != (self._stage, self._trouble):
            self.changed.emit()

    def _about_microphone(self, what: str) -> str:
        return f"{what}. LibreWispr is listening to \"{self._mic}\"." if self._mic else f"{what}."

    def _take(self, session, result: dict) -> bool:
        """A dictation is ready. True if it was meant for here."""
        if not session.as_heard:
            return False
        if session is self._mine:  # otherwise the key was pressed again meanwhile, and they are saying more
            self._mine, self._stage = None, ""
        heard = result.get("raw", "")
        faint = loudness(b"".join(session.pcm)) < FAINT_DB
        found = match(self._words, heard) if heard else []
        self._deaf = faint or not heard and ("error" not in result or bool(result.get("mic")))
        if "error" in result:
            self._trouble = self._about_microphone(result["error"]) if self._deaf else result["error"] + "."
        elif not heard:
            self._trouble = self._about_microphone("Almost nothing was heard, because the microphone is very quiet" if faint else "No words were heard")
        elif not any(found):
            self._trouble = f"Heard \"{heard[:80]}\", and that doesn't sound like these words. Hold the key and say them once more."
        else:
            self._trouble = self._about_microphone("The microphone is very quiet. Come closer to it, or choose another one") if faint else ""
            before = {r["word"]: r for r in self._rows}  # what went well the first time stays, when one of them is said again
            self._rows = [before[w] if not h and w in before else {"word": w, "heard": h, "how": keep(self.store, w, h)} for w, h in zip(self._words, found)]
            self._keep_name()
        self.changed.emit()
        return True
