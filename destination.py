"""Validate a Windows destination without probing a remote path first."""
import ctypes
from ctypes import wintypes
from datetime import datetime
import os
from pathlib import Path, PureWindowsPath
import re
import uuid


class DestinationError(OSError):
    pass


def desktop() -> str:
    # FOLDERID_Desktop, KF_FLAG_DONT_VERIFY. Never ask the shell to test or
    # create a redirected Desktop, which could otherwise contact a file server.
    folder = uuid.UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le
    result = ctypes.c_wchar_p()
    code = ctypes.windll.shell32.SHGetKnownFolderPath(
        ctypes.byref(ctypes.create_string_buffer(folder)), 0x4000, None, ctypes.byref(result))
    try:
        if code != 0 or not result.value:
            raise DestinationError("Windows Desktop unavailable.")
        return result.value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(result)


def local_drive(drive: str) -> bool:
    # Query the local DOS device namespace BEFORE any filesystem access.
    # Treat unknown mappings, SUBST aliases and network redirectors as unsafe.
    device = ctypes.create_unicode_buffer(32768)
    found = ctypes.windll.kernel32.QueryDosDeviceW(drive, device, len(device))
    return bool(found and re.fullmatch(r"\\Device\\HarddiskVolume\d+", device.value, re.I))


def attributes(path: str) -> int:
    read = ctypes.windll.kernel32.GetFileAttributesW
    read.restype = wintypes.DWORD
    return read(path)


def destination(requested: str | None) -> tuple[Path, bool]:
    value = desktop() if requested is None else requested
    raw = PureWindowsPath(value)
    if not value or (raw.anchor and not re.fullmatch(r"[a-zA-Z]:\\", raw.anchor)):
        raise DestinationError("Use a local drive path.")
    if not raw.is_absolute():
        raw = PureWindowsPath(os.getcwd()) / raw
    if not re.fullmatch(r"[a-zA-Z]:", raw.drive) or not local_drive(raw.drive):
        raise DestinationError("The location is remote or could not be verified as local.")
    cloud = any(p.lower().startswith(("onedrive", "dropbox", "google drive", "icloud"))
                for p in raw.parts)
    current = PureWindowsPath(raw.anchor)
    for part in raw.parts[1:]:
        if part.endswith((" ", ".")) or ":" in part or "\0" in part:
            raise DestinationError("Use an existing local folder without parent traversal.")
        current /= part
        flags = attributes(str(current))
        if flags == 0xFFFFFFFF or not flags & 0x10:
            raise DestinationError("The folder is unavailable.")
        # Reparse points include junctions to UNC targets and cloud placeholders.
        # Reject even apparently local links instead of resolving their targets.
        if flags & (0x400 | 0x1000 | 0x40000 | 0x400000):
            raise DestinationError("A link, offline folder or cloud placeholder was skipped.")
    return Path(str(raw)), cloud


def location(path: Path, requested: str | None) -> str:
    """Give a precise local reference without exposing the account or personal folders."""
    for key in ("LOCALAPPDATA", "USERPROFILE", "OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        base = os.environ.get(key)
        if base and path.is_relative_to(base):
            relative = path.relative_to(base)
            if all(p.lower() in ("desktop", "onedrive", "documents") for p in relative.parts[:-1]):
                return f"%{key}%\\{relative}"
    if requested is None:
        return "shell:Desktop\\" + path.name
    # Prefer a relative path from the launching folder. Never echo private
    # directory names supplied on the command line. The README sets $OutputDir.
    folder = path.parent
    if folder.is_relative_to(Path.cwd()):
        folder = folder.relative_to(Path.cwd())
    if all(p.casefold() in {"work", "live", "exe", "reports", "test-reports", "outputs",
                            "pc-health-desk", "desktop"} for p in folder.parts if p != folder.anchor):
        return str(folder) + ("" if str(folder).endswith("\\") else "\\") + path.name
    return "$OutputDir\\" + path.name + "  ($OutputDir is the folder passed to --output-dir)"


def save(directory: Path, content: str | bytes, scan: datetime, *, kind="report") -> Path:
    prefix, extension = {"report": ("PC-Health-Desk", ".html"),
                         "pdf": ("PC-Health-Desk", ".pdf"),
                         "snapshot": ("PC-Health-Desk", ".phd.json"),
                         "comparison": ("PC-Health-Desk-Changes", ".html")}[kind]
    stem = prefix + scan.astimezone().strftime("_%Y-%m-%d_%H-%M-%S")
    for number in range(1000):
        suffix = "" if not number else f"_{number}"
        path = directory / f"{stem}{suffix}{extension}"
        try:
            # The OS atomically rejects an existing name, even during simultaneous runs.
            binary = isinstance(content, bytes)
            with path.open("xb" if binary else "x", encoding=None if binary else "utf-8") as handle:
                handle.write(content)
            return path
        except FileExistsError:
            continue
    raise DestinationError("Too many reports with the same timestamp.")
