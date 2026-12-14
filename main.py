"""Run the local checks and always print the results before attempting a save."""
import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
import sys
import time

from checks import battery, crash_events, disk_space, performance, physical_disks, sensors, system_info
from checks import defender, devices, event_history, integrity, services, updates
from checks import adapters, connectivity, startup
import snapshots
from destination import DestinationError, destination, location, save
from report import comparison_html, comparison_text, html_report, terminal
from results import Check, VERSION

CHECKS = (
    ("System information", system_info.run),
    ("Disk space", disk_space.run),
    ("Crash and shutdown history", crash_events.run),
    ("Performance sample", performance.run),
    ("Physical disk health", physical_disks.run),
    ("Temperatures and fans", sensors.run),
    ("Battery", battery.run),
    ("Windows event history", event_history.run),
    ("Device Manager", devices.run),
    ("Windows Update and restart", updates.run),
    ("Defender protection", defender.run),
    ("System integrity history", integrity.run),
    ("Windows services", services.run),
    ("Startup entries", startup.run),
    ("Local adapters", adapters.run),
    ("External connectivity", connectivity.run),
)


def collect(scan: datetime, *, approved=False, progress=None, cancelled=None) -> list[Check]:
    checks = []
    for name, run in CHECKS:
        if cancelled and cancelled():
            break
        if progress:
            progress(len(checks), name)
        try:
            if name == connectivity.NAME:
                checks.append(run(scan, approved=approved))
            else:
                checks.append(run(scan))
        except Exception:
            # A broken collector must not discard other checks. Raw exception
            # messages may contain local names or path information.
            checks.append(Check(name, "No usable result.", "Could not check",
                                gaps=["Unexpected check error. Retry and tell support which check failed."]))
    return checks


def ask_network() -> bool:
    print("Optional connectivity test · one attempt per destination")
    print("Configured DNS resolver, direct HTTPS HEAD / on port 443, and ICMP echo to")
    print("  " + ", ".join(connectivity.TARGETS))
    print("These services can see your public IP. No report data is sent. Approval lasts one scan.")
    try:
        return input("Type YES to allow this round or press Enter to stay offline. ").strip() == "YES"
    except (EOFError, KeyboardInterrupt):
        return False


def compare_files(files, requested):
    try:
        first, last = (snapshots.load_snapshot(path) for path in files)
        tables = snapshots.compare(first, last)
        interval = snapshots.period(first, last)
    except (OSError, ValueError, RecursionError, OverflowError):
        print("Cannot compare. Use two valid local .phd.json files, older first. "
              "Keep demo and real scans separate. Avoid links and synced folders.")
        return 2
    print(comparison_text(tables, interval, first["demo"]), flush=True)
    if requested is not None:
        try:
            folder, cloud = destination(requested)
            if cloud:
                raise DestinationError("Choose a local folder outside cloud sync.")
            path = save(folder, comparison_html(tables, interval, first["demo"]),
                        datetime.now(timezone.utc), kind="comparison")
            print("Saved · " + location(path, requested))
        except (OSError, ValueError):
            print("Comparison could not be saved. Retry with --output-dir and a writable local folder.")
            return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Read-only local Windows diagnostics")
    parser.add_argument("--output-dir", help="existing local folder (default: Windows Desktop)")
    parser.add_argument("--connectivity", action="store_true", help="ask before one round of external tests")
    parser.add_argument("--save-snapshot", action="store_true", help="also save a limited .phd.json snapshot")
    parser.add_argument("--compare", nargs=2, metavar=("OLDER", "NEWER"),
                        help="compare local snapshots without scanning. Add --output-dir for HTML")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    if os.name != "nt" or sys.maxsize <= 2**32 or sys.getwindowsversion().major < 10:
        print("Use 64-bit Python 3.11 or newer on Windows 10 or 11 x64.")
        return 2

    if args.compare:
        if args.connectivity or args.save_snapshot:
            print("Use --compare separately from scan options.")
            return 2
        return compare_files(args.compare, args.output_dir)
    if args.save_snapshot and not args.output_dir:
        print("Snapshots require an explicit local --output-dir outside cloud sync.")
        return 2
    approved = args.connectivity and ask_network()
    start = time.monotonic()
    scan = datetime.now(timezone.utc)
    if sys.stdout.isatty():
        print("Reading local Windows data and sampling performance. This may take a moment.", flush=True)
    checks = collect(scan, approved=approved)
    seconds = time.monotonic() - start
    print(terminal(checks, scan, seconds), flush=True)
    try:
        directory, cloud = destination(args.output_dir)
        if args.save_snapshot and cloud:
            raise DestinationError("Choose a folder outside cloud sync for snapshots. No files saved.")
        if cloud:
            print("Warning · This folder appears cloud-synced. Its sync client may upload the report.",
                  flush=True)
        path = save(directory, html_report(checks, scan, seconds), scan)
        print("Saved · " + location(path, args.output_dir))
    except (OSError, ValueError) as error:
        if isinstance(error, DestinationError):
            print(str(error))
        else:
            print("Could not save the report. Check free space and write access.")
        command = r".\PC-Health-Desk-CLI.exe" if getattr(sys, "frozen", False) else r".\.venv\Scripts\python.exe .\main.py"
        print("Choose an existing writable local folder. Retry from the application folder in PowerShell:")
        option = " --save-snapshot" if args.save_snapshot else ""
        print(command + option + ' --output-dir "$env:LOCALAPPDATA"')
        return 1
    if args.save_snapshot:
        try:
            data = json.dumps(snapshots.capture(checks, scan), indent=2)
            path = save(directory, data, scan, kind="snapshot")
            print("Snapshot · " + location(path, args.output_dir))
        except (ValueError, OSError, KeyError):
            print("HTML saved. Snapshot unavailable. Check the local folder and scan again to retry.")
            return 1
    return 0


def launched_alone() -> bool:
    # The PyInstaller one-file bootloader and its child can share a console.
    # A terminal shell adds another process. Never block pipes or argument runs.
    if (os.name != "nt" or not getattr(sys, "frozen", False) or len(sys.argv) != 1
            or not sys.stdin.isatty() or not sys.stdout.isatty()):
        return False
    process_ids = (ctypes.c_ulong * 3)()
    return ctypes.windll.kernel32.GetConsoleProcessList(process_ids, 3) in (1, 2)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    code = main()
    if launched_alone():
        try:
            input("Press Enter to close.")
        except EOFError:
            pass
    raise SystemExit(code)
