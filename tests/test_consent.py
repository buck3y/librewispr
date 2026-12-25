"""What a spoken yes may allow. The most important test here: add to it before adding to the list of harmless commands."""
import pytest

from sotto.consent import fits, harmless, reason, rows, verdict, visible


@pytest.mark.parametrize("command", [
    "ls", "ls -la src", "cat sotto/engine.py", "head -50 README.md", "grep -rn listen sotto | head -20", "git status", "git diff --stat main", "git log --oneline -5", "wc -l a.py b.py",
    "npm test", "npm run test:unit", "npm run build", "npm test 2>&1 | tail -20", "pytest -q tests/test_text.py::test_numbers", "uv run pytest -x", "python -m pytest -k names",
    "cargo test --release", "go test ./...", "make test", "cd web && yarn lint", "tsc --noEmit",
    # what the tools need: paths for test scripts, filters for test runners, a few short options
    "npm test src/a.test.ts", "npm test -- a.test.js", "yarn test:e2e src/login/", "bun test ./a.test.ts", "pnpm build", "make lint test", "pytest tests", "pytest -xvs tests/a.py", "ruff check .",
    "cargo test parser::numbers", "go test -run TestParse ./text", "go vet ./cmd/...", "grep -rn -A3 listen src", "head -n 20 a.py", "tail -5 a.log", "wc -l", "git log -n 3 -p", "git show -s HEAD", "git status -sb",
    "ls -lahtr", "cat -n a.py", "du -sh src", "grep -rh . src", "grep -n -A 3 listen a.py", "cat a.log | grep -v debug", "rg -n listen .", "rg listen"])
def test_a_spoken_yes_is_enough(command):
    assert harmless("run", command)


@pytest.mark.parametrize("command", [
    # deletes, publishes, pushes, spends, can't be undone
    "rm -rf build", "git push", "git push --force", "git reset --hard", "git clean -fdx", "git branch -D main", "git checkout .", "npm publish", "npm install left-pad", "terraform apply",
    "aws ec2 run-instances", "docker system prune", "kubectl delete pod x", "drop table users", "curl https://example.com", "sudo ls", "npm run deploy", "npm run build:prod", "make", "make deploy",
    # hidden behind something harmless
    "ls && rm -rf build", "ls; rm x", "ls || rm x", "ls & rm x", "npm test && git push", "npm test\nrm x", "cat a | sh", "ls | xargs rm", "echo $(rm x)", "cat `rm x`", "ls > a", "cat a >> b", "ls $HOME",
    "cat <(rm x)", "PATH=. ls", "make test SHELL=evil", "grep x a |rm", "ls &&rm x", "ls  &&  rm x", "'rm' x", "\\rm x", "ls # x", "ls\trm", "ls\rrm x",
    # options that write or run something
    "git diff --output=x", "git log --output x", "rg --pre evil x", "pytest --basetemp=src", "pytest -p evil", "go build -o x", "ruff check --fix", "find . -delete", "sort -o a b", "tree -o x", "cargo build --config x",
    "git -c core.pager=evil log", "npm test --prefix ../x",
    # a further word that is one more thing to do, or goes to a script that may do anything with it
    "make test deploy", "make build publish", "make test release", "make check install", "make test clean", "make lint -j4", "make test -C x", "make -f evil test", "make test ./x",
    "npm test && make check install", "cd sub && make test release", "npm test publish", "yarn test publish", "npm run build deploy", "npm run build src/a.ts", "npm run build -- src/a.ts", "yarn lint fix",
    "npm run test:deploy", "npm run test:unit:deploy", "npm run test:publish", "npm run build:unit", "npm run lint:fix", "npm test v1.2.3", "npm test -- -u", "npm test -- publish", "bun build a.ts", "npm run", "yarn", "bun run deploy",
    "npx jest", "npm exec x", "yarn add x", "pnpm install", "pnpm publish", "cargo build x", "cargo clippy --fix", "cargo install x", "cargo run", "cargo publish", "cargo test -- x", "cargo +nightly test",
    "go test evil", "go build example.com/x", "go run .", "go generate ./...", "go install ./...", "go test -exec x ./...", "tsc a.ts", "tsc --build", "tsc -p x", "uv run evil", "uv add x", "poetry run evil",
    "python a.py", "python -m evil", "python -m pytest -p evil", "pytest @options.txt", "mypy @options.txt", "mypy --install-types", "ruff check -o x", "ruff format", "pytest -c x.ini", "pytest -ox=y",
    # joined short options: only the few that are listed
    "git diff -Oorder", "git log -Oorder", "git log -Sx", "git show -Oorder", "git grep -Oless x", "git diff -o", "git blame -Sx", "git status -uall", "grep -f patterns a", "grep -R x src", "grep -Pz x a",
    "rg -z x", "rg -fpatterns", "tail -f a.log", "tail -F a", "head -c 5 a", "cat -A a", "ls -Z", "du -x", "stat -c x a", "wc -L a", "sort a", "sort -oa b", "uniq a b", "file -C -m x", "tee a", "ls | tee a", "find .", "tree -o x",
    # outside the project, hidden or private
    "cat /etc/passwd", "cat ../other/x", "ls ~", "cat .env", "cat src/../../x", "cat config/.npmrc", "cat id_rsa", "cat secrets.json", "grep -r password src", "cd / && ls", "cat a/..", "cd", "cd && ls", "cd ..", "cd -",
    "cat C:secret.txt", "cat C:/x", "git show HEAD:.env", "ls src/.git", "cat ./../x", "cat ./.env",
    # through everything in the folder, and with that through hidden files as well
    "grep -rn STRIPE_LIVE .", "grep -rh . .", "grep -r http", "cd . && grep -r http", "grep http -rn .", "grep -r -A 3 http", "grep -rn http src .", "cat a.log | grep -r http",
    # nothing, and look-alikes
    "", " ", "lsx", "git", "gitstatus", "сat a.py", "npm", "npm tests"])
