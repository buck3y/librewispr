"""Watching the dictation key, knowing which app has focus, and pasting into it.

Every backend provides the same names:

  HOTKEYS                       {setting: label} for keys that can be the dictation key
  KeyWatcher(hotkey, on_key)    a thread calling on_key(what, time) with
        "down" / "up"           the dictation key
        "space"                 Space while the dictation key is held (swallowed, so apps don't see it)
        "ask"                   the key that set_ask() names ("?" or a letter), once the dictation key has been held for ASK_S without another key (swallowed too): the user asks
                                about what was said. Pressed faster, the two are a shortcut of the app in front, such as Ctrl+/, and stay its own
        "notes"                 the letter for taking notes of a window, while the dictation key is held (swallowed too). set_letters() says which
        "choose"                the same with Shift: choose a window first
        "fix"                   the letter for putting the last text right, the same way
        "shift"                 Shift: with the dictation key it means "edit" rather than "type"
        "last"                  KeyWatcher.LAST, a shortcut of its own (swallowed): the last dictation again. set_last() switches it on. LAST is "" where that isn't possible
        "escape"                Escape, only while capture_escape(True) (also swallowed)
        "reply"                 the dictation key together with KeyWatcher.REPLY, in either order: the user talks to an agent. REPLY is "" where that isn't possible
        "enter", "1" to "9"     Enter or a digit while the reply key is held (swallowed)
        "edit" / "record"       a separate shortcut for editing, or for a long recording (Wayland)
        "other" / "click"       something else was pressed; what it was is never looked at or kept
  Desktop()                     focused() (with "window", a number that tells two windows apart, where that can be known), paste(target), copy(target), press_enter(), modifiers_down(), shift_down(),
                                key_down(name), overlay(window id)
                                swap(words, target, stopped, done), only on X11: highlight exactly these words, which end at the cursor, and paste over them
                                windows(), front(), place(window) and picture(window): the other windows, which is in front, where one is and what it shows
  permission() / ask_permission()   what the user still has to allow, if anything
"""
import os
import sys

ASK_S = 0.25  # above the imports, which need it


def stroke(key: str, shift: bool, by_word: bool) -> str:
    """What Backspace, Delete, an arrow, Home or End does to a text: one of retouch.EDITS, or "" if that isn't known. `by_word`: with Ctrl, or Option on a Mac."""
    if by_word:
        key = {"back": "word_back", "delete": "word_delete", "left": "word_left", "right": "word_right"}.get(key, "")
    if not shift or not key or key == "back":  # Shift may still be down from the last capital
        return key
    return "" if key in ("delete", "word_delete", "word_back") else "mark_" + key


if sys.platform == "darwin":
    from .macos import HOTKEYS, Desktop, KeyWatcher, ask_permission, permission
elif sys.platform == "win32":
    from .windows import HOTKEYS, Desktop, KeyWatcher, ask_permission, permission
elif os.environ.get("XDG_SESSION_TYPE") == "wayland" or os.environ.get("WAYLAND_DISPLAY"):
    from .wayland import HOTKEYS, Desktop, KeyWatcher, ask_permission, permission
else:
    from .x11 import HOTKEYS, Desktop, KeyWatcher, ask_permission, permission

__all__ = ["HOTKEYS", "Desktop", "KeyWatcher", "ask_permission", "permission"]
