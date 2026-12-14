"""Read two independent, local sources. Count records, never infer a crash total."""

import re
from datetime import datetime, timedelta, timezone

from results import Check, Finding, Table, local_time
from windows_data import Query, error_text, query

POWER = "Microsoft-Windows-Kernel-Power"
WER = "Microsoft-Windows-WER-SystemErrorReporting"

# EventLogReader returns null at the end of a readable log, and throws on failure.
# Only fixed provider/ID pairs and the scanner's own UTC clock enter the XPath.
EVENTS = r"""
$start = $scanUtc.AddDays(-30).ToString('o')
$end = $scanUtc.ToString('o')
$filter = "*[System[TimeCreated[@SystemTime >= '$start' and @SystemTime <= '$end'] and
    ((Provider[@Name='Microsoft-Windows-Kernel-Power'] and EventID=41) or
     (Provider[@Name='Microsoft-Windows-WER-SystemErrorReporting'] and EventID=1001))]]"
$type = [System.Diagnostics.Eventing.Reader.PathType]::LogName
$request = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new('System', $type, $filter)
$request.ReverseDirection = $true
$reader = [System.Diagnostics.Eventing.Reader.EventLogReader]::new($request)
# Select the named stop-code field, excluding dump paths, report IDs and messages.
$selector = $null
try {
    $seen = 0
    while ($null -ne ($item = $reader.ReadEvent())) {
        try {
            if (++$seen -gt 500) {
                [pscustomobject]@{ status='truncated' }
                break
            }
            $code = $null
            if ($item.Id -eq 1001) {
                try {
                    if ($null -eq $selector) {
                        $selector = [System.Diagnostics.Eventing.Reader.EventLogPropertySelector]::new(
                            [string[]]@("Event/EventData/Data[@Name='param1']"))
                    }
                    $value = $item.GetPropertyValues($selector)[0]
                    if ($value -match '^\s*(0x[0-9a-f]{1,8})(?=\s|\(|$)') { $code = $Matches[1] }
                } catch {
                    if ((Get-QueryError $_) -eq 'denied') { [pscustomobject]@{status='denied'} }
                }
            }
            $when = $null
            if ($null -ne $item.TimeCreated) { $when = $item.TimeCreated.ToUniversalTime().ToString('o') }
            [pscustomobject]@{ id=$item.Id; provider=$item.ProviderName; code=$code
                utc=$when }
        } finally { $item.Dispose() }
    }
} finally {
    $reader.Dispose()
    if ($null -ne $selector) { $selector.Dispose() }
}

# Read only the oldest timestamp to check whether the window is fully retained.
try {
    $old = [System.Diagnostics.Eventing.Reader.EventLogReader]::new('System', $type)
    try {
        $first = $old.ReadEvent()
        if ($null -eq $first) { [pscustomobject]@{ status='empty' } }
        else {
            [pscustomobject]@{ status='oldest'; utc=$first.TimeCreated.ToUniversalTime().ToString('o') }
            $first.Dispose()
        }
    } finally { $old.Dispose() }
} catch { [pscustomobject]@{ status='retention unknown' } }
"""

DUMPS = r"""
$windows = [IO.Directory]::GetParent([Environment]::SystemDirectory).FullName
$folder = [IO.DirectoryInfo]::new([IO.Path]::Combine($windows, 'Minidump'))
# GetAttributes throws on missing or denied. DirectoryInfo.Exists conflates the two.
if ([IO.File]::GetAttributes($folder.FullName) -band [IO.FileAttributes]::ReparsePoint) {
    [pscustomobject]@{ status='link' }
    return
}
$any = $false
foreach ($file in $folder.EnumerateFiles('*.dmp')) {
    if ($file.Extension -ine '.dmp') { continue }
    $any = $true
    if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        [pscustomobject]@{ status='link' }
        continue
    }
    $modified = $file.LastWriteTimeUtc
    if ($modified -lt $scanUtc.AddDays(-30) -or $modified -gt $scanUtc) { continue }
    $safe = 'redacted.dmp'
    if ($file.Name -match '^[0-9]{6}-[0-9]{1,10}-[0-9]{1,4}\.dmp$') { $safe=$file.Name }
    [pscustomobject]@{ name=$safe; utc=$modified.ToString('o'); size=$file.Length }
}
if (-not $any) { [pscustomobject]@{ status='empty' } }
"""