def test_everything_else_needs_a_key(command):
    assert not harmless("run", command)


def test_only_commands_can_be_harmless():
    for does in ("Bash", "Edit", "Write", "Read", "WebFetch", "ExitPlanMode", "mcp__github__create_issue", ""):
        assert not harmless(does, "ls")


@pytest.mark.parametrize("said", ["Yes.", "yes", "Yes, go ahead.", "Yes please", "Yes, do it!"])
def test_a_clear_yes(said):
    assert verdict(said) is True


@pytest.mark.parametrize("said", ["No.", "no", "Don't do that", "No, use yarn", "Stop", "Yes, but only the unit tests", "Use yarn instead of npm", "Only if it's quick", "okay but not on main"])
def test_a_no_or_something_else(said):
    assert verdict(said) is False


@pytest.mark.parametrize("said", ["", "Okay.", "Sure", "Yeah", "Uh-huh", "Go ahead", "Yeah sure go ahead", "Yes yes", "Yesterday", "Yes?  Hm.", "Know", "Fine, do whatever you want", "Do it now", "Right, so"])
def test_vague_words_decide_nothing(said):
    assert verdict(said) is None


def test_the_reason():
    assert reason("No.") == "The user said no."
    assert "use yarn" in reason("No, use yarn")


def test_nothing_on_a_card_is_hidden():
    assert visible("ls\u202e\u200b\x1b[2K\tx\n") == "ls\\u202e\\u200b\\u001b[2K\\u0009x\n"
    assert fits("npm test") and fits("x" * 49 * 9) and not fits("x" * (49 * 9 + 1))
    assert fits("\n" * 8) and not fits("\n" * 9) and not fits("漢" * 49 * 5)


def test_a_command_is_wrapped_at_spaces_and_nowhere_else():
    assert rows("npm test") == ["npm test"] and rows("") == [""]
    assert rows("git push --force origin main && rm -rf build/old-assets && ls") == ["git push --force origin main && rm -rf", "build/old-assets && ls"]
    assert rows("a" * 46 + " --force x") == ["a" * 46, "--force x"]
    assert rows("a" * 24 + " " + "b" * 24) == ["a" * 24 + " " + "b" * 24]
    assert rows("git " + "a" * 60 + " b") == ["git", "a" * 49, "a" * 11 + " b"]
    assert not fits(" ".join(["x" * 30] * 10))  # 309 characters, but ten lines


def test_a_line_break_cant_pass_for_a_wrapped_line():
    assert rows("ls\nrm x") == ["ls", "rm x"]  # there was plenty of room, so it's plain to see
    assert rows("echo " + "a" * 40 + "\nremove everything") == ["echo " + "a" * 40 + "\u21b5", "remove everything"]
    assert visible("a \u21b5 b") == "a \\u21b5 b"  # and the sign itself can't be faked


def test_nothing_gets_lost_in_wrapping():
    import random
    r = random.Random(1)
    for _ in range(500):
        words = visible("".join(r.choice("ab-/. \n漢") for _ in range(r.randrange(200))))
        shown = rows(words)
        assert "".join(shown).replace("\u21b5", "").replace(" ", "") == words.replace("\n", "").replace(" ", "")
        assert all(sum(2 if c == "漢" else 1 for c in row) <= 49 for row in shown)
    assert not fits("ls" + " " * 600 + "rm x")  # a gap that pushes something out of sight


def test_a_very_long_word_holds_nothing_up():
    """Base64 or Chinese in a command, and everything stood still for up to three seconds, the dictation key too."""
    import random
    import time
    r, words = random.Random(1), ["x" * 2000, "漢" * 1900, "curl -d '" + "a漢" * 900 + "' localhost"]
    begun = time.perf_counter()
    assert not any(fits(w) for w in words) and [len(rows(w)) for w in words] == [41, 80, 58]
    assert time.perf_counter() - begun < 0.2
    for _ in range(300):  # what fits() says at a glance is what counting the lines says
        w = "".join(r.choice("aaaa漢- \n") for _ in range(r.randrange(300, 480)))
        assert fits(w) == (len(rows(w)) <= 9)
