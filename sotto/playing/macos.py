"""macOS: ScreenCaptureKit. It needs the Screen Recording permission, which the pictures of the window need too, so people are asked once.

Sound is told apart by app, never by window. That's Apple's rule for every kind of stream."""
from __future__ import annotations

import atexit
import ctypes
import os
import subprocess
import threading
import warnings
import weakref
from collections.abc import Callable
from contextlib import suppress

import numpy as np
import objc
import Quartz as Q
import ScreenCaptureKit as S
from AppKit import NSObject

# Straight from the system: PyObjC's package for this framework looks for a Swift library that isn't where it expects it, and doesn't load.
_media = ctypes.CDLL("/System/Library/Frameworks/CoreMedia.framework/CoreMedia")
_media.CMSampleBufferGetDataBuffer.restype, _media.CMSampleBufferGetDataBuffer.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
_media.CMBlockBufferGetDataLength.restype, _media.CMBlockBufferGetDataLength.argtypes = ctypes.c_size_t, [ctypes.c_void_p]
_media.CMBlockBufferCopyDataBytes.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_void_p]


_HEARD = 30  # of 32768: quieter than this is silence
warnings.filterwarnings("ignore", category=objc.ObjCPointerWarning)  # one for every piece of sound


def available() -> bool:
    return True


def permission() -> str:
    return "" if Q.CGPreflightScreenCaptureAccess() else "macOS keeps what other apps show and play to itself until you allow it. It calls this Screen & System Audio Recording."


def ask_permission() -> None:
    Q.CGRequestScreenCaptureAccess()
    subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


