"""Listening in advance, while somebody is still speaking: fast when the key goes up, and never at the price of a word."""
import os
import sys
import threading
import time

import numpy as np
import pytest

from sotto import audio, cohere, engine, localstt
from sotto.config import Config
from sotto.learn import Personal

RATE = audio.RATE
to_the_moment = pytest.mark.skipif(sys.platform == "darwin" and "CI" in os.environ, reason="GitHub's Macs are a third of a second late with everything")


# --- the speech model: a draft is only a hint -----------------------------------------------------------------

END = 3


def model(says):
    """A decoder that would write `says`, whatever draft it's given. Counts how often it's asked."""
    m = cohere.Cohere.__new__(cohere.Cohere)
    names = ["\u2581", "<|startofcontext|>", "<|startoftranscript|>", "<|pnc|>", "<|clean|>", "<|verbatim|>", "<|en|>", "<|unklang|>"]
    m._ids = {t: 1000 + i for i, t in enumerate(names)}
    m._tokens = {i: f"\u2581w{i}" for i in range(10, 100)}
    m._cache, m.asked = (1, 1, 1, 1024, 1), 0
    m._enc = type("E", (), {"run": lambda self, *a: (np.zeros(1), np.zeros(1))})()
    line = [*says, END]

    def run(_, x, options=None):
        m.asked += 1
        tokens, at = x["tokens"][0].tolist(), int(x["offset"])
        logits = np.zeros((1, len(tokens), 1100), np.float32)
        for i in range(len(tokens)):
            place = at + i - 5  # after the six tokens of the question
            if place >= 0:
                right = tokens[max(0, 6 - at):i + 1] == line[max(0, at - 6):max(0, at - 6) + len(tokens[max(0, 6 - at):i + 1])]
                logits[0, i, line[min(place, len(line) - 1)] if right else 99] = 1  # after a wrong word, it would say nonsense
        return logits, x["in_n_layer_self_k_cache"], x["in_n_layer_self_v_cache"]
    m._dec = type("D", (), {"run": staticmethod(run)})()
    return m


@pytest.mark.parametrize("draft", [[], list(range(10, 40)), list(range(10, 30)), list(range(11, 40)), [10, 11, 55, 13, 14, 15, 16], [10, 11, 13, 14, 15, 16, 17],
                                   [10, 11, 12, 60, 61, 13, 14, 15], [70, 71, 72], [*range(10, 40), 41, 42, 43], [10] * 20])
def test_a_draft_never_changes_the_words(draft):
    m, says = model(range(10, 40)), list(range(10, 40))
    sound = np.zeros(RATE * 20, np.float32)
    heard = m.transcribe(sound, "en", draft=draft)
    assert m.tokens == says and heard == " ".join(f"w{i}" for i in says)
    if draft == says:
        assert m.asked == 1, "all of it is checked at once"
    if draft == list(range(10, 30)):
        assert m.asked <= 12, "only the new words are written one by one"


# --- the recorder: when to listen, and whether that was everything ----------------------------------------------

class Tape:
    """Speech and pauses, at once."""

    def __init__(self, *parts):
        rng = np.random.default_rng(1)
        self.pcm = b"".join((rng.normal(0, loud, int(RATE * seconds))).astype("<i2").tobytes() for loud, seconds in parts)
        self.at = 0

    def read(self):
        self.at += audio.CHUNK
        return self.pcm[self.at - audio.CHUNK:self.at]

    def stop(self):
        pass

    close = stop


TALK, HUSH, SOFT, CLICK = 2000, 8, 40, 900


def record(*parts, soon=False):
    looks, pieces = [], []
    r = audio.Recorder(Tape((HUSH, 0.4), *parts), lambda pcm: pieces.append((len(pcm), r.said_all)), lambda b: None, lambda why: None, on_look=lambda pcm: looks.append(len(pcm) / 2 / RATE), soon=soon)
    r._run()
    return r, looks, pieces


