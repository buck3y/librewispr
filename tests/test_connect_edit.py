"""Settings files keep every character that isn't ours."""
import json

import pytest

from sotto.connect import edit

ENTRY = {"command": "/x/sotto", "args": ["mcp"]}
FILES = [
    "{}", "{}\n", '{\n  "a": 1\n}\n', '{"a": 1}', '{\n    "a": [1, 2],\n    "b": {"c": "d"}\n}', '{\n\t"a": 1\n}\n', '{\r\n  "a": 1\r\n}\r\n', '\ufeff{\n  "a": 1\n}\n',
    '{ // why\n  // about a\n  "a": 1, // one\n  /* b */ "b": 2,\n}\n', '{\n  "servers": {\n    "github": {"command": "gh"} // mine\n  }\n}\n',
    '{\n  "servers": {"github": {"command": "gh"}}\n}\n', '{\n  "servers": {\n  }\n}\n', '{"url": "http://x//y", "n": -1.5e3, "t": true, "z": null}\n', '{\n  "servers": {},\n  "ä": "\\u00e4 // no"\n}\n',
]


@pytest.mark.parametrize("text", FILES)
def test_a_member_goes_in_and_comes_out(text):
    before = edit.parse(text).value
    new = edit.put(text, ("servers", "sotto"), ENTRY)
    after = edit.parse(new).value
    assert after["servers"].pop("sotto") == ENTRY
    assert {k: v for k, v in after.items() if v or k in before} == before
    assert all(line.strip() in new for line in text.splitlines() if " // " in line and "servers" not in line)
    out = edit.remove(new, ("servers", "sotto"))
    assert out == text or text.count("servers") and edit.parse(out).value == {k: v for k, v in before.items() if v != {}}


@pytest.mark.parametrize("text", ['{"hooks": {"Stop": [{"command": "mine"}]}}', '{\n  "hooks": {\n    "Stop": [\n      {"command": "mine"}, // keep\n      {"command": "b"}\n    ]\n  }\n}\n', "{}\n", "",
                                  '{\n  "hooks": {\n    "Start": []\n  }\n}\n', '{\r\n  "hooks": {\r\n    "Stop": [\r\n      {"command": "b"}, /* x */\r\n    ],\r\n  }\r\n}\r\n', '{"hooks": {"Stop": [{"command": "a"}, {"command": "b"},]}}',
                                  '{\n  "hooks": {\n    "Stop": [\n      {"command": "a"},\n      {"command": "b"} // why\n    ]\n  }\n}\n'])
def test_items_of_a_list(text):
    ours = {"command": "/x/sotto hook claude", "timeout": 5}
    new = edit.add(text, ("hooks", "Stop"), ours)
    assert edit.parse(new).value["hooks"]["Stop"][-1] == ours  # after theirs: Codex knows trusted hooks by their place
    out = edit.remove(new, ("hooks", "Stop"), lambda v: "sotto hook" in v["command"])
    assert out == text or not text and edit.parse(out).value == {}


def test_taking_out_after_someone_else_wrote_the_file():
    """Agents write their settings again, in their own order: ours can be last, or alone."""
    data = {"a": 1, "hooks": {"Stop": [{"command": "mine"}, {"command": "sotto hook x"}]}, "servers": {"github": {}, "sotto": ENTRY}}
    for text in (json.dumps(data), json.dumps(data, indent=2), json.dumps(data, indent="\t") + "\n"):
        text = edit.remove(edit.remove(text, ("servers", "sotto")), ("hooks", "Stop"), lambda v: "sotto hook" in v["command"])
        assert json.loads(text) == {"a": 1, "hooks": {"Stop": [{"command": "mine"}]}, "servers": {"github": {}}}
    assert json.loads(edit.remove('{\n  "a": 1, // x, y,\n  "sotto": 2 // ours\n}'.replace(" // ours", ""), ("sotto",)).replace("// x, y,", "")) == {"a": 1}


