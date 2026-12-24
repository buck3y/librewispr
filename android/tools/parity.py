"""Writes core/src/sharedTest/resources/sotto/parity.tsv: what the desktop app's own code answers, for the Kotlin tests to match.

Run it from the repository's root after changing sotto/text.py, learn.py, audio.py or localstt.py:

    uv run python android/tools/parity.py [FOLDER]

FOLDER is another copy of the desktop app, when its newest rules aren't in this one yet. Answers to questions that the
desktop app here doesn't know are kept as they are.
"""
import ast
import hashlib
import importlib.util
import json
import random
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(HERE.parent))

import numpy as np  # noqa: E402

from sotto import audio, client, learn, locallm, localstt, text  # noqa: E402
from sotto.learn import Personal, Term  # noqa: E402

try:
    from sotto import bring, jargon, numbers
except ImportError:
    bring = jargon = numbers = None
OUT = HERE / "core/src/sharedTest/resources/sotto/parity.tsv"
rows: list[tuple] = []

PERSON = [Term("llama-swap", uses=6), Term("Ghostty", uses=9), Term("Qwen", uses=12), Term("SilverBullet", uses=4), Term("Cloudflare", ["cloud flair", "club flare"], uses=8),
          Term("Jellyfin", uses=5), Term("Claude Code", uses=20, near={"ask": 6, "terminal": 4, "refactor": 3, "tell": 4}), Term("Kubernetes", uses=2),
          Term("Anoushka", uses=3), Term("Parakeet", uses=3), Term("Tailscale", uses=3, trusted=False), Term("GUI", uses=1), Term("Siobhán", uses=2)]
CONFUSIONS = {("gooey", "GUI"): 2, ("lama swap", "llama-swap"): -2, ("chevron", "Siobhán"): 1}

SAID = """Um so I uh I think the the plan, um, works
I know that that is very very good
Summer umbrellas hum
uh
um, uh, hmm
Er, well, erm, no no no, that is what I I I meant
so so so we we went to the the the shop. Uh, and then, um, we left
The number is 5 5 5 1 1 2 and and that is it
Is it is it done , or not ?  I have   no idea
Mhm. Yeah yeah, that's that's fine
Eu tenho um carro
Wir treffen uns um acht, er kommt auch
Nous nous voyons demain
Je vous vous dis
J'ai um rendez-vous à midi
Él dijo que no no quería
Hum, je ne sais pas
um tak
okay
Sounds good
It’s a test, um, of the the quotes
restart Lama swap on the rig and open Ghosty
ask why Quen is slow, and check the cloudflare tunnel for jelly fin
the Cooper Netties cluster is down, tell Anushka hello
is tail scale up, and Quen's logs
There's no silver bullet for this
The clouds were flaring over the lot
I sent the code to the cloud
Can you swap the llama photo
When I went to the queen's house
A ghost of a chance
Open ~/.config/ghostty/config
Go to https://jellyfin.org/docs or mail quen@example.com
Run qwen_serve --qwen, see github.com/ghostty and C:\\qwen\\x
open tilde slash dot config slash ghostty slash config in ghostty
I like ghostty. And qwen, too
put it in silver bullet later
ask cloud code to refactor the terminal
our cloud code runs in Frankfurt
the Club flare and CLOUDFLARE tunnel
the gooey is broken
a Lama swap meet
chevron is late, and Siobhán's early, and Shivaun too
Parakeets are birds, and a parakeet is a model
Kubernetes' logs and kubernetes’s pods""".split("\n")

EDITS = [("Ask cloud code to fix the gooey today", "Ask Claude Code to fix the GUI tomorrow"), ("See you on Tuesday then", "See you on Friday then"),
         ("It was good", "It was absolutely wonderful"), ("restart lama swap now please", "restart llama-swap now please"), ("tell anushka and shivaun", "tell Anoushka and Siobhán"),
         ("the cooper netties cluster", "the Kubernetes cluster"), ("", "new words"), ("same same", "same same"), ("I red the book their", "I read the book there"),
         ("open ghosty and then ghosty again", "open Ghostty and then Ghostty again"), ("one two three four five", "five four three two one")]


