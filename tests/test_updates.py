import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from sotto import updates
from sotto.config import Config

NOTES = "Everybody should update.\n\n## New\n\n- **Undo after deleting.** For six seconds.\n- **A search field** in the [dictionary](https://example.com/x), from 15 words on.\n\n## Download\n\n- **Windows:** the file\n\n# 0.9.4\n\n- **Older.** News"


@pytest.fixture
def github(monkeypatch):
    """Stands in for GitHub. No test asks the real one."""
    class Handler(BaseHTTPRequestHandler):
        answer, status, asked = {"tag_name": "v99.0", "body": NOTES}, 200, []

        def do_GET(self):
            Handler.asked.append((self.command, self.path, dict(self.headers.items())))
            self.send_response(Handler.status)
            self.end_headers()
            self.wfile.write(json.dumps(Handler.answer).encode())

        def log_message(self, *a):
            pass
    there = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=there.serve_forever, daemon=True).start()
    monkeypatch.setattr(updates, "URL", f"http://127.0.0.1:{there.server_port}/repos/x/releases/latest")
    yield Handler
    there.shutdown()
    there.server_close()


def test_which_version_is_newer():
    assert updates.newer("v0.10.0", "0.9.4") and updates.newer("v0.9.5", "0.9.4") and updates.newer("1.0", "0.10.3")
    assert not any(updates.newer(v, "0.10") for v in ("v0.10.0", "0.10", "v0.9.12", "", "nightly", "v0.11.0-rc1", "v1.0; rm -rf"))
    assert not updates.newer("v1.0", "0+unknown")  # a copy that doesn't know its own version is left alone


def test_what_is_new_in_a_few_plain_lines():
    assert updates.headlines(NOTES) == ["Undo after deleting", "A search field"]
    assert updates.headlines("- One thing. And more.\n- See [the guide](https://example.com)\n") == ["One thing", "See the guide"]
    assert updates.headlines("") == [] and updates.headlines("Only a sentence.") == []
    assert updates.headlines("- **<img src='http://example.com/x.png'>Pictures ![logo](http://example.com/y.png)**") == ["Pictures logo"]
    assert all(len(x) <= 111 for x in updates.headlines("- " + "word " * 200))


def test_the_projects_own_release_notes_give_headlines():
    notes = (Path(__file__).parent.parent / "docs/release-notes.md").read_text(encoding="utf-8")
    assert 1 <= len(updates.headlines(notes)) <= updates.MOST


def test_the_question_says_nothing_about_the_user(github):
    got = updates.ask()
    assert got == {"version": "v99.0", "news": ["Undo after deleting", "A search field"]}
    [(how, path, headers)] = github.asked
    assert how == "GET" and path == "/repos/x/releases/latest"  # no question mark, nothing appended
    assert headers.pop("User-Agent") == "LibreWispr"
    assert {k.lower() for k in headers} == {"host", "accept", "accept-encoding", "connection"}


@pytest.mark.parametrize("answer, status", [({}, 200), ([], 200), ({"tag_name": None}, 200), ({"tag_name": "latest"}, 200), ({"tag_name": "v99.0", "draft": True}, 200), ({"tag_name": "v99.0", "prerelease": True}, 200), ({"message": "rate limit"}, 403)])
def test_an_answer_that_makes_no_sense_is_no_news(github, monkeypatch, answer, status):
    monkeypatch.setattr(github, "answer", answer)
    monkeypatch.setattr(github, "status", status)
    assert updates.ask() == {}


def test_without_internet_it_never_got_there(monkeypatch):
    monkeypatch.setattr(updates, "URL", "http://127.0.0.1:1/latest")
    assert updates.ask() is None


def test_nothing_is_asked_without_a_yes(window, github):
    w = window()
    for answer in ("", "no"):
        w.config.data["updates"] = answer
        w.hub.updates.look()
        w.hub.updates.refresh()
        w.wait(seconds=0.2)
    assert github.asked == [] and w.hub.updates.news == {}


def test_asked_once_and_then_once_a_day(window, github, monkeypatch):
    w = window()
    question = "Should LibreWispr look for a new version once a day?"
    assert Config().data["updates"] == "" and w.find(question)
    w.find("Yes, once a day").click()
    assert w.wait(lambda: w.find("LibreWispr 99.0 is out"), 3) and w.find("Undo after deleting") and not w.find(question)
    w.hub.updates.look()
    w.wait(seconds=0.2)
    assert len(github.asked) == 1  # not twice on one day
    assert Config(w.config.path)["updates_seen"]["version"] == "v99.0"  # and it's still known after a restart

    w.find("Not now").click()
    w.wait()
    assert not w.find("LibreWispr 99.0 is out")
    monkeypatch.setattr(github, "answer", {"tag_name": "v99.1"})
    w.config.data["updates_seen"]["at"] = time.time() - 25 * 3600
    w.hub.updates.look()
    assert w.wait(lambda: w.find("LibreWispr 99.1 is out"), 3) and len(github.asked) == 2  # put away was only the other one

    w.hub.set("updates", "no")
    w.wait()
    assert not w.find("LibreWispr 99.1 is out") and not w.find(question) and w.complaints == []


def test_no_card_for_the_same_or_an_older_version(window, github, monkeypatch):
    w = window(updates="yes")
    for tag in (f"v{updates.__version__}", "v0.1.0"):
        monkeypatch.setattr(github, "answer", {"tag_name": tag, "body": NOTES})
        w.config.data["updates_seen"] = {}
        w.hub.updates.look()
        assert w.wait(lambda: w.config["updates_seen"], 3)
        assert w.config["updates_seen"]["version"] == tag and w.hub.updates.news == {}


def test_offline_is_silent_and_tried_again(window, monkeypatch, github):
    there = updates.URL
    monkeypatch.setattr(updates, "URL", "http://127.0.0.1:1/latest")
    w, said = window(), []
    w.hub.toast.connect(said.append)
    w.hub.set("updates", "yes")
    assert w.wait(lambda: not w.hub.updates._busy, 3)
    assert w.config["updates_seen"] == {} and said == [] and w.engine.notice == ""
    monkeypatch.setattr(updates, "URL", there)
    w.hub.updates.look()  # an hour later
    assert w.wait(lambda: w.hub.updates.news.get("version") == "99.0", 3)


def test_the_button_opens_only_the_projects_own_page(window, monkeypatch):
    opened = []
    monkeypatch.setattr(updates.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    w = window(updates="yes", updates_seen={"at": time.time(), "version": "v99.0", "news": []})
    assert w.find("LibreWispr 99.0 is out") and any("The page says what is new." in str(c.property("text")) for c in w.items())
    w.find("Open the download page").click()
    assert opened == ["https://github.com/librewispr-org/librewispr-app/releases/tag/v99.0"]
