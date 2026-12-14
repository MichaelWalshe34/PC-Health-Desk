"""Small local counters for the rolling overview. Independent of diagnostic evidence."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil

from destination import local_drive


class Memory(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (key, ctypes.c_uint64) for key in ("total", "available", "page", "page_free",
                                           "virtual", "virtual_free", "extended")]


def cpu_load(first, last):
    if first is None or last is None:
        return None
    total = last[1] - first[1]
    idle = last[0] - first[0]
    if total <= 0 or not 0 <= idle <= total:
        return None
    return 100 * (total - idle) / total


def counters():
    idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
    if ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return idle.value, kernel.value + user.value


def ram():
    data = Memory()
    data.length = ctypes.sizeof(data)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)) and data.total:
        if data.available <= data.total:
            return (100 * (1 - data.available / data.total), data.total / 2**30)


def storage():
    drive = Path(os.environ.get("SystemRoot", "")).drive
    if len(drive) == 2 and local_drive(drive):
        try:
            usage = shutil.disk_usage(drive + "/")
            if usage.total:
                return drive, usage.free / 2**30, usage.total / 2**30
        except OSError:
            pass
