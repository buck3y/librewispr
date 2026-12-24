"""The finished notes as a page: what writer.py wrote, taken apart into summary, lists and topics, with each slide beside the topic during which
it was shown. The same goes into the Markdown file, with the pictures."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import quote

from .store import clock

_EVERYDAY = set("about after also because been before both does done each every from have here into just more most need needs only other over said same some such than that their them then "
                "there these they this those very what when where which while will with would your".split())
_TIME = re.compile(r"\s*[(\[]((?:\d+:)?\d{1,2}:\d{2}(?: ?[AP]M)?)[)\]]\s*$", re.I)


def _bare(text: str) -> str:
    """Without the marks for bold and code, for text that is shown as it is."""
    return re.sub(r"\*\*|`", "", text)


def seconds(at: str, started: float = 0) -> int:
    """How far into the recording a time is: 12:34, or 2:05 PM when it shows the time of day."""
    if m := re.fullmatch(r"(\d+):(\d+) ?([AP])M", at, re.I):
        day = datetime.fromtimestamp(started)
        return ((int(m[1]) % 12 + 12 * (m[3].upper() == "P")) * 3600 + int(m[2]) * 60 - day.hour * 3600 - day.minute * 60) % 86400
    n = 0
    for part in at.split(":"):
        n = n * 60 + int(part)
    return n


def _topics(written: str, started: float) -> tuple[str, list[dict]]:
    """What stands before the first topic, and the topics. A heading inside a code block isn't one."""
    head: list[str] = []
    topics: list[dict] = []
    code = False
    for line in written.splitlines():
        code ^= line.lstrip().startswith("```")
        if not code and line.startswith("### "):
            title = line[4:].strip()
            at = _TIME.search(title)
            topics.append({"line": line, "title": _TIME.sub("", title), "at": at[1] if at else "", "start": seconds(at[1], started) if at else None, "lines": []})
        else:
            (topics[-1]["lines"] if topics else head).append(line)
    for t in topics:
        t["body"] = "\n".join(t.pop("lines")).strip()
    return "\n".join(head).strip(), topics


def _content(text: str) -> set[str]:
    """The words that say what a text is about, and its numbers. 14th is 14."""
    words = re.findall(r"\w+", re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.lower()))
    return {w for w in words if w.isdigit() or len(w) > 3} - _EVERYDAY


def by_topic(topics: list[dict], slides: list[dict]) -> list[list[dict]]:
    """The slides for each topic: of those that were being talked about while the slide was up, the one that has the most words from it.
    If the words don't tell, the one that was talked about for most of that time."""
    out: list[list[dict]] = [[] for _ in topics]
    starts = [t["start"] if t["start"] is not None else 0 for t in topics]
    about = [_content(f"{t['title']} {t['body']}") for t in topics]
    slides = sorted(slides, key=lambda s: s["start"])
    for i, s in enumerate(slides):
        end = slides[i + 1]["start"] if i + 1 < len(slides) else s["start"] + 600
        nexts = [starts[n + 1] if n + 1 < len(starts) else 1e9 for n in range(len(starts))]
        shared = [min(end, after) - max(s["start"], start) for after, start in zip(nexts, starts)]
        if not shared:
            continue
        # Several topics can begin at the same time, as times are only known by the passage. They share what comes until the next one.
        up = [min(end, next((x for x in starts[n + 1:] if x > start), 1e9)) - max(s["start"], start) for n, start in enumerate(starts)]
        words = _content(s.get("text") or "")
        common = [len(words & a) if t >= 3 else 0 for a, t in zip(about, up)]
        if max(common) >= 3:
            best = common.index(max(common))
            out[next(n for n in range(len(topics)) if starts[n] == starts[best] and common[n] >= 0.6 * common[best])].append(s)
        else:
            out[max(range(len(shared)), key=lambda n: (shared[n], -n))].append(s)
    return out


def page(written: str, slides: list[dict] = (), started: float = 0) -> dict:
    """{"summary", "lists": [{"title", "items": [{"text", "term"}]}], "topics": [{"title", "at", "body", "slides"}]}"""
    head, topics = _topics(written, started)
    summary, lists = [], []
    for block in re.split(r"\n{2,}", head):
        name = re.fullmatch(r"\*\*(.+?)\*\*", block.strip())
        if name:
            lists.append({"title": name[1], "items": []})
        elif lists:
            for line in block.splitlines():
                item = re.sub(r"^\s*[-*+]\s+(\[.?\]\s*)?", "", line).strip()
                term = re.match(r"\*\*(.+?)\*\*:?\s*(.*)", item) if lists[-1]["title"] == "Key terms" else None
                if item:
                    lists[-1]["items"].append({"text": _bare(term[2] if term else item), "term": _bare(term[1]) if term else ""})
        else:
            summary.append(_bare(block.strip()))
    beside = by_topic(topics, list(slides))
    return {"summary": "\n\n".join(summary), "lists": [x for x in lists if x["items"]],
            "topics": [{"title": t["title"], "at": t["at"], "body": t["body"], "slides": s} for t, s in zip(topics, beside)]}


def with_pictures(written: str, slides: list[dict], folder: str, started: float = 0) -> str:
    """The same Markdown, with links to the slides under their topics. `folder` is where the pictures are, next to the file."""
    head, topics = _topics(written, started)
    if not slides or not topics:
        return written
    out = [head] if head else []
    for t, here in zip(topics, by_topic(topics, slides)):
        shots = "\n\n".join(f"![Slide at {s['at']}]({quote(folder)}/{picture(s)})" for s in here)
        out.append("\n\n".join(x for x in (t["line"], shots, t["body"]) if x))
    return "\n\n".join(out)


def picture(slide: dict) -> str:
    """The file name of a slide's picture."""
    return f"{clock(slide['start']).replace(':', '.')}.jpg"