def test_it_listens_at_every_pause_and_now_and_then():
    r, looks, _ = record((TALK, 1), (HUSH, 0.5), (TALK, 1), (HUSH, 0.4))
    assert len(looks) == 2 and abs(looks[0] - 1.48) < 0.05 and r.said_all, "once for each pause, a moment after it began"
    r, looks, _ = record((TALK, 7), (HUSH, 0.3))
    assert len(looks) == 3 and r.said_all, "and every few seconds when there is none"
    assert not record((TALK, 1), (HUSH, 0.06))[0].said_all, "too early to say"
    r = record((TALK, 1), (HUSH, 0.1))[0]
    assert r.said_all and not r.over, "it's quiet, but the last syllable may not be through"
    assert record((TALK, 1), (HUSH, 0.2))[0].over


def in_a_room(*parts, fan=0.0, hiss=0.0, seed=2):
    """The same with a fan, whose hum swings by several dB from one moment to the next, or with a steady hiss."""
    tape, rng = Tape(*parts), np.random.default_rng(seed)
    x = np.frombuffer(tape.pcm, "<i2").astype(float)
    spectrum = np.fft.rfft(rng.normal(size=len(x)))
    hum = np.fft.irfft(spectrum / (1 + (np.fft.rfftfreq(len(x), 1 / RATE) / 40) ** 4), len(x))
    tape.pcm = (x + hum / hum.std() * fan + rng.normal(size=len(x)) * hiss).clip(-32768, 32767).astype("<i2").tobytes()
    looks = []
    r = audio.Recorder(tape, lambda pcm: None, lambda b: None, lambda why: None, on_look=lambda pcm: looks.append(len(pcm) / 2 / RATE), soon="long")
    r._run()
    return r, looks


@pytest.mark.parametrize("room", [{"fan": 300}, {"fan": 800}, {"hiss": 60}, {"hiss": 200}, {"fan": 300, "hiss": 60}])
def test_the_end_is_noticed_in_every_room(room):
    """With a fan, the end of a sentence couldn't be told from the room. Everything was heard once more after the key went up, and somebody waited twice as long."""
    r, looks = in_a_room((HUSH, 0.4), (TALK, 1.5), (HUSH, 0.24), **room)
    assert r.said_all and len(looks) == 1 and looks[0] < 2.06, "and not before the first word"
    r, looks = in_a_room((HUSH, 0.4), (TALK, 1.5), (HUSH, 0.3), (TALK, 0.1), (HUSH, 0.04), **room)
    assert not r.said_all, "one more word"


@pytest.mark.parametrize("room", [{"fan": 300}, {"hiss": 60}, {"hiss": 100}])
def test_a_quiet_last_word_is_not_lost_in_the_room(room):
    """It used to count only from twice the loudness of the room on."""
    r, _ = in_a_room((HUSH, 0.4), (TALK, 1.5), (HUSH, 0.2), (150, 0.12), **room)
    assert not r.said_all


def test_no_word_after_a_look_is_missed():
    assert record((TALK, 1), (HUSH, 0.4), (CLICK, 0.03), (HUSH, 0.2))[0].said_all, "a key that clicks is no word"
    assert not record((TALK, 1), (HUSH, 0.4), (TALK, 0.15))[0].said_all, "a short word at the very end"
    r, looks, _ = record((TALK, 1), (HUSH, 0.4), (SOFT, 0.2), (HUSH, 0.1))
    assert r.said_all and looks[-1] > 1.98, "a very quiet word is listened to as well"
    assert not record((TALK, 1), (HUSH, 0.4), (SOFT, 0.2), (HUSH, 0.04))[0].said_all


def test_pieces_begin_anew():
    r, looks, pieces = record((TALK, 13), (HUSH, 0.8), (TALK, 1), (HUSH, 0.3))
    assert len(pieces) == 1 and pieces[0][1], "the pause that ends a piece has been listened to already"
    assert r.said_all and looks[-1] < 2, "the next one is looked at by itself"
    r, _, pieces = record((TALK, 13), (HUSH, 0.8))
    assert pieces and r.said_all, "nothing was said after the cut, so nobody has to wait"


def test_it_begins_as_the_key_goes_up():
    """And if nothing more was said in the moment after that, it was everything."""
    looks = []

    class Until(Tape):
        def read(self):
            if self.at >= int(RATE * 1.4) * 2 and not self.pressed:
                r.look()
                self.pressed = True
            return super().read()
    for rest, all_of_it in (((HUSH, 0.13),), True), (((TALK, 0.1), (HUSH, 0.03)), False):
        looks.clear()
        tape = Until((HUSH, 0.4), (TALK, 1), *rest)
        tape.pressed = False
        r = audio.Recorder(tape, None, lambda b: None, lambda why: None, on_look=lambda pcm: looks.append(len(pcm) / 2 / RATE), soon=True)
        r._run()
        assert 1.4 <= looks[0] < 1.44 and r.said_all is all_of_it