def run(scan_time: datetime) -> Check:
    events = query(EVENTS, scan_time)
    dumps = query(DUMPS, scan_time)
    return interpret(events, dumps, scan_time)


def utc_time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Missing UTC offset")
    return stamp.astimezone(timezone.utc)


def event_detail(row: dict) -> tuple[str, str] | None:
    """Check both fields again, even for injected fixtures."""
    if not isinstance(row["provider"], str) or type(row["id"]) is not int:
        raise ValueError("Unexpected event metadata")
    pair = row["provider"], row["id"]
    if pair == (POWER, 41):
        return "Restart", "Kernel-Power 41"
    if pair == (WER, 1001):
        code = row.get("code")
        if isinstance(code, str) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", code) and int(code, 16):
            return "Bugcheck", f"WER 1001 · {code}"
        return "Unverified", "WER 1001 · unknown stop code"
    return None


def dump_detail(row: dict) -> tuple[str, str]:
    name, size = row["name"], row["size"]
    if not isinstance(name, str) or type(size) is not int or size < 0:
        raise ValueError("Unexpected dump metadata")
    if not re.fullmatch(r"[0-9]{6}-[0-9]{1,10}-[0-9]{1,4}\.dmp", name, re.I):
        name = "redacted.dmp"
    return "Minidump", f"{name} · {size:,} bytes"


def read_rows(source: Query, label: str, scan_time: datetime, gaps: list[str], notes: list[str]):
    """Return None for unusable evidence, [] for a successful search with no matches."""
    is_log = label == "System log"
    if source.error:
        if not is_log and source.error == "missing":
            gaps.append("Windows Minidump folder is missing. Windows may never have created it.")
        else:
            gaps.append(f"{label} · {error_text(source.error)}")
        return None

    records = []
    cutoff = scan_time - timedelta(days=30)
    incomplete = False
    for row in source.rows:
        try:
            status = row.get("status")
            if status == "empty":
                if is_log:
                    gaps.append("The System log is empty. Older history may be unavailable.")
                else:
                    notes.append("Windows Minidump folder contains no .dmp files.")
                continue
            if status == "oldest" and is_log:
                oldest = utc_time(row["utc"])
                if oldest > cutoff:
                    gaps.append(f"System log starts {local_time(oldest)}. Earlier records may be lost.")
                continue
            if status == "retention unknown" and is_log:
                gaps.append("System log retention could not be verified.")
                continue
            if status == "denied" and is_log:
                gaps.append("WER stop code · " + error_text("denied"))
                continue
            if status == "truncated" and is_log:
                gaps.append("Only the latest 500 matching System records were read. Counts are minima.")
                continue
            if status == "link" and not is_log:
                gaps.append("Minidump link skipped to avoid accessing another location.")
                incomplete = True
                continue
            stamp = utc_time(row["utc"])
            if not cutoff <= stamp <= scan_time:
                continue
            detail = event_detail(row) if is_log else dump_detail(row)
            if detail:
                records.append((stamp, *detail))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            gaps.append(f"{label} · A record had missing or malformed metadata and was skipped.")
            incomplete = True
    return None if incomplete and not records else records


