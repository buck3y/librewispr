import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import releases
from releases import GitHub, app, write

from sotto import release, replace, updates
from sotto.config import Config

NOTES = "Everybody should update.\n\n## New\n\n- **Undo after deleting.** For six seconds.\n- **A search field** in the [dictionary](https://example.com/x), from 15 words on.\n\n## Download\n\n- **Windows:** the file\n\n# 0.9.4\n\n- **Older.** News"
IMAGE = "LibreWispr-99.0-x86_64.AppImage"


@pytest.fixture
def github(monkeypatch, tmp_path):
    """Stands in for GitHub. No test asks the real one."""
    there = GitHub()
    there.stand_in(monkeypatch)
    there.notes, there.newest = NOTES, "v99.0"
    monkeypatch.setattr(replace, "FOLDER", tmp_path / "cache/librewispr/update")
    yield there
    there.go.set()
    there.close()


@pytest.fixture
def answers(github, monkeypatch):
    """Lets GitHub say something else than what the release has."""
    def say(got, status=200):
        def small(url, most):
            if status != 200:
                raise updates.httpx.HTTPStatusError("", request=None, response=None)
            return json.dumps(got).encode()
        monkeypatch.setattr(updates, "_small", small)
    return say


def test_which_version_is_newer():
    assert updates.newer("v0.10.0", "0.9.4") and updates.newer("v0.9.5", "0.9.4") and updates.newer("1.0", "0.10.3")
    assert not any(updates.newer(v, "0.10") for v in ("v0.10.0", "0.10", "v0.9.12", "", "nightly", "v0.11.0-rc1", "v1.0; rm -rf", "v1.0/../x", "v\u0661.0"))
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
    assert updates.ask() == {"version": "v99.0", "news": ["Undo after deleting", "A search field"], "files": []}
    [(how, path, headers)] = github.asked
    assert how == "GET" and path == "/repos/x/releases/latest"  # no question mark, nothing appended
    assert headers.pop("User-Agent") == "LibreWispr"
    assert {k.lower() for k in headers} == {"host", "accept", "accept-encoding", "connection"}


@pytest.mark.parametrize("answer, status", [({}, 200), ([], 200), ({"tag_name": None}, 200), ({"tag_name": "latest"}, 200), ({"tag_name": "v99.0", "draft": True}, 200), ({"tag_name": "v99.0", "prerelease": True}, 200),
                                            ({"tag_name": "v99.0", "assets": 5}, 200), ({"tag_name": "v99.0", "assets": ["x"]}, 200), ({"message": "rate limit"}, 403)])
def test_an_answer_that_makes_no_sense_is_no_news(answers, answer, status):
    answers(answer, status)
    assert updates.ask() == {}


def test_without_internet_it_never_got_there(monkeypatch):
    monkeypatch.setattr(updates, "URL", "http://127.0.0.1:1/latest")
    monkeypatch.setattr(updates, "GITHUB", {"http://127.0.0.1:1"})
    assert updates.ask() is None


def test_nothing_is_asked_without_a_yes(window, github):
    w = window()
    for answer in ("", "no"):
        w.config.data["updates"] = answer
        w.hub.updates.look()
        w.hub.updates.refresh()
        w.wait(seconds=0.2)
    assert github.asked == [] and w.hub.updates.news == {}


def says(w, words: str) -> bool:
    return any(words in str(c.property("text") or "") for c in w.items())


def test_asked_once_and_then_once_a_day(window, github):
    w = window()
    question = "Should LibreWispr look for a new version once a day?"
    assert Config().data["updates"] == "" and w.find(question)
    w.find("Yes, once a day").click()
    assert w.wait(lambda: w.find("Update available"), 3) and says(w, "LibreWispr 99.0 is out") and w.find("Undo after deleting") and not w.find(question)
    w.hub.updates.look()
    w.wait(seconds=0.2)
    assert len(github.asked) == 1  # not twice on one day
    assert Config(w.config.path)["updates_seen"]["version"] == "v99.0"  # and it's still known after a restart

    w.find("Not now").click()
    w.wait()
    assert not w.find("Update available")
    github.newest = "v99.1"
    w.config.data["updates_seen"]["at"] = time.time() - 25 * 3600
    w.hub.updates.look()
    assert w.wait(lambda: says(w, "LibreWispr 99.1 is out"), 3) and len(github.asked) == 2  # put away was only the other one

    w.hub.set("updates", "no")
    w.wait()
    assert not w.find("Update available") and not w.find(question) and w.complaints == []


