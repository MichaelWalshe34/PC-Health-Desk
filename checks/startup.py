"""Startup registrations and historical launch delays are independent evidence."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import PureWindowsPath
import re

from destination import DestinationError, destination
from results import Check, Finding, Table, local_time, redact
from windows_data import Query, error_text, query

HEAVY_MS = 1000
LOCATIONS = {
    "user_run": "User Run", "user_once": "User RunOnce",
    "machine_run": "Machine Run", "machine_once": "Machine RunOnce",
    "legacy_run": "Machine Run (32-bit)", "legacy_once": "Machine RunOnce (32-bit)",
    "Startup": "User Startup folder", "CommonStartup": "Shared Startup folder",
}

# Read the names of registrations only. Registry values may contain commands.
# DoNotVerify leaves folder validation to the same local guard used for reports.
STARTUP = r"""
function Read-Registration($root, $base, $scope) {
    foreach ($suffix in 'Run','RunOnce') {
        $source = if ($suffix -eq 'Run') { $scope + '_run' } else { $scope + '_once' }
        $key = $null
        try {
            $key = $root.OpenSubKey($base + $suffix, $false)
            $names = @()
            if ($key) { $names = $key.GetValueNames() }
            [pscustomobject]@{source=$source; entries=$names}
        } catch { [pscustomobject]@{source=$source; error=(Get-QueryError $_)} }
        finally { if ($key) { $key.Dispose() } }
    }
}
$base = 'SOFTWARE\Microsoft\Windows\CurrentVersion\'
Read-Registration ([Microsoft.Win32.Registry]::CurrentUser) $base 'user'
Read-Registration ([Microsoft.Win32.Registry]::LocalMachine) $base 'machine'
Read-Registration ([Microsoft.Win32.Registry]::LocalMachine) 'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\' 'legacy'

foreach ($source in 'Startup','CommonStartup') {
    try {
        $folder = [Environment]::GetFolderPath($source, 'DoNotVerify')
        [pscustomobject]@{source=$source; folder=$folder}
    } catch { [pscustomobject]@{source=$source;error=(Get-QueryError $_)} }
}

