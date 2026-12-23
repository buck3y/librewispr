"""Watching the dictation key, knowing which app has focus, and pasting into it.

Every backend provides the same names:

  HOTKEYS                       {setting: label} for keys that can be the dictation key
  KeyWatcher(hotkey, on_key)    a thread calling on_key(what, time) with
        "down" / "up"           the dictation key
        "space"                 Space while the dictation key is held (swallowed, so apps don't see it)
        "escape"                Escape, only while capture_escape(True) (also swallowed)
        "other" / "click"       something else was pressed; what it was is never looked at or kept
  Desktop()                     focused(), paste(target), modifiers_down(), key_down(name), overlay(window id)
  permission() / ask_permission()   what the user still has to allow, if anything
"""
import sys

if sys.platform == "darwin":
    from .macos import HOTKEYS, Desktop, KeyWatcher, ask_permission, permission
elif sys.platform == "win32":
    from .windows import HOTKEYS, Desktop, KeyWatcher, ask_permission, permission
else:
    from .x11 import HOTKEYS, Desktop, KeyWatcher, ask_permission, permission

__all__ = ["HOTKEYS", "Desktop", "KeyWatcher", "ask_permission", "permission"]