def test_no_card_for_the_same_or_an_older_version(window, github):
    w = window(updates="yes")
    for tag in (f"v{updates.__version__}", "v0.1.0"):
        github.newest = tag
        w.config.data["updates_seen"] = {}
        w.hub.updates.look()
        assert w.wait(lambda: w.config["updates_seen"], 3)
        assert w.config["updates_seen"]["version"] == tag and w.hub.updates.news == {}


def test_offline_is_silent_and_tried_again(window, monkeypatch, github):
    there, own = updates.URL, updates.GITHUB
    monkeypatch.setattr(updates, "URL", "http://127.0.0.1:1/latest")
    monkeypatch.setattr(updates, "GITHUB", {"http://127.0.0.1:1"})
    w, said = window(), []
    w.hub.toast.connect(said.append)
    w.hub.set("updates", "yes")
    assert w.wait(lambda: not w.hub.updates._busy, 3)
    assert w.config["updates_seen"] == {} and said == [] and w.engine.notice == ""
    monkeypatch.setattr(updates, "URL", there)
    monkeypatch.setattr(updates, "GITHUB", own)
    w.hub.updates.look()  # an hour later
    assert w.wait(lambda: w.hub.updates.news.get("version") == "99.0", 3)


def seen(version="v99.0", files=(), **more) -> dict:
    return {"updates": "yes", "updates_seen": {"at": time.time(), "version": version, "news": [], "files": list(files), **more}}


