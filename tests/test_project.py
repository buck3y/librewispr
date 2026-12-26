"""Spoken code names: right when meant, silent otherwise."""
import subprocess
import sys
import time

import pytest

from sotto import project
from sotto.system import WINDOWS


@pytest.fixture
def here(tmp_path):
    (tmp_path / "engine.py").write_text("class LocalServer:\n    def read_selection(self): pass\n    def warm_up(self): pass\n    def open(self): pass\n\nasync def load_user_settings(): pass\n")
    for f in ("pyproject.toml", "README.md", "client.py", "Hub.qml", "wayland-common.sh", "photo.png"):
        (tmp_path / f).write_text("")
    (tmp_path / "web").mkdir()
    (tmp_path / "web/UserCard.tsx").write_text("export default function UserCard() {}\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return project._read(tmp_path, 0)


def test_file_names(here):
    for said, want in {
        "open engine dot py and look": "open engine.py and look", "the bug is in client dot pie": "the bug is in client.py", "in hub dot q m l change it": "in Hub.qml change it",
        "update the read me dot md and py project dot toml": "update the README.md and pyproject.toml", "look at user card dot tsx": "look at UserCard.tsx",
        "run wayland common dot sh": "run wayland-common.sh", "Check engine.pi please": "Check engine.py please", "ask Klient dot py": "ask client.py",
    }.items():
        assert here.fix(said) == want


def test_functions_and_classes_need_a_cue_or_length(here):
    for said, want in {
        "the read selection function is slow": "the read_selection function is slow", "rename the class local server to something": "rename the class LocalServer to something",
        "call load user settings first": "call load_user_settings first", "the method called warm up blocks": "the method called warm_up blocks",
        "why does the warm-up method block": "why does the warm_up method block", "the function readselection is slow": "the function read_selection is slow",
    }.items():
        assert here.fix(said) == want


def test_ordinary_sentences_are_left_alone(here):
    for said in ("I went to the store and read a book about engines", "open the door", "my local server is a nice waiter", "do a warm up before the run", "the dot on the map",
                 "It ended. Pie was served", "he's in a class of his own", "what function does this serve", "Look at example.com and version 2.0"):
        assert here.fix(said) == said


def made_of(*names):
    p = project.Project()
    for n in names:
        stem, _, end = n.rpartition(".")
        p.files.setdefault(end, {})[project._letters(stem)] = n
    return p


def test_names_made_of_little_words_need_more(here):
    here.names.update({project._letters(n): n for n in ("is_valid", "is_open", "isVisible", "has_changed", "addToCart", "run_in_background", "openInBrowser", "to_text", "name_of", "ByTheSystem")})
    for said in ("The class is open to everyone.", "I think the type is valid now.", "The component is visible on small screens.", "The module has changed since yesterday.", "When I press add to cart nothing happens.",
                 "Please run in background.", "Make the button open in browser.", "Write a test to text me.", "The user has changed type.",
                 "The component name of the keyboard is wrong.", "It is called by the system at startup."):
        assert here.fix(said) == said
    assert here.fix("the function called is valid returns nothing, and so does the is valid function") == "the function called is_valid returns nothing, and so does the is_valid function"


def test_the_next_sentence_is_not_the_end_of_a_file_name():
    p = made_of("server.go", "test.c", "package.json", "Header.vue", "notes.txt", "app.config", "engine.py", "yarn.lock", "README.md")
    for said in ("Restart the server. Go ahead and deploy.", "Run the test. See what happens.", "Run the test. C is slow.", "Update the package. Jason will review it.", "Change the header. View it on a small screen.", "Look at the notes. Text is too small.",
                 "Start the engine. Pie is ready.", "Update the yarn. Lock the door.", "restart the server. go ahead", "We changed the header. view it now", "Open the readme. MD Anderson called."):
        assert p.fix(said) == said
    for said, want in {"Restart server dot go now": "Restart server.go now", "run test dot see": "run test.c", "look at package.jason": "look at package.json", "open package. json file": "open package.json file", "in header dot view": "in Header.vue",
                       "read notes.text": "read notes.txt", "is it in engine.PY": "is it in engine.py", "the read me. md file": "the README.md file", "run server.go. Go ahead": "run server.go. Go ahead"}.items():
        assert p.fix(said) == want


def test_a_large_project_is_no_slower():
    words = [f"{a}{b}{c}" for a in ("alpha", "render", "stock", "manage", "tidal", "polar", "quick", "zebra") for b in ("shelf", "cloud", "paper", "drift", "model", "token") for c in range(100, 220)]
    p = made_of("client.py", *(f"{w}.{e}" for w, e in zip(words, ("go", "ts", "py", "json") * 9999)))
    p.sounds("py")
    begun = time.process_time()
    assert p.fix("That is fine now. Go ahead and open klient dot py. " + "The list is long. Go through it. " * 9).startswith("That is fine now. Go ahead and open client.py. The")
    assert time.process_time() - begun < 0.1


@pytest.mark.skipif(WINDOWS, reason="there are no such names")
def test_a_file_name_with_a_line_break_is_left_out(tmp_path):
    for f in ("engine\r.py", "client.py"):
        (tmp_path / f).write_text("")
    assert project._read(tmp_path, 0).files == {"py": {"client": "client.py"}}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_the_folder_of_a_terminal(tmp_path):
    import os
    import pty
    import time
    pid, fd = pty.fork()
    if not pid:
        os.execvp("sh", ["sh"])
    os.write(fd, f"cd {tmp_path} && sleep 9\n".encode())
    end = time.monotonic() + 4
    while time.monotonic() < end and project.folder_of(os.getpid()) != tmp_path:
        time.sleep(0.05)
    found = project.folder_of(os.getpid())
    os.kill(pid, 9)
    os.waitpid(pid, 0)
    assert found == tmp_path


def test_a_file_full_of_blank_lines_is_read_quickly():
    begun = time.monotonic()
    assert project._DEFINED.findall("x = 1\n" + "\n" * 20000 + "y = 2\n") == []
    assert time.monotonic() - begun < 0.5
