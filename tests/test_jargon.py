import pytest

from sotto import jargon
from sotto.jargon import fix


@pytest.mark.parametrize("said, typed", [
    ("Run cube control get pods.", "Run kubectl get pods."), ("The Engine X config is old.", "The nginx config is old."), ("Move it to Github actions.", "Move it to GitHub Actions."),
    ("Add a pie test for the parser.", "Add a pytest for the parser."), ("Typescript and Java Script", "TypeScript and JavaScript"), ("Move the type script build.", "Move the TypeScript build."),
    ("The cores headers are missing.", "The CORS headers are missing."), ("Load the Laura adapter.", "Load the LoRA adapter."), ("Open a Jupiter notebook.", "Open a Jupyter notebook."),
    ("Compare Quen and Deep Seek.", "Compare Qwen and DeepSeek."), ("Open it in VScode.", "Open it in VS Code."), ("Ask Cloud Code to do it.", "Ask Claude Code to do it."), ("the CI CD pipeline", "the CI/CD pipeline"),
    ("GitHub's API", "GitHub's API"), ("NPM and TMUX", "npm and tmux"), ("We use SQ Lite and Cube CTL.", "We use SQLite and kubectl."), ("Is it a FASTA PI app?", "Is it a FastAPI app?"),
    ("Node JS and a Next JS app", "Node.js and a Next.js app"), ("Rename the tail wind classes.", "Rename the Tailwind classes."), ("Update the read me.", "Update the README."),
])
def test_tool_names_are_written_right(said, typed):
    assert fix(said) == typed
    assert fix(typed) == typed


@pytest.mark.parametrize("said", [
    "Here is my SQL query, can you fix it?", "There is no SQL in this file.", "There's no JS on the landing page.", "Does option C make sense to you?", "Can you make file uploads faster?", "Did you get lab results back from the clinic?",
    "I have a Pi at home running Python.", "How do I bake a raspberry pie?", "When you open AI tools they are slow.", "I prefer open AI models over closed ones.", "Sam L Jackson was great", "Ask Tom L about the invoice",
    "What causes cloud formation", "This is a big query", "a strong tail wind", "The front end of my car", "Of course the request failed again.", "Of course the API returns an error", "Open Python and then run the script.",
    "The goal is to restart the cluster.", "Route all traffic through the proxy.", "View the component in the browser.", "Next, open the Vue file and fix it.", "Print the standard error of the mean.", "Jess has a test tomorrow.",
    "Laura is fine with the plan.", "Tell Laura the model is ready", "Build a shed that is ten feet wide.", "We store every prompt in the cloud.", "Write a haiku about a cloud", "The model depends on x and y.",
    "Can you read me the last section of the file?", "I run Python on my Pi.", "Do a rough check of the numbers.", "Can you jot down notes from the session?", "Plan the tasks for my Tokyo trip.", "Search for a face in the photos.",
    "Call a plumber to install a sink.", "A weight is missing from the gym.", "In SAS how do I create two variables?", "Upgrade the plugin from v 1 to v 2.", "Press Z to open the menu.", "The queen was a role model", "a cute widget",
    "We need closure before the Java course.", "How many cores does the browser use?", "The view from here is great.", "This reform is to combine two laws.", "Traffic was terrible.", "The symphony starts at eight.", "My pie is in the oven.",
    "Jupiter is a planet.", "He carries a weight on his shoulders.", "Take the express route and react quickly.", "The sauna is closed.", "pip install numpy", "npm install typescript", "docker compose up", "import tensorflow as tf",
    "see github.com/a/b", "~/.config/ghostty", "Get the hub cap.", "The next slide", "It was just a test.", "Read me the next one.", "Pytest is slow.", "She plays it in C sharp minor.", "There are three JS files.", "He's on pager duty tonight.",
    "The test flight went well.", "Is this a sync function or an async function?", "In taint analysis what is a sink function?", "Lora is coming to dinner", "What does the word press mean?", "I want to type script tags in the console.", "Our cloud code is messy.", "We expose an open API.", "Type script names here.", "The co pilot landed the plane.", "It works at planet scale.", "Dry the cocoa pods first.", "Is there a fast API for this?", "Our local host picks us up at the airport.", "The next JS file is main.", "How does the tensor flow through the layers?", "I ran a Pi test in the kitchen.", "",
])
def test_ordinary_sentences_and_commands_stay(said):
    assert fix(said) == said