def make_finding(kind: str, records: list) -> Finding:
    latest, _, detail = records[0]
    count = len(records)
    repeated = kind == "Bugcheck" and count >= 2
    if kind == "Bugcheck":
        title = "Repeated Windows stop errors" if repeated else "Windows stop error"
        meaning = "Windows reported a serious error that forced a restart."
        alternatives = "Driver faults, unstable hardware or damaged system files can produce a stop error."
        confidence = "High"
        reason = "The System provider and stop code confirm a bugcheck. Its cause is unknown."
        steps = [
            "Compare the timestamps and codes with what you were doing or had recently changed.",
            "If errors repeat, take the timeline and codes to support for analysis.",
        ]
    elif kind == "Restart":
        title = "Unexpected restart"
        meaning = "Windows restarted without finishing a normal shutdown."
        alternatives = "A forced reset, loss of power or a Windows crash could explain this."
        confidence = "Low"
        reason = "Event 41 records the restart but cannot identify its cause."
        steps = [
            "Check whether the power went out or you held the power button around that time.",
            "If unexplained restarts recur, note the activity and any stop code for a technician.",
        ]
    elif kind == "Minidump":
        title = "Recent minidump activity"
        meaning = "A dump file changed recently. It may relate to a past Windows crash."
        alternatives = "Copying or restoring an older dump can also change its timestamp."
        confidence = "Low"
        reason = "File metadata alone cannot confirm a new crash or identify a defective driver."
        steps = [
            "Compare the file time with any restart or stop screen you remember.",
            "If crashes recur, ask support to review the timeline before sharing any dump files.",
        ]
    else:
        title = "Unconfirmed System error report"
        meaning = "Windows logged a system error report. A stop error is possible."
        alternatives = "The report may be incomplete or use a different event format."
        confidence = "Low"
        reason = "The provider and ID match, but the stop code could not be verified."
        steps = [
            "Check whether you saw a stop screen or restart near this time.",
            "If errors recur, ask support to review the corresponding System events.",
        ]
    return Finding(
        title, "Windows stability", "Problem" if repeated else "Warning",
        f"{kind} records observed in 30 days · {count}. Latest {local_time(latest)} · {detail}.",
        meaning, alternatives, confidence, reason, steps,
        "Rerun after normal use. Check for newer timestamps and whether symptoms returned.",
        recurrence=count, latest=latest,
    )


def interpret(events: Query, dumps: Query, scan_time: datetime) -> Check:
    gaps, notes = [], []
    log = read_rows(events, "System log", scan_time, gaps, notes)
    files = read_rows(dumps, "Windows Minidump folder", scan_time, gaps, notes)
    timeline = sorted((log or []) + (files or []), reverse=True)
    groups = {}
    summary = []
    for kind, source in [("Bugcheck", log), ("Restart", log), ("Minidump", files)]:
        groups[kind] = [entry for entry in timeline if entry[1] == kind]
        count = len(groups[kind]) if source is not None else "unavailable"
        name = "Verified bugchecks" if kind == "Bugcheck" else f"{kind}s"
        latest = f" (latest {local_time(groups[kind][0][0])})" if groups[kind] else ""
        summary.append(f"{name} · {count}{latest}")

    unverified = [entry for entry in timeline if entry[1] == "Unverified"]
    if unverified:
        groups["Unverified"] = unverified
        gaps.append(f"{len(unverified)} WER 1001 record(s) lacked a verified stop code. "
                    "Excluded from the bugcheck count.")
    tables = []
    findings = []
    if timeline:
        for group in groups.values():
            if group:
                findings.append(make_finding(group[0][1], group))
                break  # One ranked issue, even if the same incident left three traces.
        tables.append(Table("Recent history · latest 8", ["Local time", "Type", "Evidence"],
                            [[local_time(t), k, d] for t, k, d in timeline[:8]]))
        if files:
            tables.append(Table("Minidump metadata", ["Modified locally", "Filename and size"],
                                [[local_time(t), d] for t, _, d in groups["Minidump"]]))
    elif log is not None or files is not None:
        notes.append("Nothing matching was found in the readable sources.")

    notes.extend([
        "Last 30 days. Two or more verified WER 1001 stop errors count as a Problem. "
        "A single stop error, unexpected restart or recent dump alone is a Warning.",
        "These records can overlap. No incidents are paired or added together. "
        "Kernel-Power 41 shows an unclean restart and cannot prove a faulty power supply, "
        "overheating or a blue screen. Dump contents were never opened.",
    ])
    coverage = "Partial" if gaps else "Complete"
    if log is None and files is None:
        coverage = "Could not check"
    metrics = {}
    if log is not None:
        metrics = {"bugchecks": len(groups["Bugcheck"]), "restarts": len(groups["Restart"])}
    return Check("Crash and shutdown history", "  |  ".join(summary), coverage,
                 findings, list(dict.fromkeys(gaps)), tables, notes, metrics=metrics)
