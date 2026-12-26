"""Just enough of macOS to load desktop/macos.py elsewhere: its clipboard, its list of allowed apps, and events with their flags."""
import importlib.util
import sys
import types
from pathlib import Path


class Item:
    """NSPasteboardItem. Bound to the clipboard it was written to, so a second time is an error."""

    def __init__(self):
        self.forms, self.from_, self.written = {}, None, False

    alloc = classmethod(lambda cls: cls())

    def init(self):
        return self

    def types(self):
        return list(self.forms)

    def setData_forType_(self, data, kind):
        self.forms[kind] = data

    setString_forType_ = setData_forType_

    def setDataProvider_forTypes_(self, provider, kinds):
        """As in macOS: no, if its class doesn't say that it can do this."""
        if "NSPasteboardItemDataProvider" not in provider.protocols:
            return False
        self.from_ = provider
        self.forms.update(dict.fromkeys(kinds))
        return True

    def dataForType_(self, kind):
        if self.forms.get(kind) is None and self.from_:
            self.from_.pasteboard_item_provideDataForType_(None, self, kind)
        return self.forms.get(kind)


class NSObject:
    protocols = ()

    def __init_subclass__(cls, protocols=(), **more):
        super().__init_subclass__(**more)
        cls.protocols = protocols

    alloc = classmethod(lambda cls: cls())

    def init(self):
        return self


class Board:
    def __init__(self):
        self.items, self.count = [], 1

    def generalPasteboard(self):
        return self

    def pasteboardItems(self):
        return self.items

    def changeCount(self):
        return self.count

    def clearContents(self):
        self.items, self.count = [], self.count + 1

    def writeObjects_(self, items):
        assert not any(i.written for i in items)
        for i in items:
            i.written = True
        self.items += items
        return True

    def copy(self, *items):
        """The user copies something in another app."""
        self.clearContents()
        for forms in items:
            i = Item()
            i.forms = dict(forms)
            self.writeObjects_([i])


class Constants(types.ModuleType):
    """Every constant that is asked for is a number of its own."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        value = 1 << 40 + len(vars(self))
        setattr(self, name, value)
        return value


def load(monkeypatch, tmp_path, listed=True, version="26.4"):
    mac = types.SimpleNamespace(listed=listed, posts=listed, board=Board(), version=version, prefs={}, calls=[])
    ax, objc, appkit, quartz = types.ModuleType("ApplicationServices"), types.ModuleType("objc"), types.ModuleType("AppKit"), Constants("Quartz")
    ax.AXIsProcessTrusted = lambda: mac.listed
    quartz.CGPreflightPostEventAccess = lambda: mac.posts
    quartz.kCGEventFlagMaskShift, quartz.kCGEventFlagMaskControl, quartz.kCGEventFlagMaskAlternate, quartz.kCGEventFlagMaskCommand, quartz.kCGEventFlagMaskSecondaryFn = 0x20000, 0x40000, 0x80000, 0x100000, 0x800000
    quartz.CGEventGetFlags, quartz.CGEventGetIntegerValueField = (lambda e: e["flags"]), lambda e, field: e.get(field, 0)
    appkit.NSObject, objc.protocolNamed = NSObject, lambda name: name
    appkit.NSPasteboard, appkit.NSPasteboardItem = mac.board, Item
    appkit.NSPasteboardTypeString = "public.utf8-plain-text"
    appkit.NSData = types.SimpleNamespace(data=lambda: b"")
    cf = types.ModuleType("CoreFoundation")
    cf.CFPreferencesCopyAppValue = lambda key, domain: mac.prefs.get((domain, key))
    cf.CFPreferencesSetAppValue = lambda key, value, domain: mac.prefs.update({(domain, key): value})
    cf.CFPreferencesAppSynchronize = lambda domain: mac.calls.append(domain)
    for name, module in (("CoreFoundation", cf), ("ApplicationServices", ax), ("objc", objc), ("AppKit", appkit), ("Quartz", quartz)):
        monkeypatch.setitem(sys.modules, name, module)

    def no_library(name, *a, **k):
        raise OSError(name)

    def start():
        """LibreWispr, started anew."""
        spec = importlib.util.spec_from_file_location("sotto.desktop.macos", Path(__file__).parents[1] / "sotto/desktop/macos.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, "sotto.desktop.macos", module)
        spec.loader.exec_module(module)
        monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout=mac.version + "\n"))
        module._ALLOWED, module._GLOBE = tmp_path / "allowed", tmp_path / "globe"
        monkeypatch.setattr(module.ctypes, "CDLL", no_library)
        module._before = False
        return module
    mac.start, mac.quartz = start, quartz
    return mac