def pcm_of(path) -> bytes:
    with wave.open(str(path)) as w:
        return w.readframes(w.getnframes())


def digest(lines) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


NEWER = {"clean", "number", "rules", "snippets", "blocks", "depends", "join", "request", "plausible", "lost", "invented", "tidy", "bring", "take", "relevant", "ask"}
NUMBERS = """zero one two three four five six seven eight nine ten eleven twelve thirteen fifteen nineteen twenty thirty forty fifty eighty ninety hundred hundred thousand million billion
oh oh o point point and and to from between at at by until around it's percent percent dollars dollars euros dollar cents cents am pm pm a p m k dash dash first second third fifth tenth dot dot dot zero one ninety a a hundred bills people's
meet call lunch tomorrow in in in of the number phone zip password pixels by fours eighties hundreds 1990 store tree
twentieth May March June the the of port error code room version page Q python Python number flight step people pixels errors requests clip minutes I not 3 30 16 4,500 2.5 $5 24""".split()
SPOKEN = """it'll be about eighty dollars to fix|sixteen dollars and fifty cents|two point three million euros, up eleven percent|compared to Q three.|between eleven pm and one am UTC
around two fifteen am to three thirty am|My number is five five five dash zero one four two|five five five two three four nine eight seven six|a four oh three or five hundred error|port eight zero eighty
Python three eleven|back in nineteen eighty four|on May twenty second, the|until the twentieth, no wait the twenty third|support is twenty four seven|a hundred percent|a twenty second clip
in ten fifteen minutes|v2.1.3 and 10.0.0.1|Sector Twenty Two has twenty two people|one billion two million three hundred thousand and five|Ich habe twenty two gesagt und dann nichts mehr|twenty-two thirty-five
one eight hundred five five five oh one nine nine|he's twenty one, she's nineteen|the café has forty two seats|½ of twenty|at twelve oh five pm sharp|five k a month|a hundred and ten thousand k""".replace("\n", "|").split("|")
OPENERS = """Okay, so can you send it?|So I was thinking we wait.|okay so we need chairs|Alright, so the invoice is late.|Okay, can you look at this?|Well, so what if we stop?|Right, okay, so we need chairs.
Okay, I'll do it.|So that's why it failed.|So much for that.|Oh no, not again.|Okay.|Sofia can do it.|So long, and thanks.|so théo is here|So I'm late|Um, so, the plan|And so we went|so|""".replace("\n", "|").split("|")
SNIPPETS = [{"trigger": "my calendar link", "text": "https://cal.example/me"}, {"trigger": "sign off", "text": "Best,\nSam $1 \\ (she)"}, {"trigger": "my link", "text": "x"}, {"trigger": "...", "text": "never"},
            {"trigger": "calendar", "text": "KAL"}, {"trigger": "e-mail", "text": "sam@example.com"}]
WITH_SNIPPETS = """My calendar link.|Book via my calendar link, thanks|my calendar linked|MY - CALENDAR. LINK and my link|sign off|Please sign, off|the calendar and the e mail|e-mail!|nothing here|""".split("|")
CLEANED = [("um meet at three p.m. on tuesday no wait wednesday", "Meet at 3 PM on Wednesday."), ("the cloud flare tunnel", "The Cloudflare tunnel"), ("um uh", ""), ("", ""), ("", "Something"), ("hello there you", ""), ("one two three four", ""),
           ("what's the capital of france", "The capital of France is Paris, a city known for the Eiffel Tower and its museums."), ("write me a poem about the sea", "Waves crash upon golden shores, whispering secrets of ancient tides"),
           ("so today I went to the shop and bought milk and eggs and then I came home and cooked dinner for everyone", "Shopping and cooking."), ("Hi, I'm returning the modem, the router and the power cords.", "Hi, I'm returning the router and the power cords."),
           ("um so can you like send me the the draft you know by friday", "Can you send me the draft by Friday?"), ("let's meet tuesday no wait wednesday at the bakery", "Let's meet Wednesday at the bakery."),
           ("get milk and eggs oh wait we have eggs take that off and call the plumber about the boiler in the basement tomorrow morning first", "Get milk and call the plumber tomorrow morning first."),
           ("we deployed the web socket server", "We deployed the WebSocket server."), ("she sings and sang", "She sings and sang."), ("it costs forty two dollars", "It costs $42."), ("the qwen model’s slow", "The Qwen model's slow `now`"),
           ("scratch that whole thing about the garden and the fence and the neighbour and say we are fine with all of it", "We are fine with it."), ("Sounds good", "Sounds good.")]
