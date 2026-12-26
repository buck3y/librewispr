"""Speech-to-text (built in, or a server) and transcript clean-up (any OpenAI-compatible chat API)."""
from __future__ import annotations

import base64
import itertools
import json
import math
import os
import re
import shlex
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext, suppress
from urllib.parse import urlsplit

import httpx
import numpy as np

from . import audio, jargon, line, locallm, localstt, providers, text
from .config import Config
from .debug import log
from .habits import Earlier, made_up
from .learn import Personal
from .system import HERE

MAKE_WAY_S = 15    # practising goes on once nobody has dictated for this long
PRACTICE = ("um so I think we should uh go with the first one", "yes please do that", "can you check the the second page again and tell me what is wrong with it",
            "okay so remember to buy milk and eggs and uh bread no wait not bread", "send it to her no sorry to him", "um what time is it",
            "I was thinking that we could maybe move the meeting to thursday at three because um nobody has time on wednesday and then we can talk about the new design as well",
            "the button on the left does not work when you click it twice in a row")
FIRST_TOKEN_S = 5  # a busy or cold model: after this long, basic clean-up is the better answer
PROMPT_S = 0.7     # and for a server, if a model on this computer can take over


class _Slow(Exception):
    """The clean-up server keeps somebody waiting, and there is a model on this computer."""


class ServerError(Exception):
    """Message is shown to the user."""


def _whenever() -> float:
    """Until when a text may take if nobody is waiting for it."""
    return math.inf