def test_the_button_opens_only_the_projects_own_page(window, monkeypatch):
    opened = []
    monkeypatch.setattr(updates.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    w = window(**seen())
    assert w.find("Update available") and says(w, "The download page says what is new.") and not w.find("Update now")
    w.find("Open the download page").click()
    assert opened == ["https://github.com/librewispr-org/librewispr-app/releases/tag/v99.0"]


ALL = (IMAGE, release.LIST, release.SIGNATURE)


@pytest.mark.parametrize("key, kind, files", [("", True, ALL), (releases.TEST_KEY, False, ALL), (releases.TEST_KEY, True, ALL[:2]), (releases.TEST_KEY, True, ALL[1:]), (releases.TEST_KEY, True, ())])
def test_no_button_where_it_couldnt_work(window, monkeypatch, tmp_path, key, kind, files):
    """There's no key in the program, LibreWispr can't replace itself here, or the release isn't signed or has no file for this computer."""
    monkeypatch.setattr(release, "KEY", key)
    monkeypatch.setattr(replace, "way", lambda: replace.AppImage(tmp_path / "x") if kind else None)
    w = window(**seen(files=files))
    assert w.find("Open the download page") and not w.find("Update now") and w.find("Not now") and w.hub.updates.note == ""
    w.hub.updates.install()
    assert w.hub.updates.step == ""


# --- one click ------------------------------------------------------------------------------------------------

@pytest.fixture
def one(window, github, monkeypatch, tmp_path):
    """The window, an installed AppImage, and a new one on GitHub. The helper is the real one."""
    if os.name == "nt":
        pytest.skip("The stand-ins are shell scripts")
    folder = replace.FOLDER
    at = write(tmp_path / "Apps/LibreWispr.AppImage", app("0.1", folder))
    github.publish("99.0", {IMAGE: app("99.0", folder).encode()})
    helper = releases.helper(tmp_path / "helper")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(replace.AppImage, "helper", lambda self: helper)
    monkeypatch.setattr(replace, "way", lambda: replace.AppImage(at))

    def open_(**more):
        w = window(**{"updates": "yes", **more})
        w.at, w.left, w.updates, w.github = at, [], w.hub.updates, github
        w.updates.leave = lambda: w.left.append(1)
        w.updates._quiet.setInterval(20)
        w.updates.look()
        assert "updates_seen" in more or w.wait(lambda: w.find("Update now"), 5)

        def close():  # as the system does when the program has ended
            os.close(w.updates._line)
            return w.updates._helper.wait(30)
        w.end = close
        w.started = lambda: [x for x in (tmp_path / "started").read_text().splitlines() if x[:1] != "{"] if (tmp_path / "started").exists() else []
        return w
    return open_


def test_one_click_and_the_new_version_is_there(one, github, monkeypatch, window):
    w = one()
    assert "LibreWispr closes" not in w.updates.detail and says(w, "Your settings, history, words and models stay.")
    assert len(github.asked) == 1 and not replace.FOLDER.exists()  # nothing happens before the click
    w.find("Update now").click()
    w.wait()
    assert not w.find("Update now") and not w.find("Not now")
    assert w.wait(lambda: w.left, 20) and w.find("Installing LibreWispr 99.0")
    assert w.at.read_text() == app("0.1", replace.FOLDER) and w.started() == []  # it's replaced when this one has closed
    assert w.end() == 0 and w.at.read_text() == app("99.0", replace.FOLDER) and w.started() == ["99.0 run"]
    assert w.complaints == []

    monkeypatch.setattr(updates, "__version__", "99.0")  # what the new one shows
    new = window(**seen())
    assert new.find("LibreWispr is up to date: 99.0") and not new.find("Update available")
    new.hub.updates._tidy()
    assert new.wait(lambda: not replace.FOLDER.exists(), 5)
    new.find("Close").click()
    new.wait()
    assert not says(new, "up to date")


def test_it_says_how_far_the_download_is_and_can_be_stopped(one, github):
    github.halt = True
    w = one()
    w.find("Update now").click()
    assert w.wait(lambda: w.updates.share > 0, 5)
    assert w.find("Downloading LibreWispr 99.0") and says(w, "You can go on dictating.") and 0 < w.updates.share < 1
    w.find("Stop").click()
    w.wait()
    assert w.find("Update now") and w.find("Not now")
    github.go.set()
    w.wait(seconds=0.5)
    assert w.updates.step == "" and w.left == []
    w.find("Update now").click()
    assert w.wait(lambda: w.left, 20) and w.end() == 0


def test_a_second_click(one, github):
    github.halt = True
    w = one()
    button = w.find("Update now")
    button.click()
    w.updates.install()
    w.updates.install()
    github.go.set()
    assert w.wait(lambda: w.left, 20)
    w.updates.install()
    w.wait(seconds=0.3)
    assert sum(IMAGE in path and "files" in path for _, path, _ in github.asked) == 1 and len(w.left) == 1
    assert w.end() == 0 and w.started() == ["99.0 run"]


def test_not_in_the_middle_of_a_dictation(one):
    w = one()
    talking = [True]
    w.updates.occupied = lambda: talking[0]
    w.find("Update now").click()
    assert w.wait(lambda: w.updates.step == "waiting", 10) and w.find("LibreWispr 99.0 is ready")
    w.wait(seconds=0.5)
    assert w.updates._helper is None  # no question for a password either
    talking[0] = False
    assert w.wait(lambda: w.updates.step == "installing", 5)
    talking[0] = True  # and again, just before it would have closed
    w.wait(lambda: w.updates._quiet.isActive(), 20)
    w.wait(seconds=0.5)
    assert w.left == []
    talking[0] = False
    assert w.wait(lambda: w.left, 5) and w.end() == 0


def test_what_an_update_waits_for(window, monkeypatch):
    from PySide6.QtCore import QObject

    from sotto import app as app_
    w = window()
    a = SimpleNamespace(engine=w.engine, notes=w.notes, capture=w.capture, fix=w.fix, asking=w.asking, cards=w.cards, hub=w.hub, _asking={})
    busy = lambda: app_.App._occupied(a)  # noqa: E731
    w.cards.shown = False  # as Cards.qml says when there is none
    assert not busy()
    for what, name, value in ((w.engine, "recorder", object()), (w.engine, "pending", [object()]), (w.engine, "outbox", [object()]), (w.engine, "_pasting", True), (w.engine, "_typing", True), (w.engine, "_ours", object()),
                              (w.engine, "_state", "processing"), (w.notes, "_recorder", object()), (w.notes, "_ended", {1: True}), (w.notes, "_drafts", {1: None}), (w.capture, "_open", True), (w.fix, "_open", True),
                              (w.asking, "_card", SimpleNamespace(stage="looking")), (w.cards, "_shown", True), (w.hub.teach, "_stage", "working"), (w.hub, "_jobs", {"ribbon": {"error": ""}})):
        with monkeypatch.context() as m:
            m.setattr(what, name, value)
            assert busy(), name
        assert not busy(), name
    a._asking[1] = c = QObject()  # an agent whose own question is open, perhaps for hours
    assert not busy()
    c.setProperty("transcribes", True)  # `librewispr transcribe`
    assert busy()
    a._asking.clear()
    monkeypatch.setattr(w.notes, "_ended", {1: True})  # the speech server is away: that recording is safe on the disk, and goes on after the update
    monkeypatch.setattr(w.notes, "_trouble", "No answer")
    assert not busy()
    monkeypatch.setattr(w.hub, "_jobs", {"ribbon": {"error": "No room"}})
    assert not busy()


def test_the_pause_between_two_dictations_isnt_the_end(one):
    w, now = one(), []
    w.updates.occupied = lambda: now.append(1) or len(now) % 4 != 0  # quiet for a moment, again and again
    w.find("Update now").click()
    assert w.wait(lambda: w.updates.step == "waiting", 10)
    w.wait(seconds=1)
    assert len(now) > 20 and w.updates.step == "waiting" and w.left == []
    w.find("Stop").click()
    w.wait()
    assert w.find("Update now")


def test_quitting_while_it_waits_installs_nothing(one):
    w = one()
    w.find("Update now").click()
    assert w.wait(lambda: w.updates._helper and w.updates._quiet.isActive(), 20)
    w.updates._quiet.stop()  # "Quit" in the tray
    assert w.end() == 1 and w.at.read_text() == app("0.1", replace.FOLDER) and w.started() == []


@pytest.mark.parametrize("spoil, why", [
    (lambda g, m: g.releases["v99.0"].update({IMAGE: b"something else" * 1000}), release.DAMAGED),
    (lambda g, m: g.releases["v99.0"].update({release.SIGNATURE: releases.signed(b"another list")}), release.UNSIGNED),
    (lambda g, m: g.releases["v99.0"].pop(release.SIGNATURE), release.UNSIGNED),
    (lambda g, m: setattr(g, "cut", 5000), updates.CUT_OFF),
    (lambda g, m: setattr(g, "moved", "http://example.com/x"), "GitHub sent LibreWispr on to an address that isn't GitHub's"),
    (lambda g, m: m.setattr(updates.shutil, "disk_usage", lambda at: type("Disk", (), {"free": 9})()), replace.FULL),
    (lambda g, m: g.publish("99.0", {IMAGE: b"#!/bin/sh\nexit 1\n"}), replace.NO_START),
    (lambda g, m: m.setattr(replace.AppImage, "helper", lambda self: ["/nowhere/at/all"]), replace.UNREADABLE),
    (lambda g, m: m.setattr(replace.AppImage, "helper", lambda self: ["false"]), "The new version couldn't be put in place"),
])
def test_when_it_doesnt_work_this_version_stays_and_says_so(one, github, monkeypatch, spoil, why):
    opened = []
    monkeypatch.setattr(updates.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    w = one()
    spoil(github, monkeypatch)
    w.find("Update now").click()
    assert w.wait(lambda: w.updates.step == "failed", 20) and w.find("The update didn't work")
    assert w.updates.why.startswith(why) and says(w, f"{w.updates.why}. You still have LibreWispr {updates.__version__}")
    assert w.left == [] and w.at.read_text() == app("0.1", replace.FOLDER) and [f.name for f in w.at.parent.iterdir()] == [w.at.name]
    w.find("Open the download page").click()
    assert opened == ["https://github.com/librewispr-org/librewispr-app/releases/tag/v99.0"] and w.complaints == []
    w.find("Not now").click()
    w.wait()
    assert not w.find("Update available") and not w.find("The update didn't work")


def test_try_again(one, github):
    github.cut = 5000
    w = one()
    w.find("Update now").click()
    assert w.wait(lambda: w.updates.step == "failed", 20)
    w.find("Try again").click()
    assert w.wait(lambda: w.left, 20) and w.end() == 0


def test_the_old_version_says_why_it_is_back(one, github):
    """The new one didn't start. This one was put back, and starts again."""
    w = one()
    github.publish("99.0", {IMAGE: app("99.0", replace.FOLDER, works=False).encode()})
    w.find("Update now").click()
    assert w.wait(lambda: w.left, 20), (w.updates.step, w.updates.why)
    assert w.end() == 1 and w.at.read_text() == app("0.1", replace.FOLDER)
    back = one(**seen(files=ALL))
    assert back.find("The update didn't work") and says(back, f"{replace.NO_START}. You still have LibreWispr {updates.__version__}") and back.find("Try again") and back.find("Open the download page")


def test_one_line_for_a_terminal(one, github, monkeypatch):
    line = "sudo librewispr install-update /home/sam/.cache/librewispr/update 99.0"
    w = one()
    monkeypatch.setattr(replace.AppImage, "helper", lambda self: ["sh", "-c", f"echo 'hand {line}'"])
    w.find("Update now").click()
    assert w.wait(lambda: w.updates.step == "hand", 20) and w.find("One step is left") and w.find(line)
    w.find("Copy").click()
    assert w.qt.clipboard().text() == line and w.left == [] and w.complaints == []


def test_somebody_who_never_opens_the_window_is_told_once(window, github):
    w, told = window(updates="yes"), []
    w.hub.updates.found.connect(told.append)
    w.hub.updates._quiet.setInterval(20)
    w.hub.updates.occupied = lambda: True
    w.hub.updates.look()
    assert w.wait(lambda: w.hub.updates.news, 5)
    w.wait(seconds=0.3)
    assert told == []  # not while they talk
    w.hub.updates.occupied = lambda: False
    assert w.wait(lambda: told, 3)
    w.config.data["updates_seen"]["at"] = 0
    w.hub.updates.look()
    w.wait(lambda: len(github.asked) == 2, 3)
    w.wait(seconds=0.5)
    assert told == ["99.0"] and Config(w.config.path)["updates_seen"]["told"] == "99.0"


def test_a_command_line_that_the_app_calls_exists():
    r = subprocess.run([updates.replace.sys.executable, "-m", "sotto", "install-update"], capture_output=True, text=True, cwd=Path(__file__).parents[1])
    assert r.returncode == 2 and "sudo librewispr install-update" in r.stderr


# --- the first run --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("wanted", [True, False])
def test_the_first_run_asks_with_a_switch(window, github, monkeypatch, wanted):
    from sotto import app as app_
    at_login = []
    monkeypatch.setattr(app_, "start_at_login", at_login.append)
    w = window(setup_done=False)
    w.hub._set_status({"ok": True, "llm": True, "message": "", "clean": "", "permission": ""})
    w.wait()
    assert w.config["updates"] == "" and w.find("Tell me about new versions") and w.find("Once a day, LibreWispr asks GitHub which version is the newest. Nothing but that question is sent.")
    switch = next(c for c in w.items() if c.property("label") == "Tell me about new versions" and c.property("checkable"))
    assert switch.property("checked") is True
    if not wanted:
        switch.click()
    assert github.asked == []  # not before they are through
    w.find("Skip the practice").click()
    w.wait()
    assert w.config["updates"] == ("yes" if wanted else "no") and w.config["setup_done"] and at_login == [True]
    assert not w.find("Should LibreWispr look for a new version once a day?") and w.wait(lambda: bool(github.asked) == wanted, 3) and w.complaints == []
