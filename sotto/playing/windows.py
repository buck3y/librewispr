"""Windows: WASAPI loopback, through plain ctypes. One app and everything it started where Windows can do that, otherwise what the speakers get.
Microsoft promises it from build 20348 on, and others have found it working since Windows 10 version 2004.

After Microsoft's own sample, "Application loopback audio capture": the app's sound comes from a virtual device that is activated with its
process number. It hands over silence as nothing at all, which Mixed fills in."""
from __future__ import annotations

import ctypes
import os
import threading
import time
from collections.abc import Callable
from ctypes import POINTER, byref, c_void_p, wintypes as w

import numpy as np

_ole = ctypes.WinDLL("ole32")
_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.CreateEventW.restype = w.HANDLE
_kernel.CreateEventW.argtypes = [c_void_p, w.BOOL, w.BOOL, w.LPCWSTR]
_kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
_kernel.CloseHandle.argtypes = [w.HANDLE]
_us = os.getpid()  # left out when everything is recorded, with everything it started
_LOOPBACK, _EVENT, _CONVERT, _GOOD = 0x00020000, 0x00040000, 0x80000000, 0x08000000  # AUDCLNT_STREAMFLAGS_…
_SILENT = 2  # AUDCLNT_BUFFERFLAGS_SILENT
_HEARD = 30  # of 32768: converting the sound leaves a trace of noise in perfect silence


class _GUID(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_ubyte * 16)]

    def __init__(self, text: str):
        super().__init__()
        _ole.CLSIDFromString(ctypes.c_wchar_p(text), byref(self))


_IUnknown = _GUID("{00000000-0000-0000-C000-000000000046}")
_IAgileObject = _GUID("{94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90}")
_ICompletionHandler = _GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
_IAudioClient = _GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
_IAudioCaptureClient = _GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
_MMDeviceEnumerator, _IMMDeviceEnumerator = _GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), _GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")


class _Format(ctypes.Structure):  # WAVEFORMATEX
    _pack_ = 1
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("per_second", w.DWORD), ("block", w.WORD), ("bits", w.WORD), ("extra", w.WORD)]


class _Params(ctypes.Structure):  # AUDIOCLIENT_ACTIVATION_PARAMS
    _fields_ = [("type", ctypes.c_int), ("pid", w.DWORD), ("mode", ctypes.c_int)]


class _Blob(ctypes.Structure):  # a PROPVARIANT holding a BLOB
    _fields_ = [("vt", w.USHORT), ("r1", w.WORD), ("r2", w.WORD), ("r3", w.WORD), ("size", w.ULONG), ("data", c_void_p)]