ANSWERS = ["<transcript>Hello there.</transcript>", " A plan \u2014 simple. ", "Use `git commit`.", "One. Two.", "Wait...", "Is it?", "1. One\n2. Two.", "ok lol.", "", "a\u2014b", "It's $4.50."]
PHONES = 'heard,typed,kind\narrow,a -> b,snippet\nequals,x = 1,snippet\nzip,94110,snippet\nanswer,yes,snippet\nprya,Priya,word\n"tab","a\tb","snippet"\n'
LISTS = [PHONES, "my phone,+1 555 123 4567\nmy zip code,94110-1234", 'a,"b\n' * 5, "a\rb\rc", '"heard","typed","kind"\n"arrow","a -> b","snippet"\n"prya","Priya","word"\n', "a,3/4/2026\nb,1.2.24 5 PM", "a  =  b", "word" + " " * 400 + "x",
         "Priya\nKubernetes\nMaple Avenue", "- Priya\n* Kubernetes\n3. Maple Avenue", "Priya, Kubernetes, , Maple Avenue", 'phrase,replacement\ncooper netties,Kubernetes\nbtw,by the way\nmy mail,sam@example.com\nPriya,\n',
         "pria -> Priya\npreeya \u2192 Priya\nsign off -> Best,\\nSam", "word,misheard as\nGhostty,ghosty\nXfce,x face", "Priya,true\nTom,false", "Priya,2026-01-02\nTom,2026-01-03", "", "\0\n,,,\n---\n",
         "This is a whole sentence that somebody pasted by mistake.", '\ufeff"heard","typed"\r\n"a ""quoted"" one","two\nlines"\r\n"x, y","z"\r\n', "a = b\nc => d\n\ne\tf", "one,two\nthree", '"open\nquote', 'a,"b"c,d\n1,2,3',
         "lama swap,llama-swap\nLAMA SWAP,llama-swap\nllama-swap,llama-swap", "word\nApple\nPear", "Term\nTo", "Jos\u00e9 -> Jos\u00e9\njose -> Jos\u00e9", "\u2022 Zo\u00eb\n1) Bj\u00f6rk", "heard,typed,starred\nzoey,Zo\u00eb,true\nomw,on my way!,false", "https://a.example,link\nb,c/d"]


def sentences(name: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Every text in one of the desktop app's test files, above all those that must stay as they are, and every pair of texts."""
    tree = ast.parse((Path(localstt.__file__).parents[1] / "tests" / f"{name}.py").read_text(encoding="utf-8"))
    texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    pairs = [tuple(e.value for e in n.elts) for n in ast.walk(tree) if isinstance(n, ast.Tuple) and len(n.elts) == 2 and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in n.elts)]
    pairs += [(n.args[0].value, n.args[1].value) for n in ast.walk(tree) if isinstance(n, ast.Call) and len(n.args) > 1 and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in n.args[:2])]
    return texts, pairs


class NoModel(client.Client):
    """The desktop app when it has no clean-up model."""
    polisher = ""

    def __init__(self):
        self.config = {"style_notes": {}, "tool_names": True}