# --- a dictation ------------------------------------------------------------------------------------------------

class Ears:
    """A client that hears how long a sound is, and takes its time."""

    polisher = "builtin"

    def __init__(self, tmp_path):
        self.config = Config(tmp_path / "c.json")
        self.config.data["project_names"] = False
        self.asked, self.hurried, self.wait, self.pace = [], 0, threading.Event(), localstt.Pace()
        self.wait.set()

    def check(self, warm=False):
        return {}

    def hurry(self):
        self.hurried += 1

    def peek(self, pcm, talk, wanted):
        if not wanted():
            return None
        self.asked.append(("peek", len(pcm)))
        self.wait.wait(5)
        return f"heard {len(pcm)}"

    def transcribe(self, pcm, talk="", over=None):
        self.asked.append(("all", len(pcm), bool(talk)))
        return f"heard {len(pcm)}"

    checked, thinks_ahead, quick, short_s, short_pieces = True, False, "", 8, False

    def clean(self, raw, *a):
        return raw, False

    def clean_ahead(self, halt, *about):
        return self.clean(*about)


@pytest.fixture
def talk(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "voice", lambda pcm, own=(), least=5: True)  # the sound here is made of nothing
    ears, got = Ears(tmp_path), {}
    there = threading.Event()
    s = engine.Session(ears, None, Personal(), [], lambda s, result: (got.update(result), there.set()))
    s.start()

    def until(what, seconds=3):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not what():
            time.sleep(0.005)
        return what()

    def text():
        assert there.wait(5)
        return got["text"]
    s.until, s.text, s.ears = until, text, ears
    return s


def test_what_was_heard_in_advance_counts_if_it_was_everything(talk):
    talk.look(b"a" * 1000)
    assert talk.until(lambda: talk._ahead)
    talk.finish(b"a" * 1200, time.monotonic(), said_all=True)
    assert talk.text() == "heard 1000" and talk.ears.asked == [("peek", 1000)], "nothing is heard twice"


def test_and_not_if_something_came_after_it(talk):
    talk.look(b"a" * 1000)
    assert talk.until(lambda: talk._ahead)
    talk.finish(b"a" * 1600, time.monotonic(), said_all=False)
    assert talk.text() == "heard 1600" and talk.ears.asked[-1] == ("all", 1600, True) and talk.ears.hurried == 1


def test_one_that_is_still_going_on_is_waited_for_if_it_is_everything(talk):
    talk.ears.wait.clear()
    talk.look(b"a" * 1000)
    assert talk.until(lambda: talk._hearing)
    talk.finish(b"a" * 1200, time.monotonic(), said_all=True)
    assert talk.ears.hurried == 0
    talk.ears.wait.set()
    assert talk.text() == "heard 1000" and len(talk.ears.asked) == 1


def test_an_older_look_is_never_taken_for_the_newest(talk):
    talk.ears.wait.clear()
    talk.look(b"a" * 1000)
    assert talk.until(lambda: talk._hearing)
    talk.look(b"a" * 2000)  # more was said, and nobody has listened to it yet
    talk.finish(b"a" * 2200, time.monotonic(), said_all=True)
    assert talk.ears.hurried == 1, "the running one is of no use any more"
    talk.ears.wait.set()
    assert talk.text() == "heard 2200"


def test_pieces_are_kept_apart(talk):
    talk.look(b"a" * 1000)
    assert talk.until(lambda: talk._ahead)
    talk.feed(b"a" * 1100, said_all=True)
    talk.finish(b"b" * 500, time.monotonic(), said_all=True)  # it's quiet since the last look, but that was at the piece before
    assert talk.text() == "heard 1000 heard 500"


def test_a_cancelled_one_stops_at_once(talk):
    talk.ears.wait.clear()
    talk.look(b"a" * 1000)
    assert talk.until(lambda: talk._hearing)
    talk.abandon()
    assert talk.ears.hurried == 1
    talk.ears.wait.set()
    talk.join(3)
    assert not talk.is_alive() and len(talk.ears.asked) == 1