def mic_in_use() -> bool:
    """Does another app record? LibreWispr itself doesn't count, and neither does what listens for "Hey Siri"."""
    audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")

    def ask(obj: int, what: bytes, answer=None):
        value = answer or ctypes.c_uint32()
        size, address = ctypes.c_uint32(ctypes.sizeof(value)), _Address(int.from_bytes(what, "big"), int.from_bytes(b"glob", "big"), 0)
        failed = audio.AudioObjectGetPropertyData(ctypes.c_uint32(obj), ctypes.byref(address), 0, None, ctypes.byref(size), ctypes.byref(value))
        return 0 if failed else value.value if answer is None else size.value

    def name(app: int) -> str:
        said = ctypes.c_void_p()
        return str(objc.objc_object(c_void_p=said.value)) if ask(app, b"pbid", said) and said.value else ""  # kAudioProcessPropertyBundleID
    apps = (ctypes.c_uint32 * 512)()
    if many := ask(1, b"prs#", apps):  # kAudioHardwarePropertyProcessObjectList, from macOS 14.2 on
        recording = [a for a in apps[:many // 4] if ask(a, b"piri") and ask(a, b"ppid") != os.getpid()]  # …IsRunningInput, …PID
        return any(not n.startswith("com.apple.") or "facetime" in n.lower() for n in map(name, recording))
    mic = ask(1, b"dIn ")  # the default input device
    return bool(mic and ask(mic, b"gone"))  # kAudioDevicePropertyDeviceIsRunningSomewhere: it can't be told for whom


class _Listener(NSObject):
    """Gets the sound from the system, on a thread of the system's."""

    def initWithPut_ended_(self, put, ended):
        self = objc.super(_Listener, self).init()
        if self is not None:
            self.put, self.ended = put, ended
        return self

    @objc.typedSelector(b"v@:@^vq")
    def stream_didOutputSampleBuffer_ofType_(self, stream, buffer, kind):
        if kind != S.SCStreamOutputTypeAudio or not buffer:
            return
        address = buffer if isinstance(buffer, int) else buffer.pointerAsInteger
        block = _media.CMSampleBufferGetDataBuffer(address)
        size = _media.CMBlockBufferGetDataLength(block) if block else 0
        data = ctypes.create_string_buffer(size)
        if size and not _media.CMBlockBufferCopyDataBytes(block, 0, size, data):
            x = np.frombuffer(data.raw, "<f4")
            self.put((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())

    def stream_didStopWithError_(self, stream, error):
        self.ended(str(error.localizedDescription()) if error else "")


def _wait(start: Callable, seconds: float = 8):
    """Run something that answers through a block, and wait for the answer."""
    got, done = [], threading.Event()

    def answer(*a):
        got.extend(a)
        done.set()
    start(answer)
    if not done.wait(seconds):
        raise OSError("macOS didn't answer")
    return got


class _Stream:
    """One capture without a picture. window 0: everything but this app."""

    def __init__(self, window: int, put: Callable[[bytes], None], ended: Callable[[str], None]):
        content, error = _wait(lambda b: S.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(False, False, b))
        if content is None:
            raise OSError(str(error.localizedDescription()) if error else "not allowed")
        if not content.displays():
            raise OSError("no screen")
        if window:
            app = next((x.owningApplication() for x in content.windows() if x.windowID() == window), None)
            if app is None:
                raise OSError("the window is gone")
            # The app on a screen, not its window: that goes on when the window is minimised, or moves to full screen as another one.
            what = S.SCContentFilter.alloc().initWithDisplay_includingApplications_exceptingWindows_(content.displays()[0], [app], [])
        else:
            what = S.SCContentFilter.alloc().initWithDisplay_excludingApplications_exceptingWindows_(content.displays()[0], [], [])
        how = S.SCStreamConfiguration.alloc().init()
        how.setCapturesAudio_(True)
        how.setExcludesCurrentProcessAudio_(True)
        how.setSampleRate_(16000)  # one of the four rates Apple supports
        how.setChannelCount_(1)
        how.setWidth_(2)  # a picture can't be turned off, only made as small as possible
        how.setHeight_(2)
        self._listener = _Listener.alloc().initWithPut_ended_(put, ended)
        self._stream = S.SCStream.alloc().initWithFilter_configuration_delegate_(what, how, self._listener)
        ok, error = self._stream.addStreamOutput_type_sampleHandlerQueue_error_(self._listener, S.SCStreamOutputTypeAudio, None, None)
        if not ok:
            raise OSError(str(error))
        (error,) = _wait(self._stream.startCaptureWithCompletionHandler_)
        if error is not None:
            raise OSError(str(error.localizedDescription()))

    def stop(self) -> None:
        """And wait until macOS has: up to then it calls the listener, and crashes if Python is gone by that time."""
        self._listener.put = lambda pcm: None
        with suppress(OSError):
            _wait(self._stream.stopCaptureWithCompletionHandler_, 3)


class Playing:
    """`pid` isn't used here: the system finds the app by its window."""

    def __init__(self, pid: int = 0, name: str = "", window: int = 0):
        self.window = window
        self.alone = self._stopped = False
        self.trouble = ""
        self.ways: list[str] = []  # what was started, for the test
        self._wake = threading.Event()
        self._overs: list[threading.Event] = []
        self._threads: list[threading.Thread] = []
        _all.add(self)

    def start(self, new_lane: Callable) -> None:
        for own in (True, False) if self.window else (False,):
            self._threads.append(threading.Thread(target=self._run, args=(new_lane(), own), name="sotto-playing" if own else "sotto-playing-all", daemon=True))
            self._threads[-1].start()

    def _run(self, lane, own: bool) -> None:
        over = threading.Event()
        self._overs.append(over)

        def put(pcm: bytes) -> None:
            if own and not self.alone and np.abs(np.frombuffer(pcm, "<i2").astype(np.int32)).max(initial=0) > _HEARD:
                self.alone = True  # from here on, only the app is heard
                self._wake.set()
            if own == self.alone:
                lane.put(pcm)

        def ended(why: str) -> None:
            self.trouble = why
            over.set()
        while not self._stopped and (own or not self.alone):
            over.clear()
            stream = None
            try:
                with objc.autorelease_pool():
                    stream = _Stream(self.window if own else 0, put, ended)
                self.ways.append("app" if own else "everything but LibreWispr")
                while not self._stopped and not over.is_set() and (own or not self.alone):
                    self._wake.wait(0.5) if not own else over.wait(0.5)
            except OSError as e:
                self.trouble = f"{'the app' if own else 'everything'}: {e}"
                if own and not self.alone:
                    break
                (over if own else self._wake).wait(3)  # once only the app is heard, nobody else records anything, so this has to work again
            if stream:
                stream.stop()
        lane.over = True

    def stop(self) -> None:
        self._stopped = True
        for e in (self._wake, *self._overs):
            e.set()


_all: weakref.WeakSet[Playing] = weakref.WeakSet()


@atexit.register
def _end() -> None:
    """LibreWispr quits, perhaps in the middle of a capture."""
    for p in list(_all):
        p.stop()
    for p in list(_all):
        for t in p._threads:
            t.join(4)
