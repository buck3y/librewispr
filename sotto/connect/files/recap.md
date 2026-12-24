---
name: @NAME@
description: Pick up where the last session stopped, from what the user said by voice with LibreWispr. Use it when they say that a session closed or crashed, or ask to go on where they left off.
argument-hint: "[how many sessions back]"
---

<!-- Written by `librewispr connect`, taken away by `librewispr disconnect`. -->

Get back what the user said in this project's last working session:

1. Call the `recall_session` tool of the `sotto` MCP server. If the user gave a number, pass it as `back`: 2 is the session before the last one.
2. If that tool isn't there, run `@RECAP@` in the project's folder instead, with the number after it if there is one.

It is what they dictated, in order, and not what was typed or answered. Look in the project at what has been done already, tell them in two or three
sentences where things stand, and ask before you go on.