# --- the helper process ---------------------------------------------------------------------------------------

@pytest.fixture
def slow(tmp_path, monkeypatch):
    """The real helper with a stand-in for ONNX Runtime, whose encoder needs a second for each second of sound, and can be stopped."""
    (tmp_path / "onnxruntime.py").write_text(
        "import time\nimport numpy as np\n"
        "class SessionOptions: pass\n"
        "class RunOptions: terminate = False\n"
        "class I: shape = (1, 1, 1, 1024, 1)\n"
        "class InferenceSession:\n"
        "    def __init__(self, path, *a, **k): self.encoder = 'encoder' in path\n"
        "    def get_inputs(self): return [I, I]\n"
        "    def run(self, _, x, options=None):\n"
        "        if self.encoder:\n"
        "            end = time.monotonic() + x['mel'].shape[2] / 100\n"
        "            while time.monotonic() < end:\n"
        "                time.sleep(0.005)\n"
        "                if options and options.terminate: raise RuntimeError('stopped')\n"
        "            return np.zeros(1), np.zeros(1)\n"
        "        logits = np.zeros((1, x['tokens'].shape[1], 20), np.float32)\n"
        "        logits[0, :, 9 if x['offset'] == 0 else 3] = 1\n"
        "        return logits, x['in_n_layer_self_k_cache'], x['in_n_layer_self_v_cache']\n")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(tmp_path), os.getcwd()]))
    monkeypatch.setenv("SOTTO_MODELS", str(tmp_path))
    d = tmp_path / localstt.MODELS["cohere"]["folder"]
    d.mkdir()
    for part in ("encoder", "decoder"):
        (d / f"cohere-{part}.int8.onnx").write_text("")
    names = ["\u2581", "<|startofcontext|>", "<|startoftranscript|>", "<|endoftext|>", "<|pnc|>", "<|clean|>", "<|verbatim|>", "<|en|>", "<|unklang|>", "\u2581yes"]
    (d / "tokens.txt").write_text("\n".join(f"{t} {i}" for i, t in enumerate(names)), encoding="utf-8")
    r = localstt.Recognizer()
    yield r
    r.stop()


def test_the_model_can_be_stopped_for_something_more_important(slow):
    second, got = b"\1\0" * RATE, []
    assert slow.transcribe("cohere", second, "en") == "yes"
    t = threading.Thread(target=lambda: got.append(slow.peek("cohere", second * 20, "en", False, "a", lambda: True)))
    t.start()
    while not slow._peeking:
        time.sleep(0.01)
    time.sleep(0.2)
    begun = time.monotonic()
    slow.hurry()
    assert slow.transcribe("cohere", second, "en", talk="a") == "yes"
    assert time.monotonic() - begun < 4, "it didn't wait for twenty seconds of listening"
    t.join(1)
    assert got == [None]
    slow.hurry()  # nothing is going on
    assert slow.peek("cohere", second, "en", False, "b", lambda: False) is None, "not needed any more"
    assert slow.peek("cohere", second, "en", False, "b", lambda: True) == "yes"


def test_a_stop_that_comes_too_late_does_no_harm(slow):
    second = b"\1\0" * RATE
    slow.load("cohere")
    slow._pipe.send_bytes(localstt._STOP)
    assert slow.transcribe("cohere", second, "en") == "yes"


def test_the_larger_model_always_hears_the_whole_piece(monkeypatch):
    """Nothing of what was heard before goes into the next question: neither from an earlier look at this piece, nor from another dictation."""
    r, asked = localstt.Recognizer(), []
    monkeypatch.setattr(r, "_server", lambda name: None)
    monkeypatch.setattr(r, "_transcribe", lambda s, name, pcm, language: asked.append((name, pcm, language)) or f"words {len(asked)}")
    a, b = b"\0\0" * RATE, b"\1\0" * RATE
    assert r.peek("cohere-2b", a, "en", False, "1-0", lambda: True) == "words 1" and r.peek("cohere-2b", a, "en", False, "1-0", lambda: False) is None
    assert r.transcribe("cohere-2b", a + b, "en", talk="1-0") == "words 2" and r.transcribe("cohere-2b", b, "en", talk="1-0") == "words 3"
    assert asked == [("cohere-2b", a, "en"), ("cohere-2b", a + b, "en"), ("cohere-2b", b, "en")]