def _call(obj, n: int, *args, types: tuple = ()) -> None:
    """Method number n of a COM object. Raises OSError when it reports a failure."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
    ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *types)(table[n])(obj, *args)


def _release(obj) -> None:
    if obj:
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
        ctypes.WINFUNCTYPE(w.ULONG, c_void_p)(table[2])(obj)


class _Handler:
    """The smallest possible COM object: Windows calls it on a thread of its own once the virtual device is ready."""

    def __init__(self):
        self.ready = threading.Event()
        query = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, POINTER(_GUID), POINTER(c_void_p))
        count = ctypes.WINFUNCTYPE(w.ULONG, c_void_p)
        done = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, c_void_p)

        def ask(me, what, out):
            known = bytes(what[0].raw) in (bytes(g.raw) for g in (_IUnknown, _IAgileObject, _ICompletionHandler))
            out[0] = me if known else None
            return 0 if known else -2147467262  # E_NOINTERFACE

        def completed(me, operation):
            self.ready.set()
            return 0
        # Kept alive by Python for as long as this object is, so there's nothing to count.
        self._methods = (query(ask), count(lambda me: 2), count(lambda me: 1), done(completed))
        self._table = (c_void_p * 4)(*(ctypes.cast(m, c_void_p).value for m in self._methods))
        self._object = (c_void_p * 1)(ctypes.addressof(self._table))
        self.pointer = c_void_p(ctypes.addressof(self._object))


_handlers: list[_Handler] = []  # Windows may hold on to one a little longer than we do


def _process_client(pid: int, others: bool) -> c_void_p:
    """The sound of a process and its children, or of all `others`. OSError where Windows is too old for it."""
    activate = ctypes.WinDLL("mmdevapi").ActivateAudioInterfaceAsync
    activate.restype = ctypes.HRESULT
    activate.argtypes = [w.LPCWSTR, POINTER(_GUID), POINTER(_Blob), c_void_p, POINTER(c_void_p)]
    params = _Params(1, pid, int(others))  # AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK
    blob = _Blob(65, 0, 0, 0, ctypes.sizeof(params), ctypes.addressof(params))  # VT_BLOB
    handler, operation = _Handler(), c_void_p()
    _handlers.append(handler)
    activate("VAD\\Process_Loopback", byref(_IAudioClient), byref(blob), handler.pointer, byref(operation))
    try:
        if not handler.ready.wait(5):
            raise OSError("the audio device didn't answer")
        result, client = ctypes.c_long(), c_void_p()
        _call(operation, 3, byref(result), byref(client), types=(POINTER(ctypes.c_long), POINTER(c_void_p)))
        if result.value < 0 or not client:
            raise OSError(f"no process loopback: {result.value & 0xFFFFFFFF:08x}")
        return client
    finally:
        _release(operation)


def _speaker_client() -> c_void_p:
    """What the default speakers get, whoever plays it."""
    devices, device, client = c_void_p(), c_void_p(), c_void_p()
    create = _ole.CoCreateInstance
    create.restype = ctypes.HRESULT
    create(byref(_MMDeviceEnumerator), None, 23, byref(_IMMDeviceEnumerator), byref(devices))
    try:
        _call(devices, 4, 0, 0, byref(device), types=(ctypes.c_int, ctypes.c_int, POINTER(c_void_p)))  # GetDefaultAudioEndpoint(eRender, eConsole)
        _call(device, 3, byref(_IAudioClient), 23, None, byref(client), types=(POINTER(_GUID), w.DWORD, c_void_p, POINTER(c_void_p)))
        return client
    finally:
        _release(device)
        _release(devices)


def _record(client: c_void_p, put: Callable[[bytes], None], running: Callable[[], bool]) -> None:
    capture, signal, rate = c_void_p(), _kernel.CreateEventW(None, False, False, None), 0
    try:
        for rate, channels in ((16000, 1), (48000, 2)):  # Windows converts. If it won't go all the way down, the rest is done here
            f = _Format(1, channels, rate, rate * channels * 2, channels * 2, 16, 0)
            try:
                _call(client, 3, 0, _LOOPBACK | _EVENT | _CONVERT | _GOOD, 2_000_000, 0, byref(f), None,  # Initialize, shared, 200 ms
                      types=(ctypes.c_int, w.DWORD, ctypes.c_longlong, ctypes.c_longlong, POINTER(_Format), c_void_p))
                break
            except OSError:
                if rate == 48000:
                    raise
        _call(client, 13, signal, types=(w.HANDLE,))  # SetEventHandle
        _call(client, 14, byref(_IAudioCaptureClient), byref(capture), types=(POINTER(_GUID), POINTER(c_void_p)))  # GetService
        _call(client, 10)  # Start
        size, data, frames, flags = w.UINT(), c_void_p(), w.UINT(), w.DWORD()
        while running():
            _kernel.WaitForSingleObject(signal, 20)
            while True:
                _call(capture, 5, byref(size), types=(POINTER(w.UINT),))  # GetNextPacketSize
                if not size.value:
                    break
                _call(capture, 3, byref(data), byref(frames), byref(flags), None, None, types=(POINTER(c_void_p), POINTER(w.UINT), POINTER(w.DWORD), c_void_p, c_void_p))
                n = frames.value * f.block
                pcm = bytes(n) if flags.value & _SILENT or not data else ctypes.string_at(data, n)
                _call(capture, 4, frames.value, types=(w.UINT,))  # ReleaseBuffer
                put(pcm if rate == 16000 else _down(pcm))
        _call(client, 11)  # Stop
    finally:
        _release(capture)
        _release(client)
        _kernel.CloseHandle(signal)


def _down(pcm: bytes) -> bytes:
    """48 kHz stereo to 16 kHz mono. Packets are whole hundredths of a second, so nothing is left over."""
    x = np.frombuffer(pcm, "<i2").astype(np.int32)
    return (x[:len(x) // 6 * 6].reshape(-1, 6).sum(1) // 6).astype("<i2").tobytes()


def available() -> bool:
    return True


def permission() -> str:
    return ""


def ask_permission() -> None:
    pass


def mic_in_use() -> bool:
    """Windows keeps a list of which app used the microphone when. An app that is using it now has no end time yet."""
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"

    def names(path: str) -> list[str]:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        except OSError:
            return []
    for path in [f"{base}\\{n}" for n in names(base) if n != "NonPackaged"] + [f"{base}\\NonPackaged\\{n}" for n in names(base + r"\NonPackaged")]:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                if winreg.QueryValueEx(k, "LastUsedTimeStop")[0] == 0 and winreg.QueryValueEx(k, "LastUsedTimeStart")[0] and "sotto" not in path.lower():
                    return True
        except OSError:
            continue
    return False


class Playing:
    def __init__(self, pid: int = 0, name: str = "", window: int = 0):
        # Store apps live in a window that belongs to Windows itself. Their own process isn't known here.
        self.pid = 0 if name.lower() == "applicationframehost" else pid
        self.alone = self._stopped = False
        self.trouble = ""
        self.ways: list[str] = []  # how each sound is recorded, for the test

    def start(self, new_lane: Callable) -> None:
        if self.pid:
            threading.Thread(target=self._run, args=(new_lane(), True), name="sotto-playing", daemon=True).start()
        threading.Thread(target=self._run, args=(new_lane(), False), name="sotto-playing-all", daemon=True).start()

    def _run(self, lane, own: bool) -> None:
        def put(pcm: bytes) -> None:
            if own and not self.alone and np.abs(np.frombuffer(pcm, "<i2").astype(np.int32)).max(initial=0) > _HEARD:
                self.alone = True  # from here on, only the app is heard
            if own == self.alone:
                lane.put(pcm)
        _ole.CoInitializeEx(None, 0)  # multithreaded
        try:
            while not self._stopped and (own or not self.alone):  # again when the speakers change
                try:
                    try:
                        client = _process_client(self.pid if own else _us, others=not own)
                        self.ways.append("app" if own else "everything but LibreWispr")
                    except (OSError, AttributeError):
                        if own:
                            return
                        client = _speaker_client()
                        self.ways.append("speakers")
                    _record(client, put, lambda: not self._stopped and (own or not self.alone))
                except OSError as e:
                    self.trouble = str(e)
                    time.sleep(1)
        finally:
            lane.over = True
            _ole.CoUninitialize()

    def stop(self) -> None:
        self._stopped = True