def test_names_made_of_ordinary_words_need_a_reason():
    """A rule that always applies may not consist of everyday words only. The exceptions were looked at one by one."""
    from sotto.learn import common
    fine = {"cube control", "cube cuddle", "docker file", "cloud flare", "cloud flair", "git hub", "git lab", "bit bucket", "pie torch", "sci pie", "java script", "web pack", "web socket", "web sockets", "go lang", "go routine",
            "go routines", "power shell", "deep seek", "middle ware", "web hook", "web hooks", "mono repo", "turbo repo", "true nas", "send grid", "data bricks", "key cloak", "jet brains", "chat gpt", "swift ui", "nix os",
            "tail scale", "jelly fin", "sequel lite", "en jinx", "sql lite", "node js", "ci cd", "circle ci", "clawed code", "lang graph", "lang chain", "num pie", "sequel alchemy", "sql alchemy", "matt plot lib", "mat plot lib",
            "get hub actions", "git hub actions", "github actions", "vs code", "tail wind css", "reg ex", "onyx runtime",
            "deep seq", "dynamo db", "es build", "es lint", "gee unicorn", "lama index", "num pi", "pg vector", "pi charm", "pi torch", "proto buff", "sci kit learn", "sci pi", "sq lite", "uv corn", "ver cell", "ver sell", "vi test", "wes term"}
    ordinary = {" ".join(r.said) for rules in jargon._rules()[1].values() for r in rules
                if len(r.said) > 1 and not r.after and not r.before and all(w in common() for w in r.said) and min(map(len, r.said)) > 1}
    assert ordinary <= fine, sorted(ordinary - fine)


def test_the_users_own_words_go_first():
    assert fix("Ask Deep Seek about the invoice", ["Deep Seek"]) == "Ask Deep Seek about the invoice"


@pytest.mark.parametrize("said, typed", [
    ("sudo apt install nodejs", "sudo apt install nodejs"), ("npm install es lint", "npm install eslint"), ("docker run postgress", "docker run postgres"), ("npx play wright test", "npx playwright test"), ("yarn add nextjs", "yarn add nextjs"),
    ("npm install node js", "npm install nodejs"), ("npm install tail wind css", "npm install tailwindcss"), ("pip install -U deep seek", "pip install -U deepseek"), ("import num pie as np", "import numpy as np"), ("pip install scikit learn", "pip install scikit-learn"),
    ("from lang chain import x", "from langchain import x"), ("We moved from Javascript to Typescript.", "We moved from JavaScript to TypeScript."), ("Please add Github support.", "Please add GitHub support."), ("From git hub we get the code.", "From GitHub we get the code."),
    ("npm install Typescript", "npm install typescript"), ("Import Java script files into it.", "Import JavaScript files into it."), ("Our Docker java script image.", "Our Docker JavaScript image."),
    ("Install Tail scale on the server.", "Install Tailscale on the server."), ("Add a w s support.", "Add AWS support."), ("We import Java script files.", "We import JavaScript files."),
    ("Run my py on the folder.", "Run mypy on the folder."), ("The my py errors are gone.", "The mypy errors are gone."), ("Edit my cron tab.", "Edit my crontab."), ("Add a cron tab entry.", "Add a crontab entry."),
])
def test_packages_are_small_and_in_one_piece(said, typed):
    assert fix(said) == typed and fix(typed) == typed


@pytest.mark.parametrize("said", ["Run my py script.", "Can you run my py file again?", "Close the cron tab in the dashboard.", "All my py files are in there."])
def test_words_that_are_also_the_name_of_a_tool_need_a_reason(said):
    assert fix(said) == said