def test_words_never_move_from_one_dictation_into_the_next(tmp_path):
    """The name of a piece was the address of its session in memory. The next session often gets the same one, and began with the words of the one before."""
    names, ears = [], Ears(tmp_path)
    ears.peek = lambda pcm, talk, wanted: names.append(talk) or "heard"
    for _ in range(60):
        there = threading.Event()
        s = engine.Session(ears, None, Personal(), [], lambda *a, there=there: there.set())
        s.look(b"\0\0" * RATE)
        s.start()
        end = time.monotonic() + 3
        while time.monotonic() < end and not s._ahead:
            time.sleep(0.001)
        s.finish(b"\0\0" * RATE * 2, 0.0)
        assert there.wait(5)
        s.join()
        del s
    assert len(names) == len(set(names)) == 60


@pytest.mark.parametrize(("words", "voice", "kept"), [("Woo!", False, ""), ("Oh yeah.", False, ""), ("Yes.", True, "Yes."),
                                                      ("A whole sentence without any pitch.", False, "A whole sentence without any pitch.")])
@pytest.mark.parametrize("editing", [False, True])
def test_what_a_model_makes_up_from_silence_is_not_written(tmp_path, monkeypatch, words, voice, kept, editing):
    monkeypatch.setattr(audio, "voice", lambda pcm, own=(), least=5: voice)
    ears, got, there = Ears(tmp_path), {}, threading.Event()
    monkeypatch.setattr(ears, "transcribe", lambda pcm, talk="", over=None: words)
    monkeypatch.setattr(ears, "edit", lambda instruction, *a: f"done: {instruction}", raising=False)
    s = engine.Session(ears, None, Personal(), [], lambda s, result: (got.update(result), there.set()), editing)
    s.selected.set()
    s.start()
    s.finish(bytes(RATE), time.monotonic())
    assert there.wait(5) and got["text"] == (f"done: {kept}" if editing and kept else kept)


def test_a_check_that_fails_never_costs_a_word(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "voice", lambda pcm, own=(), least=5: 1 / 0)
    ears, got, there = Ears(tmp_path), {}, threading.Event()
    monkeypatch.setattr(ears, "transcribe", lambda pcm, talk="", over=None: "Yes.")
    s = engine.Session(ears, None, Personal(), [], lambda s, result: (got.update(result), there.set()))
    s.start()
    s.finish(bytes(RATE), time.monotonic())
    assert there.wait(5) and got.get("text") == "Yes."


# --- cleaning up in advance ------------------------------------------------------------------------------------

