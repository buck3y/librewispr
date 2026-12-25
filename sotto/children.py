"""Programs that must not outlive LibreWispr. A model holds gigabytes, and nobody would know where they went if the app was killed or crashed and left it behind."""
from __future__ import annotations

import subprocess
import threading

from .system import WINDOWS

# The shell starts a watcher and then becomes the program itself, so the process number is the program's. The watcher reads from a pipe that nobody writes to. It ends
# when LibreWispr does, however that happens. By then the number may belong to something else, so the watcher looks at the name first.
_WATCHED = """exec 3<&0; p=$$; w=${1##*/}
{ cat <&3 >/dev/null 2>&1; n=$(cat /proc/$p/comm 2>/dev/null || ps -o comm= -p $p); case "${n##*/}" in "") ;; "$(printf %.15s "$w")"|"$w") kill -9 $p;; esac; } &
shift; exec 3<&- "$@" </dev/null"""
_lock, _job = threading.Lock(), None


def start(command: list[str], **options) -> subprocess.Popen:
    """Like Popen without input and output, but ends when LibreWispr does. `command` may begin with nice."""
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, **options}
    if WINDOWS:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, **quiet)
        _bind(process)
        return process
    name = command[3] if command[0] == "nice" else command[0]
    return subprocess.Popen(["/bin/sh", "-c", _WATCHED, "sh", name, *command], stdin=subprocess.PIPE, **quiet)


def end(process: subprocess.Popen) -> None:
    """At once, and with its watcher."""
    process.kill()
    if process.stdin:
        process.stdin.close()
    process.wait()


def _bind(process: subprocess.Popen) -> None:
    """Windows ends everything in a job when the last program that knows the job is gone."""
    global _job
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    with _lock:
        if not _job:
            job, limits = kernel.CreateJobObjectW(None, None), Extended()
            limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                return
            _job = job  # stays open for as long as this program runs
        kernel.AssignProcessToJobObject(_job, int(process._handle))
