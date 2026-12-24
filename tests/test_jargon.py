import pytest

from sotto.jargon import fix


@pytest.mark.parametrize("said, typed", [
    ("Run cube control get pods.", "Run kubectl get pods."), ("The Engine X config is old.", "The nginx config is old."), ("Move it to Github actions.", "Move it to GitHub Actions."),
    ("Add a pie test for the parser.", "Add a pytest for the parser."), ("Typescript and Java Script", "TypeScript and JavaScript"), ("Why does my pie complain about the type?", "Why does mypy complain about the type?"),
    ("The view component doesn't update.", "The Vue component doesn't update."), ("The cores headers are missing.", "The CORS headers are missing."), ("Make the function a sync.", "Make the function async."),
    ("Train a small Laura on the tickets.", "Train a small LoRA on the tickets."), ("Put traffic in front as a reverse proxy.", "Put Traefik in front as a reverse proxy."), ("Compare Quen and Deep Seek.", "Compare Qwen and DeepSeek."),
    ("Open it in VScode.", "Open it in VS Code."), ("Ask Cloud Code to do it.", "Ask Claude Code to do it."), ("the CI CD pipeline", "the CI/CD pipeline"), ("GitHub's API", "GitHub's API"), ("NPM and TMUX", "npm and tmux"),
    ("We use SQ Lite and Cube CTL.", "We use SQLite and kubectl."), ("Is it a FASTA PI app?", "Is it a FastAPI app?"), ("Node JS and Next JS", "Node.js and Next.js"), ("the back end and the front end", "the backend and the frontend"),
])
def test_tool_names_are_written_right(said, typed):
    assert fix(said) == typed
    assert fix(typed) == typed


@pytest.mark.parametrize("said", [
    "The view from here is great.", "This reform is to combine two laws.", "The fix is to remove it.", "We need closure on this.", "Traffic was terrible.", "Laura wants to see the design.", "Put a face to the name.", "The symphony starts at eight.", "My pie is in the oven.", "Jupiter is a planet.",
    "He carries a weight on his shoulders.", "Is his to do list longer?", "Take the express route and react quickly.", "The sauna is closed.", "pip install numpy", "npm install typescript", "docker compose up", "import tensorflow as tf",
    "see github.com/a/b", "~/.config/ghostty", "Get the hub cap.", "a cute dog", "The next slide", "It was just a test.", "Read me the next one.", "Pytest is slow.", "The tower is east of here.", "v is the velocity", "",
])
def test_ordinary_sentences_and_commands_stay(said):
    assert fix(said) == said


def test_the_users_own_words_go_first():
    assert fix("Ask Engine X about the invoice", ["Engine X"]) == "Ask Engine X about the invoice"