class WithModel(client.Client):
    """The desktop app with its clean-up model. It only remembers what it was asked."""
    polisher, _polish_model = "builtin", "text-edit-0.8b"

    def __init__(self):
        self.config = {"style_notes": {}, "tool_names": True}

    def polish(self, raw, category, style, words, before="", hints=()):
        got = text.tuned_messages(raw, category, style, words, hints)
        self.asked = got[0]["content"], got[1]["content"], len(raw.split()) * 3 + 80


def evaluation() -> None:
    """The clean-up cases of evals/cleanup.py, for the test on a phone. Read without running it: it would look for a model."""
    names = {"Personal": lambda terms: [t.word for t in terms], "Term": Term}
    for step in ast.parse((Path(localstt.__file__).parents[1] / "evals/cleanup.py").read_text(encoding="utf-8")).body:
        if isinstance(step, ast.Assign) and getattr(step.targets[0], "id", "") in ("ME", "CASES"):
            exec(compile(ast.Module([step], []), "cleanup.py", "exec"), names)
    rows.append(("mine", "|".join(names["ME"])))
    for name, category, style, said, must, must_not in names["CASES"]:
        rows.append(("eval", name, category, style, said, json.dumps(must), json.dumps(must_not)))
    if numbers:
        for name, category, style, said, must, must_not in names["CASES"]:  # exactly what the model is asked, for tools/writer.py
            asking = WithModel()
            asking.clean(said, category, style, Personal([Term(w, uses=3) for w in names["ME"]]))
            rows.append(("ask", name, *asking.asked, style, json.dumps(must), json.dumps(must_not)))


TALK = """okay|so|Okay,|So|right|Right,|well|oh|Oh,|and|and,|but|yeah|Yeah.|so, yeah|I mean|i mean,|like|like,|um|uh,|er|ER|uh-oh|hmm.|hi|Hey Tom,|good morning|do|did|can|far|much|I|we|they|it's|he|the|the|a|to|I'm|my|my|our|or
for|three|a couple|maybe|about|really|underscore|underscore|dot|dot|csv|js|env|file|function|named|list|guest|config|edit|names|first|today|just|quick note|Github|cube control|engine x|config|docker file|pie test|type script|sql
Quen|cloud code|Laura|laura|adapter|run|install|npm|.|.|,|?|!|-|:|café|is|was|that|made|thing|people|months""".replace("\n", "|").split("|")


BEGIN = """|Okay, so |okay so |So |so, |So, |Right so |Right, okay, so |Well, so |Alright. so |And so |Yeah so |Oh, |Hey Tom, so |hi, okay, so |Good morning Jo Ann, so |Morning, so |Hello so, so |So hi Fatima, |So Tom,|so quick note, |So a quick question |so first |Um, so |Okay, """.split("|")
SUBJECT = "I|we|they|it's|he|the plan|can you|could we|do|did they|do I|so|far|much|there|what if|what|how long|when we|let's|please|make|my brother|I'm|you|Tom|am|is|sorry|good|the end|write|open".split("|")
LINK = """. Oh and |. Okay, so |. So okay, |. So yeah, |, and oh right, | and, oh, |, but oh |, so yeah|, so, yeah.|, so yeah, | and I mean, | but I mean | because, i mean |. And oh, right, |: okay so |\\nSo okay |. Yeah so |, like maybe |, like, about |, like I can |. |, | and the the | um, | uh-oh | to the ER | er, | and and | or, or | it's it's | I I | we're we're-| a a-b| """.split("|")
AMOUNT = "for like three weeks|takes like, a couple hours|at like 5|is like two of the|has like, two other|cost, like, maybe ten|than like really|need like one different|with like super|in like 90 days|was like a mother|like 3".split("|")
FILES = """guest underscore list dot csv|{a} underscore {b} dot py|{a} underscore {b} underscore {c} column|the function {a} underscore {b}|a file called {a} underscore {b}|{a} dot json|{a} dot {b} dot com|edit dot js|dot env|dot env dot local|{a} underscore instead
{a} underscore|the {a} underscore {b}|variable named the underscore {b}|{a}-{b} dot tsx files|/{a} dot py|{a} dot PY|class {a} Underscore {b}|{a} dot net|save {a} underscore {b} dot md, then""".replace("\n", "|").split("|")