@pytest.fixture
def thinker(tmp_path, monkeypatch):
    """A clean-up that takes 0.3 seconds, and words that are what the sound says: each second of it is a word."""
    monkeypatch.setattr(audio, "voice", lambda pcm, own=(), least=5: True)
    ears, got, there = Ears(tmp_path), {}, threading.Event()
    ears.thinks_ahead, ears.cleaned, ears.halted = True, [], []
    say = lambda pcm: " ".join(f"w{i}" for i in range(len(pcm) // (RATE * 2))) + "."  # noqa: E731
    ears.transcribe = lambda pcm, talk="", over=None: say(pcm)
    ears.peek = lambda pcm, talk, wanted: say(pcm) if wanted() else None

    def clean(raw, *a, halt=None):
        ears.cleaned.append(raw)
        for _ in range(30):
            time.sleep(0.01)
            if halt and halt.is_set():
                ears.halted.append(raw)
                return None
        return raw.upper(), True
    ears.clean, ears.clean_ahead = clean, lambda halt, raw, *a: clean(raw, halt=halt)
    s = engine.Session(ears, None, Personal(), [], lambda s, result: (got.update(result), there.set()))
    s.start()
    s.ears, s.got, s.there = ears, got, there
    return s


def sound(seconds):
    return bytes(int(RATE * 2 * seconds))


@to_the_moment
def test_the_text_is_ready_when_the_key_goes_up(thinker):
    thinker.look(sound(3))
    time.sleep(0.5)
    begun = time.monotonic()
    thinker.finish(sound(3), begun, said_all=True)
    assert thinker.there.wait(2) and time.monotonic() - begun < 0.12, "nothing was left to do"
    assert thinker.got["text"] == "W0 W1 W2." and thinker.ears.cleaned == ["w0 w1 w2."], "and nothing was done twice"


@to_the_moment
def test_one_that_is_halfway_is_waited_for(thinker):
    thinker.look(sound(3))
    time.sleep(0.15)
    begun = time.monotonic()
    thinker.finish(sound(3), begun, said_all=True)
    assert thinker.there.wait(2) and time.monotonic() - begun < 0.3 and thinker.ears.cleaned == ["w0 w1 w2."]


def test_somebody_who_goes_on_talking_gets_all_of_it(thinker):
    thinker.look(sound(3))
    time.sleep(0.1)
    thinker.look(sound(5))  # the next pause
    time.sleep(0.1)
    thinker.finish(sound(7), time.monotonic())
    assert thinker.there.wait(3) and thinker.got["text"] == "W0 W1 W2 W3 W4 W5 W6."
    assert thinker.ears.halted == ["w0 w1 w2.", "w0 w1 w2 w3 w4."], "what is out of date is given up at once"


@to_the_moment
def test_finished_sentences_are_not_cleaned_twice(thinker, monkeypatch):
    """A sentence that more follows in the same breath is complete. Only what comes after it is left when the key goes up."""
    first, more, last = "We should show the new page to everybody on the team today.", "Then we look at it", "Then we look at it again on Monday."
    said = iter([f"{first} {more}", f"{first} {last}"])
    thinker.client.peek = lambda pcm, talk, wanted: next(said)
    thinker.client.transcribe = lambda pcm, talk="", over=None: f"{first} {last}"
    thinker.look(sound(5))
    time.sleep(0.9)
    begun = time.monotonic()
    thinker.finish(sound(7), begun)
    assert thinker.there.wait(2) and time.monotonic() - begun < 0.5, "one of them was ready"
    assert thinker.got["text"] == f"{first} {last}".upper() and thinker.ears.cleaned.count(first) == 1


def test_a_long_dictation_is_cleaned_up_while_it_goes_on(thinker):
    """With each new sentence, all of the ones before it were done anew, and the last time after the key had gone up."""
    a, b, c = "We should show the new page to everybody on the team today.", "Then we have to look at the old one again as well before Monday comes.", "And it has to be green on the phone, too."
    said = iter([f"{a} {b[:20]}", f"{a} {b} {c[:22]}", f"{a} {b} {c}"])
    thinker.client.peek = lambda pcm, talk, wanted: next(said)
    for n in (5, 9, 12):
        thinker.look(sound(n))
        time.sleep(0.9)
    begun = time.monotonic()
    thinker.finish(sound(12), begun, said_all=True)
    assert thinker.there.wait(2) and time.monotonic() - begun < 0.3 and thinker.got["text"] == f"{a} {b} {c}".upper()
    assert [thinker.ears.cleaned.count(x) for x in (a, b, c)] == [1, 1, 1]


def test_what_was_begun_without_the_open_project_makes_way(thinker):
    thinker.look(sound(3))
    time.sleep(0.1)
    thinker.project = object()  # found in the meantime
    thinker.finish(sound(3), time.monotonic(), said_all=True)
    assert thinker.there.wait(3) and thinker.ears.halted == ["w0 w1 w2."] and thinker.ears.cleaned == ["w0 w1 w2."] * 2


def test_words_from_a_server_dont_wait_for_the_project(tmp_path, monkeypatch):
    monkeypatch.setattr(audio, "voice", lambda pcm, own=(), least=5: True)
    monkeypatch.setattr(engine.project, "of_terminal", lambda *a, **k: time.sleep(3))
    ears, there = Ears(tmp_path), threading.Event()
    ears.config.data.update(stt_source="server", project_names=True)
    s = engine.Session(ears, {"class": "ghostty", "title": "", "pid": 1}, Personal(), [], lambda *a: there.set())
    s.start()
    s.finish(bytes(RATE), time.monotonic())
    assert there.wait(1.5)


def test_a_cancelled_dictation_stops_thinking(thinker):
    thinker.look(sound(3))
    time.sleep(0.1)
    thinker.abandon()
    time.sleep(0.2)
    assert thinker.ears.halted == ["w0 w1 w2."] and not thinker.got


@to_the_moment
def test_scratch_that_is_done_anew(thinker, monkeypatch):
    monkeypatch.setattr(engine, "BLOCK_WORDS", 3)
    thinker.feed(sound(4))
    time.sleep(0.4)
    assert thinker._blocks
    monkeypatch.setattr(engine.text, "depends_on_previous", lambda *t: True)
    thinker.look(sound(2))
    time.sleep(0.1)
    thinker.finish(sound(2), time.monotonic(), said_all=True)
    assert thinker.there.wait(3) and thinker.got["text"] == "W0 W1 W2 W3. W0 W1." and len(thinker._blocks) == 1


def test_a_slow_disk_or_server_holds_no_words_up(tmp_path, monkeypatch):
    """Which project is open, and whether the clean-up server is there: that used to come before the first word was heard."""
    monkeypatch.setattr(audio, "voice", lambda pcm, own=(), least=5: True)
    ears, got, there = Ears(tmp_path), {}, threading.Event()
    ears.check = lambda warm=False: time.sleep(4)
    s = engine.Session(ears, None, Personal(), [], lambda s, result: (got.update(result), there.set()))
    begun = time.monotonic()
    s.start()
    s.finish(bytes(RATE), begun)
    assert there.wait(5) and time.monotonic() - begun < 1 and got["text"]


# --- a large model for the long part, a quick one for the end ---------------------------------------------------

@pytest.fixture
def pair(thinker, monkeypatch):
    ears, heard = thinker.ears, []
    ears.quick, ears.quick_is_ready, ears.thinks_ahead, ears.short_s = "quick", True, False, 3
    monkeypatch.setattr(engine, "LARGE_S", 1)
    n = lambda pcm: len(pcm) // (RATE * 2)  # noqa: E731

    def large(pcm, talk="", over=None):
        heard.append(("large", n(pcm)))
        time.sleep(0.5)
        heard.append(("large done", n(pcm)))
        return f"large{n(pcm)}"

    def quickly(pcm):
        heard.append(("quick", n(pcm)))
        time.sleep(0.05)
        return f"quick{n(pcm)}"
    ears.transcribe, ears.transcribe_quickly, ears.clean, thinker.heard = large, quickly, lambda raw, *a: (raw, False), heard
    ears.peek_quickly = lambda pcm, wanted: quickly(pcm) if wanted() else None
    return thinker


def test_the_large_one_hears_what_there_is_time_for(pair):
    pair.feed(sound(12))
    time.sleep(0.8)
    begun = time.monotonic()
    pair.finish(sound(9), begun)
    assert pair.there.wait(2) and pair.got["text"] == "large12 quick9" and time.monotonic() - begun < 0.25


def test_nobody_waits_for_the_large_one_once_the_key_is_up(pair):
    pair.feed(sound(12))
    pair.feed(sound(10))
    time.sleep(0.15)  # it's in the middle of the first
    begun = time.monotonic()
    pair.finish(sound(8), begun)
    assert pair.there.wait(2) and pair.got["text"] == "quick12 quick10 quick8" and time.monotonic() - begun < 0.45


def test_the_large_one_may_finish_if_it_is_nearly_done(pair):
    pair.ears.pace.sample_ms = 290  # that makes half a second for twelve, as it takes here
    pair.feed(sound(12))
    time.sleep(0.45)
    pair.finish(sound(8), time.monotonic())
    assert pair.there.wait(2) and pair.got["text"] == "large12 quick8"


def test_a_few_words_get_the_large_one(pair):
    pair.finish(sound(2), time.monotonic())
    assert pair.there.wait(2) and pair.got["text"] == "large2"


def test_a_large_one_that_is_late_is_not_waited_for(pair, monkeypatch):
    """On a busy computer it took two seconds for two words. Then a few words that are nearly as right are better."""
    monkeypatch.setattr(engine, "LARGE_S", 0.2)
    begun = time.monotonic()
    pair.finish(sound(2), begun)
    assert pair.there.wait(2) and pair.got["text"] == "quick2" and time.monotonic() - begun < 0.4


def test_nor_is_a_look_that_is_late(pair, monkeypatch):
    monkeypatch.setattr(engine, "LARGE_S", 0.2)
    pair.ears.peek = lambda pcm, talk, wanted: time.sleep(1) or "large, much later"
    pair.look(sound(2))
    time.sleep(0.05)
    begun = time.monotonic()
    pair.finish(sound(2), begun, said_all=True)
    assert pair.there.wait(2) and pair.got["text"] == "quick2" and time.monotonic() - begun < 0.4


@to_the_moment
def test_a_newer_look_breaks_the_older_one_off(thinker):
    """People pause in the middle of a sentence. What was begun there is out of date at the next pause."""
    ears, over = thinker.ears, threading.Event()
    ears.short_pieces, ears.hurry = True, over.set

    def peek(pcm, talk, wanted):
        ears.asked.append(len(pcm))
        if over.wait(1.8 if len(ears.asked) == 1 else 0.02):  # nobody could take that for a slow computer
            over.clear()
            return None
        return f"heard {len(pcm)}"
    ears.peek = peek
    begun = time.monotonic()
    thinker.look(sound(1))
    time.sleep(0.05)
    thinker.look(sound(2))
    time.sleep(0.1)
    thinker.finish(sound(2) + bytes(3200), time.monotonic(), said_all=True)
    assert thinker.there.wait(2) and thinker.got["raw"] == f"heard {len(sound(2))}" and time.monotonic() - begun < 1.2 and len(ears.asked) == 2


def test_that_it_will_be_late_is_known_beforehand(pair):
    """Somebody waited half a second for the large one, and then for the quick one as well."""
    for _ in range(4):
        pair.ears.pace.took(3, 2.0)
    begun = time.monotonic()
    pair.finish(sound(2), begun)
    assert pair.there.wait(2) and pair.got["text"] == "quick2" and time.monotonic() - begun < 0.2 and ("large", 2) not in pair.heard


def test_a_large_one_that_is_slow_right_now_isnt_even_asked(pair):
    """It can't be interrupted while it takes in the sound, and both share one graphics chip."""
    pair.ears.peek = lambda pcm, talk, wanted: pair.heard.append(("large", 2)) or "large2"
    pair.look(sound(2))
    time.sleep(0.1)
    for _ in range(4):
        pair.ears.pace.took(3, 2.0)
    pair.look(sound(3))
    time.sleep(0.15)
    pair.finish(sound(3), time.monotonic(), said_all=True)
    assert pair.there.wait(2) and pair.got["text"] == "quick3" and pair.heard == [("large", 2), ("quick", 3)]


def test_how_quick_it_is_right_now(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(localstt.time, "monotonic", lambda: now[0])
    p = localstt.Pace()
    p.sample_ms = 400
    assert 0.35 < p.expects(6) < 0.45 and p.expects(2) < p.expects(5)
    for _ in range(5):
        p.took(6, 1.2)
    assert 1.1 < p.expects(6) < 1.25
    now[0] += 300
    assert p.expects(6) < 0.41, "that was five minutes ago"
    p.took(6, 100)
    assert p.expects(6) < 1.5, "once doesn't mean much"


def test_one_that_is_still_being_loaded_is_no_help(pair, monkeypatch):
    monkeypatch.setattr(engine, "LARGE_S", 0.2)
    pair.ears.quick_is_ready = False
    pair.finish(sound(2), time.monotonic())
    assert pair.there.wait(2) and pair.got["text"] == "large2"


def test_a_pause_is_listened_to_by_the_quick_one(pair):
    pair.look(sound(7))
    time.sleep(0.2)
    begun = time.monotonic()
    pair.finish(sound(7), begun, said_all=True)
    assert pair.there.wait(2) and pair.got["text"] == "quick7" and time.monotonic() - begun < 0.1 and pair.heard == [("quick", 7)]


def test_a_large_one_that_fails_is_not_passed_over_in_silence(pair):
    def broken(pcm, talk="", over=None):
        raise engine.ServerError("The speech model stopped working")
    pair.ears.transcribe = broken
    pair.feed(sound(12))
    assert not pair.there.wait(0.3), "somebody is still talking"
    pair.finish(sound(2), time.monotonic())
    assert pair.there.wait(2) and pair.got == {"error": "The speech model stopped working"} and len(pair.pcm) == 2