class Client:
    def __init__(self, config: Config):
        self.config = config
        self.http = httpx.Client(mounts=HERE, timeout=httpx.Timeout(60, connect=3), limits=httpx.Limits(keepalive_expiry=120), follow_redirects=True)
        self.local = localstt.Recognizer()
        self.local_quick = localstt.Recognizer()  # hears the last words, while the usual one may still be busy with those before
        self.short_s = localstt.short_s({})  # up to so many seconds of sound, the usual one hears the last words too. best.py knows how quick it is here
        self.pace = localstt.Pace()  # of the usual one, if it's the large one
        self.ear = localstt.Recognizer()  # tells speakers apart, next to the speech model
        self.local_llm = locallm.LocalServer()
        self.local_big = locallm.LocalServer(idle=300)  # the notes model takes a lot of memory: let go of it soon
        self.llm_ready = False   # the clean-up model on a server can be used right now
        self.checked = False     # and that has been found out
        self._asking: threading.Thread | None = None  # finds it out once more, as each dictation starts
        self._asks, self._newest = itertools.count(1), 0
        self._slow_until = 0.0   # it kept somebody waiting, so the model on this computer does it until then
        self._here = threading.local()
        self._warmed = 0.0
        self._talked = 0.0  # when a dictation last wanted something
        self.away = False  # the speech server couldn't be reached at the last check
        self._plain: set[tuple[str, str]] = set()  # models that reject our optional settings
        self._blind: set[tuple[str, str]] = set()  # models that can't take pictures

    def _headers(self, which: str) -> dict:
        return providers.headers(self.config[f"{which}_url"], self.config.secret(f"{which}_key"))

    def _url(self, which: str, path: str) -> str:
        return self.config[f"{which}_url"].rstrip("/") + path

    @property
    def has_server_llm(self) -> bool:
        return bool(self.config["llm_url"] and self.config["llm_model"])

    @property
    def polisher(self) -> str:
        """Who cleans up at this moment: "builtin", "server" or "" (basic rules only)."""
        c = self.config
        if not c["cleanup"]:
            return ""
        if c["llm_source"] == "server" and self.has_server_llm and self.llm_ready and not (time.monotonic() < self._slow_until and self._built_in()):
            return "server"
        return "builtin" if self._built_in() else ""  # chosen, or standing in for a server that is away

    @property
    def shows_earlier(self) -> bool:
        """May the clean-up model see earlier dictations? Only one on this computer or in the house."""
        return self.polisher == "builtin" or self.polisher == "server" and providers.is_local(self.config["llm_url"])

    def _built_in(self) -> str:
        c = self.config
        return next((m for m in dict.fromkeys((c["llm_local"], *locallm.MODELS)) if locallm.installed(m)), "")

    # --- status -----------------------------------------------------------------------------------------
    def _probe(self, which: str) -> str:
        """Empty when the server answers, else what is wrong. Also warms the connection."""
        try:
            r = self.http.get(self._url(which, "/models"), headers=self._headers(which), timeout=3)
        except (httpx.HTTPError, httpx.InvalidURL):
            return "Can't reach it"
        if r.status_code in (401, 403):
            self.config.forget_secrets()
            return "It rejected the API key"
        return ""  # some servers have no /models; that alone is no reason to call them broken

    def _guard_ok(self) -> bool:
        base = self.config["llm_url"].rstrip("/").removesuffix("/v1")
        try:
            r = self.http.get(base + "/running", headers=self._headers("llm"), timeout=3)
            return r.is_success and any(m.get("model") == self.config["llm_guard"] and m.get("state") == "ready"
                                        for m in r.json().get("running", []))
        except (httpx.HTTPError, ValueError):
            return False

    def check(self, warm: bool = False) -> dict:
        """What works right now. warm=True (as a dictation starts) also gets models into memory, and doesn't wait for the clean-up server: no word needs it yet."""
        c = self.config
        speech = ""
        if warm:
            self._talked = time.monotonic()
            self._asking = threading.Thread(target=self._find_cleaner, name="sotto-cleaner", daemon=True)
            self._asking.start()
        if c["stt_source"] == "builtin":
            if not localstt.installed(c["stt_local"]):
                speech = "The speech model isn't downloaded yet"
            elif warm:
                try:
                    self.local.load(c["stt_local"])
                except localstt.SpeechError as e:
                    speech = str(e)
            self.away = False
        else:
            speech = self._probe("stt") if c["stt_url"] else "No speech server is set up"
            self.away = speech == "Can't reach it"
            speech = {"Can't reach it": "Can't reach the speech server", "It rejected the API key": "The speech server rejected the API key"}.get(speech, speech)
        if warm:
            threading.Thread(target=self._warm, args=(self._asking,), daemon=True).start()
            return {"ok": not speech, "message": speech}
        clean = self._find_cleaner()
        return {"ok": not speech, "message": speech, "llm": bool(self.polisher), "clean": clean}

    def _find_cleaner(self) -> str:
        """Asks whether the clean-up server is there. Empty if it is, or if a model on this computer was chosen."""
        c, number = self.config, next(self._asks)
        clean, ready = "", False  # what was known before counts until this is over: somebody may be waiting for a text
        if not c["cleanup"]:
            clean = "off"
        elif c["llm_source"] == "server":
            if not self.has_server_llm:
                clean = "none"
            elif c["llm_guard"]:
                clean = "" if self._guard_ok() else "unloaded"
            else:
                clean = self._probe("llm")
            ready = clean == ""
            if clean and self._built_in():
                clean = "standby"
        elif not self._built_in():
            clean = "none"
        if number > self._newest:  # it may have taken three seconds to find out that nobody is there, and by now somebody is
            self._newest, self.llm_ready, self.checked = number, ready, True
        return clean

    def _warm(self, asking: threading.Thread) -> None:
        asking.join()
        if self.polisher == "builtin":
            self.warm_up()
        elif self.llm_ready and urlsplit(self.config["llm_url"]).port == 11434:
            self._wake_ollama()

    def get_ready(self) -> None:
        """Have everything in memory before the first dictation, and used once: the first time, graphics chips take a few seconds to get going."""
        self.check(warm=True)
        c = self.config
        if c["stt_source"] == "builtin" and localstt.installed(c["stt_local"]):
            with suppress(Exception):
                hush = (np.random.default_rng(1).normal(size=audio.RATE * 2) * 20).astype("<i2").tobytes()
                self._local(c["stt_local"], hush)
                if self.quick:
                    self.transcribe_quickly(hush)
        if c["cleanup"] and c["llm_source"] == "server" and self._built_in():
            self.warm_up()  # should the server keep somebody waiting
        self._talked = 0.0  # that was only us

    def warm_up(self) -> None:
        """Get the built-in model into memory, and its fixed instructions read, while the user is still talking."""
        if self.local_llm.ensure(self._built_in()) and time.monotonic() - self._warmed > 120:
            self._warmed = time.monotonic()
            msgs = text.tuned_messages("", "other", "formal", [])
            self._stream({"model": "local", "messages": msgs, "stream": True, "max_tokens": 1, "temperature": 0}, 1, builtin=True)
        if self.local_llm.fresh:
            self.local_llm.fresh = False
            threading.Thread(target=self.practise, name="sotto-practice", daemon=True).start()

    def practise(self) -> None:
        """The first time that a graphics chip is given two words at once, or seven, or ten, it takes a second or two for it, and the same goes for its first answers. So
        the first five or six dictations after a start were slow. This goes through all of that once, in about fifteen seconds, and makes way for whoever talks."""
        server, begun = self.local_llm, self.local_llm.key
        about = {"stream": True, "cache_prompt": True, "temperature": 0}
        sizes = [("/completion", {**about, "n_predict": 1, "prompt": [*range(1000, 1150), *range(2000 + 20 * n, 2000 + 21 * n)]}) for n in range(1, 14)]  # any words will do: these are only their numbers
        answers = [("/v1/chat/completions", self._body(text.tuned_messages(t, "prompts", "casual", []), 80, False, "http://127.0.0.1", "local")) for t in PRACTICE]
        steps = [] if server.on_processor else [*sizes, *answers]

        def over() -> bool:
            return time.monotonic() - self._talked < MAKE_WAY_S
        while steps:
            while over():
                time.sleep(0.1)
            if server.key != begun or not server.running:  # it has ended, or was started anew
                return
            path, body = steps[0]
            try:
                with server.busy(), self._turn(_whenever):
                    for _ in line.ask(httpx.Request("POST", server.url.removesuffix("/v1") + path, headers={"Authorization": f"Bearer {server.key}"}, json=body), 20, over):
                        pass
            except line.TakenBack:  # somebody talks: once more, later
                continue
            except httpx.HTTPError:
                pass
            steps.pop(0)

    def wake(self) -> None:
        """Have the clean-up model ready before going on. check() only starts it."""
        self.check()
        if self.polisher == "builtin":
            self.warm_up()

    def _wake_ollama(self) -> None:
        """Ollama drops idle models after five minutes; have it load ours while the user is talking."""
        try:
            self.http.post(self.config["llm_url"].rstrip("/").removesuffix("/v1") + "/api/generate",
                           json={"model": self.config["llm_model"], "keep_alive": "30m"}, timeout=0.3)
        except httpx.HTTPError:
            pass  # it keeps loading after we stop waiting

    def models(self, which: str) -> list[str]:
        r = self.http.get(self._url(which, "/models"), headers=self._headers(which), timeout=8)
        r.raise_for_status()
        return sorted(str(m["id"]).removeprefix("models/") for m in r.json()["data"])

    # --- speech ------------------------------------------------------------------------------------------
    def transcribe(self, pcm: bytes, talk: str = "", over: Callable[[], bool] | None = None) -> str:
        """`talk`: the name of a piece that `peek` has heard the beginning of. `over`: tells that nobody needs the words any more. Then a large model on this computer stops."""
        if len(pcm) < audio.RATE * 2 * 0.2:
            return ""
        pieces = audio.split(pcm)
        if len(pieces) > 1:
            return " ".join(filter(None, (self.transcribe(p, over=over) for p in pieces)))
        c = self.config
        if c["stt_source"] == "builtin":
            if not localstt.installed(c["stt_local"]):
                raise ServerError("Download a speech model first")
            return self._tidy(self._local(c["stt_local"], pcm, talk, over))
        backup = next((m for m in localstt.MODELS if localstt.installed(m)), "")
        try:
            if self.away and (backup or c["offline_command"]):
                raise ServerError("Can't reach the speech server")  # already known: don't wait for timeouts
            return self._tidy(self._ask_server(audio.wav_bytes(pcm)))
        except ServerError:
            if backup:
                return self._tidy(self._local(backup, pcm))
            if c["offline_command"]:
                return self._tidy(self._run_command(pcm))
            raise

    def _local(self, model: str, pcm: bytes, talk: str = "", over: Callable[[], bool] | None = None) -> str:
        self._talked = time.monotonic()
        try:
            # Cohere can leave out ums by itself. With a clean-up model on hand, let that decide instead.
            return self.local.transcribe(model, pcm, self.config["language"], clean=self.config["cleanup"] and not self.polisher, talk=talk, over=over)
        except localstt.SpeechError as e:
            raise ServerError(str(e)) from None

    @property
    def quick(self) -> str:
        """A second speech model for the last words, if there is one: a third as large as the chosen one, nearly as accurate, and three times as fast."""
        c = self.config
        return locallm.QUICK if c["stt_source"] == "builtin" and c["stt_local"] == locallm.SPEECH and locallm.ROOMY and localstt.installed(locallm.QUICK) else ""

    @property
    def quick_is_ready(self) -> bool:
        """Is it in memory? Otherwise the large one is done sooner."""
        return self.local_quick.loaded(locallm.QUICK)

    def transcribe_quickly(self, pcm: bytes) -> str:
        """With the quick model, or the usual one if that doesn't work."""
        if len(pcm) >= audio.RATE * 2 * 0.2 and (name := self.quick):
            with suppress(localstt.SpeechError):
                return self._tidy(self.local_quick.transcribe(name, pcm, self.config["language"]))
        return self.transcribe(pcm)

    @property
    def peeks(self) -> bool:
        """Whether a dictation is listened to while it is still being spoken: only on this computer, where it costs nobody anything."""
        c = self.config
        return c["stt_source"] == "builtin" and localstt.installed(c["stt_local"])

    @property
    def short_pieces(self) -> bool | str:
        """Whether the speech model takes much longer over long pieces, and hears shorter ones just as well. "long": it does, but a quick one takes over at the end."""
        return self.peeks and localstt._llama(self.config["stt_local"]) and ("long" if self.quick else True)

    def hurry(self) -> None:
        """What is being listened to in advance is out of date."""
        self.local.hurry()
        self.local_quick.hurry()

    def peek_quickly(self, pcm: bytes, wanted: Callable[[], bool]) -> str | None:
        """peek(), with the quick model."""
        with suppress(localstt.SpeechError):
            heard = self.local_quick.peek(self.quick, pcm, self.config["language"], False, "", wanted)
            return None if heard is None else self._tidy(heard)
        return None

    def peek(self, pcm: bytes, talk: str, wanted: Callable[[], bool]) -> str | None:
        """The words so far. None if something more important came in between, or if it's no longer `wanted` once it's its turn."""
        try:
            heard = self.local.peek(self.config["stt_local"], pcm, self.config["language"], self.config["cleanup"] and not self.polisher, talk, wanted)
        except localstt.SpeechError:
            return None  # the real thing will say so
        return None if heard is None else self._tidy(heard)

    @staticmethod
    def _tidy(t: str) -> str:
        t = " ".join(t.split())
        return "" if re.fullmatch(r"\W*(blank_audio|silence|no speech|music)?\W*", t, re.I) else t

    def _ask_server(self, wav: bytes) -> str:
        if not self.config["stt_url"]:
            raise ServerError("Set up speech recognition first")
        data = {"response_format": "json", "model": self.config["stt_model"], "language": self.config["language"]}
        data = {k: v for k, v in data.items() if v}
        for attempt in (1, 2):
            try:
                r = self.http.post(self._url("stt", "/audio/transcriptions"), headers=self._headers("stt"), data=data,
                                   files={"file": ("speech.wav", wav, "audio/wav")})
            except httpx.TimeoutException:
                raise ServerError("The speech server took too long") from None
            except (httpx.HTTPError, httpx.InvalidURL):
                if attempt == 1:
                    continue  # a kept-alive connection that went stale
                raise ServerError("Can't reach the speech server") from None
            if r.status_code in (401, 403):
                self.config.forget_secrets()
                if attempt == 1:
                    continue
                raise ServerError("The speech server rejected the API key")
            if not r.is_success:
                raise ServerError(f"The speech server answered {r.status_code}")
            try:
                return str(r.json().get("text", ""))
            except ValueError:
                raise ServerError("The speech server sent something unexpected") from None
        return ""

    def _run_command(self, pcm: bytes) -> str:
        fd, path = tempfile.mkstemp(suffix=".wav", dir=os.environ.get("XDG_RUNTIME_DIR"))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(audio.wav_bytes(pcm))
            cmd = [os.path.expanduser(a).replace("{wav}", path) for a in shlex.split(self.config["offline_command"])]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if r.returncode:
                raise ServerError("Can't reach the speech server")
            return r.stdout
        except (OSError, subprocess.TimeoutExpired):
            raise ServerError("Can't reach the speech server") from None
        finally:
            os.unlink(path)

    # --- clean-up ----------------------------------------------------------------------------------------
    def _body(self, messages: list[dict], limit: int, plain: bool, url: str, model: str) -> dict:
        body = {"model": model, "messages": messages, "stream": True}
        if plain:
            return body
        body |= {"temperature": 0, "max_tokens": limit}
        if providers.is_local(url):  # turn "thinking" off, in the two dialects local servers understand
            body |= {"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}
        return body

    def polish(self, raw: str, category: str, style: str, words: list[str], before: str = "", hints=(), like: list[tuple[str, str]] = (), who: str = "",
               until: Callable[[], float] = _whenever) -> str | None:
        """Cleaned text, or None when the model is unavailable, slow or produced something suspicious. like: earlier dictations, and how the user wanted them.
        who: what `polisher` said when this text began. until: tells when it has to be there. After that, nothing is begun or asked again."""
        builtin = (who or self.polisher) == "builtin"
        url, model = self.config["llm_url"], self.config["llm_model"]
        if builtin:
            url, model = "http://127.0.0.1", self._built_in()
            with self.local_llm.busy():
                if not self.local_llm.ready(model, max(0.0, min(FIRST_TOKEN_S, until() - time.monotonic()))):
                    return None
        limit = text.length(raw) * 3 + 80
        spare = not builtin and getattr(self._here, "hurried", False) and bool(self._built_in())  # somebody waits, and somebody else can take over
        if not builtin and not providers.is_local(url):
            like = ()  # what was said earlier stays here
        if text.is_tuned(model):
            msgs = text.tuned_messages(raw, category, style, words, hints)
        else:
            msgs = text.messages(raw, category, style, words, before, hints, self.config["style_notes"].get(category, ""))
        if like:
            gap = "\n" if text.is_tuned(model) else ""
            msgs[-1:-1] = [m for heard, wanted in like for m in ({"role": "user", "content": f"<transcript>{gap}{heard}{gap}</transcript>"}, {"role": "assistant", "content": wanted})]
        # Current Claude and OpenAI reasoning models refuse a temperature or max_tokens. Learn that once.
        plain = (url, model) in self._plain or urlsplit(url).hostname == "api.anthropic.com"
        for attempt in (1, 2):
            begun = time.monotonic()
            status, out = self._stream(self._body(msgs, limit, plain, url, model), limit, first=PROMPT_S if spare else FIRST_TOKEN_S, builtin=builtin, until=until)
            took = time.monotonic() - begun
            if out is None and status == 0 and spare and (took > PROMPT_S * 0.9 or not self.llm_ready) and not self._halted:
                self._slow_until = time.monotonic() + 60  # it's gone, or busy with something else, and somebody is waiting
                raise _Slow
            if status == 400 and not plain:
                plain = True
                self._plain.add((url, model))
                continue
            break
        if out is None:
            return None
        again = until() - time.monotonic() > took  # is there time to ask once more?
        clean, known = text.tidy(out, style), [*words, *(h.word for h in hints)]
        if like and (made_up(raw, clean, " ".join(w for _, w in like)) or not text.plausible(raw, clean, known) or len(text.lost(raw, clean)) > 2):
            return self.polish(raw, category, style, words, before, hints, who=who, until=until) if again else None  # led astray: without them, then
        if words and made_up(raw, clean, " ".join(words)):
            return self.polish(raw, category, style, [], before, hints, who=who, until=until) if again else None
        if not text.plausible(raw, clean, known):
            return None
        if cut := text.torn_out(raw, clean):  # one after the other, then neither can stand in for the other
            if not again:
                return None
            first = self.polish(raw[:cut].strip(), category, style, words, before, hints, who=who, until=until)
            second = first and self.polish(raw[cut:], category, style, words, f"{before} {first}".strip(), hints, who=who, until=until)
            return f"{first}{'' if first[-1] in '.?!:' else '.'} {second}" if second else None
        clean = text.own_words(raw, clean, known)
        wrong = text.invented(raw, clean)
        if wrong and text.is_tuned(model):  # it can't be asked again
            clean, wrong = text.as_said(raw, clean, wrong), []
            if text.invented(raw, clean):
                return None
        if wrong:
            if not again:
                return None
            more = [*msgs, {"role": "assistant", "content": clean}, {"role": "user", "content":
                     f"{', '.join(wrong)}: that isn't what was said. Return the whole text again with every number exactly as it was spoken."}]
            _, out = self._stream(self._body(more, limit, plain, url, model), limit, builtin=builtin, until=until)
            second = text.tidy(out or "", style)
            if not text.corrects(clean, second) or text.invented(raw, second):
                return None
            clean = second
        if gone := text.lost(raw, clean):  # nothing that was said may disappear
            if text.is_tuned(model):  # it can't be asked for more
                return clean if len(gone) < 3 else None
            if again:
                more = [*msgs, {"role": "assistant", "content": clean}, {"role": "user", "content":
                        f"This is missing: {', '.join(dict.fromkeys(gone))}. Return the whole text again with nothing left out, except what the speaker took back."}]
                _, out = self._stream(self._body(more, limit, plain, url, model), limit, builtin=builtin, until=until)
                second = text.tidy(out or "", style)
                if text.completes(clean, second, gone):
                    clean, gone = second, text.lost(raw, second)
            if text.too_much(raw, gone):
                return None
        return clean

    def edit(self, instruction: str, selection: str, category: str, personal: Personal) -> str:
        """Carry out a spoken instruction on the selected text, or write something new."""
        # The clean-up model only knows how to tidy dictation. Instructions need a general one.
        own = locallm.for_notes(self.config["notes_model"])
        if not self.has_server_llm and not own:
            raise ServerError("Editing by voice needs a larger model. Add one on the Models page")
        server = self.has_server_llm and (self.llm_ready or self.config["llm_source"] != "server" and self._editor_up())
        if not server and not own:
            raise ServerError("The model for editing isn't available right now")
        if len(selection) > text.EDIT_LIMIT:
            raise ServerError("That's too much text to edit at once")
        url, model = self.config["llm_url"], self.config["llm_model"]
        limit = len(selection) // 2 + 900
        msgs = text.edit_messages(personal.fix(instruction)[0], selection, category, personal.relevant(instruction, 20))
        if not server:
            return text.tidy_edit(self._ask_big(msgs, limit), selection)
        plain = (url, model) in self._plain or urlsplit(url).hostname == "api.anthropic.com"
        status, out = self._stream(self._body(msgs, limit, plain, url, model), limit, first=20)
        if status == 400 and not plain:
            self._plain.add((url, model))
            status, out = self._stream(self._body(msgs, limit, True, url, model), limit, first=20)
        if not out or not out.strip():
            raise ServerError("The model didn't come up with anything")
        return text.tidy_edit(out, selection)

    # --- notes -------------------------------------------------------------------------------------------
    @property
    def writer(self) -> str:
        """Who writes notes: "server", "builtin" or "". With clean-up on this computer, recordings stay on it too, whatever else is set up."""
        c = self.config
        if c["llm_source"] == "server" and self.has_server_llm and not text.is_tuned(c["llm_model"]):
            return "server"
        return "builtin" if locallm.for_notes(self.config["notes_model"]) else ""

    def warm_writer(self, messages: list[dict]) -> None:
        """Get the general model into memory if it runs here, and have it read the beginning of what it will be asked."""
        if self.writer == "builtin" and self.local_big.ensure(locallm.for_notes(self.config["notes_model"])):
            self._stream(self._body(messages, 1, False, "http://127.0.0.1", "local"), 1, first=60, local=self.local_big, cut=True)

    def ask(self, messages: list[dict], limit: int, cut: bool = False) -> str:
        """An answer from a general model, however long it takes. With `cut`, one that ran into the limit is fine too."""
        who = self.writer
        if not who:
            raise ServerError("Writing notes needs a larger model. Add one on the Models page")
        if who == "builtin":
            return self._ask_big(messages, limit, cut)
        if not self._editor_up():
            if locallm.for_notes(self.config["notes_model"]):
                return self._ask_big(messages, limit, cut)
            raise ServerError("The model for notes isn't available right now")
        url, model = self.config["llm_url"], self.config["llm_model"]
        plain = (url, model) in self._plain or urlsplit(url).hostname == "api.anthropic.com"
        status, out = self._stream(self._body(messages, limit, plain, url, model), limit, first=120, pace=4, cut=cut)
        if status == 400 and not plain:
            self._plain.add((url, model))
            status, out = self._stream(self._body(messages, limit, True, url, model), limit, first=120, pace=4, cut=cut)
        if not out or not out.strip():
            raise ServerError("The model didn't answer")
        return out

    def look(self, jpeg: bytes, prompt: str) -> str | None:
        """What a picture shows, or None if no model here can see."""
        msgs = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}, {"type": "text", "text": prompt}]}]
        url, model = self.config["llm_url"], self.config["llm_model"]
        if self.writer == "server" and (url, model) not in self._blind and self._editor_up():
            for plain in dict.fromkeys(((url, model) in self._plain or urlsplit(url).hostname == "api.anthropic.com", True)):
                status, out = self._stream(self._body(msgs, 1200, plain, url, model), 1200, first=60, pace=8, cut=True, seen=True)
                if out is not None:
                    return out
            if 400 <= status < 500:
                self._blind.add((url, model))
        try:
            return self._ask_big(msgs, 1200, cut=True, seen=True) if locallm.for_notes(self.config["notes_model"]) else None
        except ServerError:
            return None

    def _ask_big(self, messages: list[dict], limit: int, cut: bool = False, seen: bool = False) -> str:
        if not self.local_big.ensure(locallm.for_notes(self.config["notes_model"])):
            raise ServerError("The notes model couldn't start")
        _, out = self._stream(self._body(messages, limit, False, "http://127.0.0.1", "local"), limit, first=400, pace=2, local=self.local_big, cut=cut, seen=seen)
        if not out or not out.strip():
            raise ServerError("The model didn't answer")
        return out

    def _editor_up(self) -> bool:
        return self._guard_ok() if self.config["llm_guard"] else self._probe("llm") == ""

    def _stream(self, body: dict, limit: int, first: float = FIRST_TOKEN_S, builtin: bool = False, pace: float = 25, local=None, cut: bool = False, seen: bool = False,
                until: Callable[[], float] = _whenever) -> tuple[int, str | None]:
        """seen: it's about a picture, where a model can get stuck: then what it wrote before that counts. first: seconds to wait for the first word; pace: the fewest tokens a second worth waiting for.
        until: tells by when the first word has to be there, or all of them if it's `strict`."""
        local, out, asked, begun, about = local or (self.local_llm if builtin else None), [], time.monotonic(), 0.0, {}
        strict = getattr(until, "strict", False)
        try:
            with local.busy() if local else nullcontext(), self._turn(until) if builtin else nullcontext():
                waited = time.monotonic() - asked
                if (first := min(first, until() - time.monotonic())) <= 0:
                    raise line.TakenBack
                deadline = time.monotonic() + first + 2 + limit / pace
                for attempt in (1, 2):
                    try:
                        for row in self._rows(body, first, local, lambda: self._halted or (strict or not out) and time.monotonic() > until()):
                            if time.monotonic() > deadline or self._halted:
                                return 0, None
                            if not row.startswith("data:") or row.endswith("[DONE]"):
                                continue
                            got = json.loads(row[5:])
                            begun, about = begun or time.monotonic(), got.get("timings") or about
                            choice = (got.get("choices") or [{}])[0]
                            out.append((choice.get("delta") or {}).get("content") or "")
                            if seen and len(out) % 20 == 0 and (at := text.stuck("".join(out))) is not None:
                                out[:] = ["".join(out)[:at]]
                                break
                            if choice.get("finish_reason") == "length" and not cut:
                                return 0, None
                        break
                    except httpx.RemoteProtocolError:  # llama.cpp closes a kept-alive connection now and then, just as it's used again
                        if attempt == 2 or out:
                            return 0, None
        except httpx.HTTPStatusError as e:
            return e.response.status_code, None
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, line.TakenBack) as e:
            if not local and isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
                self.llm_ready = False  # until it answers again. So one that sleeps keeps somebody waiting once, and not with every text
            return 0, None
        if builtin and about:
            log(f"clean-up: {waited * 1000:.0f} ms until its turn, first word {(begun - asked) * 1000:.0f}, all {(time.monotonic() - asked) * 1000:.0f}; read {about.get('prompt_n')} in {about.get('prompt_ms', 0):.0f}, "
                f"wrote {about.get('predicted_n')} in {about.get('predicted_ms', 0):.0f}")
        return 200, re.sub(r"(?s)^\s*<think>.*?</think>", "", "".join(out))

    def _rows(self, body: dict, first: float, local, over: Callable[[], bool]) -> Iterator[str]:
        """The answer line by line. One of our own servers is let go as soon as it's `over`, also before its first word."""
        if local:
            for row in line.ask(httpx.Request("POST", local.url + "/chat/completions", headers={"Authorization": f"Bearer {local.key}"}, json=body), first, over):
                yield row.decode("utf-8", "replace")
            return
        with self.http.stream("POST", self._url("llm", "/chat/completions"), headers=self._headers("llm"), json=body, timeout=httpx.Timeout(first, connect=2)) as r:
            r.raise_for_status()
            yield from r.iter_lines()

    @contextmanager
    def _turn(self, until: Callable[[], float]) -> Iterator[None]:
        """The clean-up model answers one after the other. Who waits here and not there is gone at once when the text has changed, and nobody waits behind them."""
        while not self.local_llm.turn.acquire(timeout=0.01):
            if self._halted or time.monotonic() > until():
                raise line.TakenBack
        try:
            yield
        finally:
            self.local_llm.turn.release()

    @property
    def _halted(self) -> bool:
        halt = getattr(self._here, "halt", None)
        return bool(halt and halt.is_set())

    @property
    def thinks_ahead(self) -> bool:
        """May a text be cleaned up before it's certain that it's complete? Only where that costs nobody money and goes nowhere new."""
        return self.polisher == "builtin" or self.polisher == "server" and providers.is_local(self.config["llm_url"])

    def clean_ahead(self, halt: threading.Event, *what, **more) -> tuple[str, bool] | None:
        """clean(), for a text that may still change. None if `halt` came first."""
        self._here.halt = halt
        try:
            done = self.clean(*what, **more)
            return None if halt.is_set() else done
        finally:
            self._here.halt = None

    def clean(self, raw: str, category: str, style: str, personal: Personal, before: str = "", project=None, earlier: Earlier | None = None,
              until: Callable[[], float] = _whenever) -> tuple[str, bool]:
        """The open project's names and personal vocabulary, then the model or basic rules. Returns the text and whether the model did it.
        until: tells by when it has to be there, once somebody waits for it."""
        if self._asking and not self.checked:  # the very first time: is there a model at all? After that, what was known before counts until there's a new answer
            self._asking.join(3)
        self._talked = time.monotonic()
        blocks = text.blocks(raw)
        if len(blocks) > 1:
            done = []
            for b in blocks:
                done.append(self.clean(b, category, style, personal, " ".join(d[0] for d in done)[-300:], project, earlier, until))
            return text.join((d[0] for d in done), kind=category), all(d[1] for d in done)
        fixed, hints = personal.fix(project.fix(raw) if project else raw)
        done, named = None, personal.relevant(fixed)
        tools = category == "prompts" and self.config["tool_names"] and text.is_english(raw)
        if tools:
            fixed = jargon.fix(fixed, named)
        own_way = bool(self.config["style_notes"].get(category))  # they may want their numbers written out
        who = self.polisher  # it may change at any moment, but not within a text
        rules = not who or text.is_tuned(self._built_in() if who == "builtin" else self.config["llm_model"])  # small models need the help. Large ones know better than any rule
        if rules:
            fixed = text.spelled(text.drop_fillers(fixed, not before))
            fixed = fixed if own_way else text.figures(fixed, named)
        elif not before:
            fixed = text.drop_opener(fixed)  # before the model sees it: of "okay so remember" it often leaves the "okay"
        if who:
            if hints or self.config["style_notes"].get(category) or text.needs_llm(fixed, style, category, small=bool(rules)):
                try:
                    self._here.hurried = True
                    done = self.polish(fixed, category, style, named, before, hints, earlier.like(raw, category) if earlier else (), who, until)
                except _Slow:  # from the beginning, because the smaller model gets its text prepared
                    return self.clean(raw, category, style, personal, before, project, earlier, until)
                finally:
                    self._here.hurried = False
            else:
                done = text.tidy(text.quick_clean(fixed), style)
        out = done if done is not None else text.quick_clean(fixed)
        if rules or done is None:
            out = out if own_way else text.figures(out, named)
            out = text.drop_fillers(out, not before)
            out = jargon.fix(out, named) if tools else out
        elif not before:
            out = text.drop_opener(out)
        out = personal.fix(out)[0]
        return text.letter(out) if category == "email" else out, done is not None