def talking(dice, little) -> str:
    """A sentence that the rules for fillers and file names have to think about."""
    def few() -> str:
        return " ".join(dice.choice(little) for _ in range(dice.randint(0, 5)))
    out = dice.choice(BEGIN) + dice.choice(SUBJECT) + " " + few()
    for _ in range(dice.randint(0, 3)):
        out += dice.choice(LINK) + dice.choice([dice.choice(SUBJECT), dice.choice(AMOUNT), dice.choice(FILES).format(a=dice.choice(little), b=dice.choice(little), c=dice.choice(little)), ""]) + " " + few()
    return out.replace("\\n", "\n").strip()


def newer(dice, said, everyday) -> None:
    if (vectors := Path(localstt.__file__).parents[1] / "docs/sync-vectors.json").exists():
        (HERE / "core/src/sharedTest/resources/sotto/sync-vectors.json").write_bytes(vectors.read_bytes())
    (HERE / "core/src/main/resources/sotto/tools-en.txt").write_bytes((Path(jargon.__file__).parent / "data/tools-en.txt").read_bytes())
    alone, person = NoModel(), Personal(PERSON, CONFUSIONS)
    texts, pairs = [], list(CLEANED)
    for name in ("test_numbers", "test_text", "test_jargon"):
        got = sentences(name)
        texts += got[0]
        pairs += got[1]
    soup = []
    for _ in range(1500):
        words = [dice.choice(TALK) if dice.random() < 0.8 else dice.choice(everyday) for _ in range(dice.randint(2, 12))]
        soup.append("".join(w + (" " if dice.random() < 0.93 else dice.choice(["", ". ", ", ", "\n", "-"])) for w in words).strip())
    soup += [talking(dice, everyday[:250]) for _ in range(1500)]
    many = "Okay, so um at three thirty pm ghosty costs eighty dollars and and that is it. "
    for s in dict.fromkeys([*texts, *SPOKEN, *OPENERS, *SAID, *said[:200], *soup, many * 12, "the " * 300 + "end", "the the- the the the-"]):
        got = (numbers.write(s), text.quick_clean(s), text.drop_fillers(s), text.drop_fillers(s, False), text.drop_opener(s), text.spelled(s), jargon.fix(s, ["Deep Seek", "Qwen"]),
               text.expand_snippets(alone.clean(s.strip(), "other", "formal", person)[0], SNIPPETS), text.expand_snippets(alone.clean(s.strip(), "prompts", "formal", person)[0], SNIPPETS))
        rows.append(("rules", s, *("=" if a == s else a for a in got), text.needs_llm(s, "formal"), text.depends_on_previous(s)))  # "=": nothing changes
    for s in SPOKEN:
        rows.append(("number", s, "Sector Twenty Two|x|7", numbers.write(s, ["Sector Twenty Two", "x", "7"])))
    for _ in range(2500):
        words = [dice.choice(NUMBERS) if dice.random() < 0.85 else dice.choice(everyday) for _ in range(dice.randint(1, 10))]
        s = "".join(w + dice.choice([" "] * 14 + ["-", ", ", ". ", "  "]) for w in words).strip()
        rows.append(("number", s, "", numbers.write(s)))
    for s in ("Scratch that, six thousand", "Um, no wait, Thursday", "And third, snacks", "Nobody came", "number two is late", "Lastly we go", "last week", "new paragraph hello", "Then I talked to Mike", "Noel came", "- no. 4"):
        rows.append(("depends", s, text.depends_on_previous(s)))
    for s in WITH_SNIPPETS:
        rows.append(("snippets", s, text.expand_snippets(s, SNIPPETS)))
    long = " ".join(f"This is sentence number {i} of a long talk{dice.choice('.?!')}" for i in range(90))
    for s in (long, "word " * 700, "short", "", "a b. " * 200 + "word " * 300):
        rows.append(("blocks", s, "|".join(text.blocks(s))))
    for parts in (["One.", "", "Two."], ["Buy:\n1. Milk\n2. Eggs", "Then go home."], ["Intro", "- a\n- b", "c"], ["1. One", "2. Two"], []):
        rows.append(("join", "|".join(parts), text.join(parts)))
    for raw, words, hints, category, style in (("um hello", [], [], "other", "formal"), ("restart lama swap", ["Ghostty", "llama-swap", "Siobh\u00e1n"], ["llama-swap", "Qwen"], "other", "formal"),
                                               ("sounds good", [], [], "chat", "casual"), ("x", ["A"], [], "prompts", "very_casual"), ("y\nz", [], [], "email", "casual"), ("y", [], [], "work", "very_casual")):
        got = text.tuned_messages(raw, category, style, words, [learn.Hint("?", h, 0.5) for h in hints])
        rows.append(("request", raw, "|".join(words), "|".join(hints), category, style, got[0]["content"], got[1]["content"]))
    for raw, clean in dict.fromkeys(pairs):
        rows.append(("plausible", raw, clean, text.plausible(raw, clean, ["Cloudflare"])))
        rows.append(("lost", raw, clean, "|".join(text.lost(raw, clean))))
        rows.append(("invented", raw, clean, "|".join(text.invented(raw, clean))))
    for _ in range(400):
        raw = " ".join(dice.choice(NUMBERS) if dice.random() < 0.4 else dice.choice(everyday) for _ in range(dice.randint(3, 12)))
        clean = " ".join(str(dice.randint(1, 3000)) if dice.random() < 0.1 else w for w in numbers.write(raw).split())
        rows.append(("invented", raw, clean, "|".join(text.invented(raw, clean))))
    for _ in range(200):
        words = dice.choice(said).split()
        clean = " ".join(w for w in words if dice.random() < 0.8)
        raw = " ".join(words[:4] + dice.choice([[], ["no", "wait"], ["I", "mean"], ["make", "it"]]) + words[4:])
        rows.append(("plausible", raw, clean, text.plausible(raw, clean, ["Cloudflare"])))
        rows.append(("lost", raw, clean, "|".join(text.lost(raw, clean))))
    for style in ("formal", "casual", "very_casual"):
        for s in ANSWERS:
            rows.append(("tidy", s, style, text.tidy(s, style)))
    for s in dict.fromkeys(LISTS + sentences("test_bring")[0]):
        got = bring.read(s)
        rows.append(("bring", s, json.dumps(got.words, ensure_ascii=False), json.dumps(got.snippets, ensure_ascii=False), str(got)))
    mine = [{"word": "Kubernetes", "sounds": "cooper netties, cuban eighties"}, {"word": "Priya", "sounds": ""}]
    rows.append(("take", bring.write(mine, [{"trigger": "sign off", "text": 'Best,\nSam "the man"'}, {"trigger": "btw", "text": "by the way"}])))
    p = Personal(PERSON, CONFUSIONS)
    for s in ("open ghostty", "nothing of mine", "a GUI for qwen"):
        rows.append(("relevant", s, "|".join(p.relevant(s, 6)), "|".join(p.relevant(s))))


