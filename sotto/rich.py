"""Written notes as HTML, for the clipboard: a mail or a document then gets headings and lists, not ** and - [ ].

Only the Markdown that writer.py uses. Qt could turn it into HTML too, but puts a font and a margin on every line, and those would come along."""
from __future__ import annotations

import re
from html import escape

_ITEM = re.compile(r"(\s*)([-*+]|\d+[.)])\s+(?:\[([ xX])\]\s+)?(.*)")
_ROW = re.compile(r"\s*\|(.*)\|\s*$")


def _inline(text: str) -> str:
    out = []
    for i, part in enumerate(re.split(r"`([^`]+)`", text)):
        if i % 2:
            out.append(f"<code>{escape(part)}</code>")
            continue
        part = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", part)  # a picture would be fetched from wherever the text says
        part = escape(part, quote=False)
        part = re.sub(r"\[([^\]]+)\]\((https?://[^\s)\"]+)\)", r'<a href="\2">\1</a>', part)
        part = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"<b>\1</b>", part)
        out.append(re.sub(r"(?<![\w*])\*(\S(?:[^*]*\S)?)\*(?![\w*])", r"<i>\1</i>", part))
    return "".join(out)


def html(markdown: str) -> str:
    out: list[str] = []
    lists: list[tuple[int, str]] = []  # the open ones: how far in, and "ul" or "ol"
    said: list[str] = []               # lines of a paragraph
    table: list[str] = []

    def close(to: int = -1) -> None:
        """Ends the paragraph, the table, and the lists that are further in than `to`."""
        if said:
            out.append(f"<p>{'<br>'.join(map(_inline, said))}</p>")
            said.clear()
        if table:
            rows = [[c.strip() for c in _ROW.match(r)[1].split("|")] for r in table]
            head = len(rows) > 1 and all(re.fullmatch(r":?-+:?", c) for c in rows[1])
            body = "".join("<tr>" + "".join(f"<{t}>{_inline(c)}</{t}>" for c in row) + "</tr>" for n, row in enumerate(rows) if not (head and n == 1) for t in ["th" if head and n == 0 else "td"])
            out.append(f'<table border="1">{body}</table>')
            table.clear()
        while lists and lists[-1][0] > to:
            out.append(f"</li></{lists.pop()[1]}>")
    lines = iter(markdown.replace("\r", "").split("\n"))
    for line in lines:
        if line.lstrip().startswith("```"):
            close()
            code = []
            for inside in lines:
                if inside.lstrip().startswith("```"):
                    break
                code.append(inside)
            out.append(f"<pre>{escape(chr(10).join(code))}</pre>")
        elif _ROW.match(line):
            if not table:
                close()
            table.append(line)
        elif m := _ITEM.match(line):
            deep, kind = len(m[1].expandtabs(4)), "ol" if m[2][0].isdigit() else "ul"
            close(deep)
            if lists and lists[-1][0] == deep:
                out.append("</li>")
            else:
                lists.append((deep, kind))
                out.append(f"<{kind}>")
            out.append("<li>" + ({" ": "\u2610 "}.get(m[3], "\u2611 ") if m[3] else "") + _inline(m[4]))
        elif not line.strip():
            close(lists[-1][0] if lists else -1)  # an empty line between two items doesn't end the list
        elif m := re.match(r"(#{1,6})\s+(.*)", line):
            close()
            out.append(f"<h{len(m[1])}>{_inline(m[2])}</h{len(m[1])}>")
        elif m := re.fullmatch(r"\s*\*\*([^*]+)\*\*:?\s*", line):  # the title of a list, as in "Decided"
            close()
            out.append(f"<h3>{_inline(m[1])}</h3>")
        elif re.fullmatch(r"\s*(-{3,}|\*{3,})\s*", line):
            close()
        elif lists and line[:1].isspace():  # goes on with the item above
            out.append("<br>" + _inline(line.strip()))
        else:
            if not said:
                close()
            said.append(line.strip().removeprefix("> "))
    close()
    return "".join(out)
