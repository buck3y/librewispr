import sys

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("X11 only", allow_module_level=True)

from sotto.desktop.x11 import _worth_keeping


def test_one_form_of_the_text_and_one_of_the_picture():
    assert _worth_keeping(["TIMESTAMP", "TARGETS", "MULTIPLE", "SAVE_TARGETS", "image/jpeg", "image/png", "image/bmp", "application/ico", "audio/x-riff"]) == ["image/png"]
    assert _worth_keeping(["TARGETS", "COMPOUND_TEXT", "STRING", "UTF8_STRING", "text/plain", "text/plain;charset=utf-8", "text/html"]) == ["UTF8_STRING", "text/html"]
    assert _worth_keeping(["TARGETS", "image/tiff", "image/svg+xml"]) == ["image/svg+xml", "image/tiff"]


def test_files_and_secrets_stay_what_they_are():
    kept = _worth_keeping(["UTF8_STRING", "application/x-kde-cutselection", "text/uri-list", "x-special/gnome-copied-files", "x-kde-passwordManagerHint"])
    assert kept[:3] == ["UTF8_STRING", "text/uri-list", "x-kde-passwordManagerHint"] and set(kept[3:]) == {"application/x-kde-cutselection", "x-special/gnome-copied-files"}
    assert _worth_keeping([]) == []