def main() -> None:
    dice = random.Random(7)
    everyday = list(learn.common())[:3000]
    names = "Ghosty ghostty Quen qwen cloudflare Jellyfin jelly fin lama swap Kubernetes anushka tailscale tail scale cloud code gooey parakeet silver bullet Zorblax Mikkelsen".split()
    said = list(SAID)
    for _ in range(260):
        words = []
        for _ in range(dice.randint(3, 22)):
            words.append(dice.choice(everyday) if dice.random() < 0.8 else dice.choice(names + ["um", "uh", "the", "I", "Um,", "7", "erm"]))
            if dice.random() < 0.1:
                words.append(words[-1])
            if dice.random() < 0.12:
                words[-1] += dice.choice(".,?")
        said.append(" ".join(words))
    p = Personal(PERSON, CONFUSIONS)
    for s in said:
        fixed, hints = p.fix(s)
        rows.append(("fix", s, fixed, "|".join(f"{h.heard}={h.word}={h.sure:.2f}" for h in hints)))
        rows.append(("unusual", s, "|".join(learn.unusual(s))))
    for a, b in EDITS:
        rows.append(("corrections", a, b, "|".join(f"{h}={t}" for h, t in learn.corrections(a, b))))
    words = list(learn.common())
    for w in ["Quen", "Qwen", "Ghostty", "xylophone", "knight", "Siobhán", "psychology", "wrought iron", "tchotchke", "queue", "Łódź"]:
        rows.append(("sound", w, learn.sound(w)))
    rows.append(("all-sounds", digest(learn.sound(w) for w in words)))
    pairs = [(words[i], words[(i * 7919 + 13) % len(words)]) for i in range(0, len(words), 3)] + [(a, b) for a in names for b in names]
    rows.append(("all-alike", digest(f"{learn.alike(learn.sound(a), learn.sound(b)):.6f}" for a, b in pairs)))
    rows.append(("all-everyday", digest(f"{learn.everydayness(w):.6f}" for w in words)))

    # A minute and a half of speech with pauses of different lengths, and how it is cut.
    speech = pcm_of(HERE.parent / "tests/data/speech.wav")
    speech = speech[:len(speech) // 1280 * 1280]
    long = b"".join(speech + b"\0" * (32 * ms) for ms in (100, 700, 260, 0, 400, 80, 1500, 300, 640, 20))
    rows.append(("split", "100,700,260,0,400,80,1500,300,640,20", ",".join(str(len(s)) for s in audio.split(long))))
    levels: list = []

    class Once:
        at = 0

        def read(self):
            self.at += audio.CHUNK
            return speech[self.at - audio.CHUNK:self.at]

        def stop(self):
            pass
        close = stop
    r = audio.Recorder(Once(), lambda _: None, levels.append, lambda _: None)
    r.start()
    r._thread.join()
    for i in range(0, len(levels), 9):
        rows.append(("levels", i, ",".join(f"{v:.4f}" for v in levels[i])))
    for s in (0, 5, 12, 14.9, 15, 24.9, 25, 39.9, 40, 59.9, 60, 90):
        rows.append(("pause", s, audio.Recorder.pause_needed(s)))

    for name, m in localstt.MODELS.items():
        for f, sha in m.get("files", {}).items():
            rows.append(("model", name, m["folder"], m["mb"], m["base"] + f, sha))
        if "archive" in m:
            rows.append(("model", name, m["folder"], m["mb"], m["archive"], m["sha256"]))
    for name, m in locallm.MODELS.items():
        rows.append(("writer", name, m["mb"], m["url"], m["sha256"]))

    evaluation()
    kept, fixes = "", []
    if numbers:
        newer(random.Random(11), said, everyday)
    elif OUT.exists():
        was = OUT.read_text(encoding="utf-8").splitlines(keepends=True)
        kept, fixes = "".join(line for line in was if line.split("\t")[0] in NEWER), [line for line in was if line.startswith("fix\t")]  # amounts were told apart later as well

    def cell(v) -> str:
        return str(v).replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r").replace("\0", "\\0")
    OUT.write_text("".join(fixes.pop(0) if fixes and r[0] == "fix" else "\t".join(map(cell, r)) + "\n" for r in rows) + kept, encoding="utf-8")
    print(len(rows), "answers written", "and the newer rules kept as they were" if kept else "")


if __name__ == "__main__":
    assert np.fft  # the levels need it
    main()