def test_remarks_in_odd_places():
    """Two on one line, and the entry went into the wrong section. One after the last comma, and the file couldn't be read any more."""
    text = '{ /* mine */ "tools": { /* none yet */\n    "a": 1\n  }\n}\n'
    new = edit.put(text, ("mcpServers", "sotto"), ENTRY)
    assert edit.parse(new).value == {"mcpServers": {"sotto": ENTRY}, "tools": {"a": 1}} and edit.parse(edit.remove(new, ("mcpServers", "sotto"))).value == {"tools": {"a": 1}}
    for text, left in (('{"a": 1, // note\n "sotto": 2}\n', {"a": 1}), ('{ // note\n "sotto": 2}', {}), ('{"a": 1, // note\r\n "sotto": 2, "b": "// no"}', {"a": 1, "b": "// no"}), ('{"a": "// no",\n "sotto": 2}', {"a": "// no"})):
        out = edit.remove(text, ("sotto",))
        assert edit.parse(out).value == left and ("// note" in out) == ("// note" in text)


def test_a_result_that_isnt_right_is_never_written(monkeypatch):
    monkeypatch.setattr(edit, "_insert", lambda text, *_: text)
    monkeypatch.setattr(edit, "_cut", lambda text, *_: text)
    for change in (lambda: edit.put("{}", ("sotto",), 1), lambda: edit.add('{"a": [1]}', ("a",), 2), lambda: edit.remove('{"sotto": 1}', ("sotto",))):
        with pytest.raises(edit.Unreadable):
            change()


@pytest.mark.parametrize("text", ["{", '{"a": }', '{"a": 1} x', '{"a" 1}', "[1]", '{"a": 1 "b": 2}', '{"a": "b\n"}', '{"a": 1, "a": 2}', "nope", '{"a": 01x}'])
def test_broken_files_are_refused(text):
    with pytest.raises(edit.Unreadable) as e:
        edit.put(text, ("servers", "sotto"), 1)
    assert "nope" not in str(e.value)


def test_a_place_that_holds_something_else():
    with pytest.raises(edit.Unreadable):
        edit.put('{"servers": [1]}', ("servers", "sotto"), 1)
    with pytest.raises(edit.Unreadable):
        edit.add('{"hooks": {"Stop": "x"}}', ("hooks", "Stop"), 1)


TOML = ["", 'model = "x"\n', 'model = "x"', '# mine\nmodel = "x" # why\n\n[tui]\ntheme = "dark"\n\n[mcp_servers.github]\ncommand = "gh"\nargs = [\n  "a", # [not.a.table]\n]\n',
        'a = """\n[mcp_servers.sotto]\n"""\n\n[b]\nc = \'\'\'\n[d]\'\'\'\n', 'model = "x"\r\n\r\n[tui]\r\ntheme = "dark"\r\n']
BLOCK = '[mcp_servers.sotto]  # added by librewispr connect\ncommand = "/x/sotto"\nargs = ["mcp"]\n'


def _ours(name, part):
    return name[:2] == ("mcp_servers", "sotto")


@pytest.mark.parametrize("text", TOML)
def test_a_table_goes_in_and_comes_out(text):
    new = edit.append(text, BLOCK)
    got = edit.toml(new)
    assert got["mcp_servers"].pop("sotto") == ENTRY
    assert {k: v for k, v in got.items() if v} == edit.toml(text)
    assert edit.drop(new, _ours).rstrip("\r\n") == text.rstrip("\r\n")
    if text.endswith("\n") or not text:
        assert edit.drop(new, _ours) == text


def test_tables_that_came_after_ours_stay():
    text = 'model = "x"\n\n[a]\nb = 1\n'
    new = edit.append(text, BLOCK) + '\n# trusted\n[projects."/home/[x]"]\ntrust = "yes"\n\n[mcp_servers.sotto.tools.ask]\napproval = "auto"\n'
    assert edit.drop(new, _ours) == text + '\n# trusted\n[projects."/home/[x]"]\ntrust = "yes"\n'


def test_broken_toml():
    with pytest.raises(edit.Unreadable) as e:
        edit.toml('a = 1\nkey = "secret\n')
    assert "line 2" in str(e.value) and "secret" not in str(e.value)


def test_the_last_look():
    old = {"a": [1, {"b": 2}], "status": {"command": "mine"}}
    edit.check(old, {**old, "x": {"sotto": 1}})
    edit.check(old, {**old, "status": {"command": "sotto 'mine'", "every": 1}}, ("status",))
    for new in ({**old, "x": 1}, {"a": [1]}, {**old, "status": {}}):
        with pytest.raises(edit.Unreadable):
            edit.check(old, new)