# Event 101 records individual startup delays. Never read the event message,
# path or other payload. The two duration fields are milliseconds.
try {
    $start = $scanUtc.AddDays(-30).ToString('o')
    $end = $scanUtc.ToString('o')
    $filter = "*[System[Provider[@Name='Microsoft-Windows-Diagnostics-Performance'] and EventID=101 and TimeCreated[@SystemTime >= '$start' and @SystemTime <= '$end']]]"
    $type = [System.Diagnostics.Eventing.Reader.PathType]::LogName
    $request = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new('Microsoft-Windows-Diagnostics-Performance/Operational', $type, $filter)
    $request.ReverseDirection = $true
    $reader = [System.Diagnostics.Eventing.Reader.EventLogReader]::new($request)
    $selector = [System.Diagnostics.Eventing.Reader.EventLogPropertySelector]::new([string[]]@(
        "Event/EventData/Data[@Name='Name']", "Event/EventData/Data[@Name='TotalTime']",
        "Event/EventData/Data[@Name='DegradationTime']"))
    try {
        $count = 0
        while ($null -ne ($event = $reader.ReadEvent())) {
            try {
                if (++$count -gt 50) { [pscustomobject]@{source='impact';truncated=$true}; break }
                $values = $event.GetPropertyValues($selector)
                [pscustomobject]@{source='delay';name=$values[0];total=$values[1];delay=$values[2]
                    utc=$event.TimeCreated.ToUniversalTime().ToString('o')}
            } finally { $event.Dispose() }
        }
    } finally { $reader.Dispose(); $selector.Dispose() }
} catch { [pscustomobject]@{source='impact';error=(Get-QueryError $_)} }
"""


def folder_entries(path: str) -> dict:
    """Never follow shortcuts, read file contents or touch mapped paths."""
    if not isinstance(path, str) or not PureWindowsPath(path).is_absolute():
        return {"error": "missing"}
    try:
        folder, cloud = destination(path)
        if cloud:
            return {"error": "skipped"}
        with os.scandir(folder) as items:
            names = [item.name for item in items if item.name.casefold() != "desktop.ini"
                     and item.is_file(follow_symlinks=False)]
        return {"entries": names}
    except DestinationError:
        return {"error": "skipped"}
    except PermissionError:
        return {"error": "denied"}
    except OSError:
        return {"error": "failed"}


def run(scan_time: datetime) -> Check:
    data = query(STARTUP, scan_time)
    for row in data.rows:
        if row.get("source") in ("Startup", "CommonStartup") and "folder" in row:
            row.update(folder_entries(row.pop("folder")))
    return interpret(data, scan_time)


def safe_label(name: object) -> str:
    """Hide command-like names, identifiers, local accounts and personal paths."""
    if (not isinstance(name, str) or not re.fullmatch(r"[\w .()+-]{1,70}", name)
            or not name.strip() or redact(name) != name
            or re.search(r"(?i)[a-f0-9]{12}|[0-9]{6}|(?:^| )-|\.(exe|cmd|bat|ps1|vbs) ", name)
            or re.search(r"(?i)password|secret|token|private|api[_ -]?key|licen[cs]e[_ -]?key", name)):
        return "[masked name]"
    for key in ("USERNAME", "COMPUTERNAME"):
        account = os.getenv(key, "")
        if len(account) >= 3 and account.casefold() in name.casefold():
            return "[masked name]"
    return name.strip()


def measurement(row, scan):
    when = datetime.fromisoformat(row["utc"])
    if when.tzinfo is None:
        raise ValueError
    when = when.astimezone(timezone.utc)
    if not scan - timedelta(days=30) <= when <= scan:
        return None
    delay, total = row["delay"], row["total"]
    if type(delay) is not int or type(total) is not int or not 0 < delay <= total < 0xFFFFFFFF:
        raise ValueError
    return when, safe_label(row.get("name")), total, delay


def delay_finding(record):
    when, label, total, delay = record
    return Finding(
        "Heavy startup delay recorded", "Startup history", "Warning",
        f"Event 101 · {local_time(when)} · {label} · {total:,} ms total, {delay:,} ms degradation.",
        f"Windows measured at least {HEAVY_MS:,} ms of extra launch time for this application.",
        "An update, competing disk activity or a one-off launch may explain the delay.",
        "Medium", "This is a measured historical delay. It cannot identify the current bottleneck.",
        ["Compare the event time with any slow sign-ins you remember.",
         "Review Startup apps in Task Manager. Ask support before changing unfamiliar entries."],
        "After normal use, compare sign-in times and look for newer delays. Ask support if they recur.",
        latest=when,
    )


def interpret(data: Query, scan_time: datetime) -> Check:
    gaps, findings, delays = [], [], []
    inventory = Table("Startup registrations", ["Location", "Entry name"], [])
    history = Table("Measured startup delays · event 101", ["Recorded locally", "Application",
                    "Total ms", "Degradation ms", "Review"], [])
    if data.error:
        gaps.append("Startup query · " + error_text(data.error))
    readable = 0
    for source, label in LOCATIONS.items():
        rows = [row for row in data.rows if row.get("source") == source]
        if len(rows) != 1 or not isinstance(rows[0].get("entries"), list):
            if data.error and not rows:
                continue
            error = rows[0].get("error", "malformed") if len(rows) == 1 else "malformed"
            reason = "Skipped an unavailable, redirected or cloud location." if error == "skipped" else error_text(error)
            gaps.append(f"{label} · {reason}")
            continue
        readable += 1
        for entry in rows[0]["entries"]:
            inventory.rows.append([label, safe_label(entry)])

    metrics = {"entries": len(inventory.rows)} if readable == len(LOCATIONS) and not data.error else {}
    for row in data.rows:
        if row.get("source") == "impact":
            reason = "Only the latest 50 matches were read." if row.get("truncated") else error_text(row.get("error"))
            gaps.append("Startup delay history · " + reason)
        elif row.get("source") == "delay":
            try:
                record = measurement(row, scan_time)
                if record:
                    delays.append(record)
            except (KeyError, ValueError, TypeError, OverflowError):
                gaps.append("Invalid startup timing skipped.")
    for when, name, total, delay in sorted(delays, reverse=True):
        heavy = delay >= HEAVY_MS
        history.rows.append([local_time(when), name, f"{total:,}", f"{delay:,}", "Heavy" if heavy else "Below threshold"])
        if heavy and not findings:
            findings.append(delay_finding((when, name, total, delay)))
    if not delays:
        gaps.append("Startup impact · Could not check. No usable delay measurements in the last 30 days.")
    count = str(len(inventory.rows)) if readable else "unknown"
    impact = "Could not check"
    if delays:
        impact = "1 measured delay" if len(delays) == 1 else f"{len(delays)} measured delays"
    summary = f"Registrations · {count}. Startup impact · {impact}."
    coverage = "Partial" if gaps else "Complete"
    if not readable and not delays:
        coverage = "Could not check"
    notes = [
        "Run and RunOnce names and local Startup folder files show registrations only. Entries may be "
        "disabled, temporary or duplicated. No commands, private paths or shortcut targets are shown.",
        f"Diagnostics-Performance event 101 reports selected slow launches. Heavy means at least {HEAVY_MS:,} ms "
        "of measured degradation in a record from the last 30 days. This project rule differs from Task Manager. "
        "Historical applications are not matched to registrations by name. Missing timing records cannot prove low impact.",
    ]
    return Check("Startup entries", summary, coverage, findings, list(dict.fromkeys(gaps)),
                 [table for table in (inventory, history) if table.rows], notes,
                 context_label="Inventory only" if not delays else "Measured history", metrics=metrics)
