"""Read Windows Update history and current restart flags without starting a search."""
from datetime import datetime, timedelta

from results import Check, Finding, Table, local_time
from windows_data import Query, error_text, query

STALE_DAYS = 7

# A search can cover a single update service. Keep the newest record instead
# of adding overlapping search counts. No update titles, IDs or messages.
UPDATES = r"""
function Read-UpdateEvent($source, $channel, $ids) {
    $type = [System.Diagnostics.Eventing.Reader.PathType]::LogName
    $xpath = "*[System[Provider[@Name='Microsoft-Windows-WindowsUpdateClient'] and ($ids)]]"
    try {
        $request = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new($channel, $type, $xpath)
        $request.ReverseDirection = $true
        $reader = [System.Diagnostics.Eventing.Reader.EventLogReader]::new($request)
        try {
            $event = $reader.ReadEvent()
            if (!$event) { [pscustomobject]@{source=$source;empty=$true}; return }
            try {
                $row = @{source=$source; id=$event.Id; utc=$event.TimeCreated.ToUniversalTime().ToString('o')}
                if ($event.Id -eq 26) {
                    $selector = [System.Diagnostics.Eventing.Reader.EventLogPropertySelector]::new(
                        [string[]]@("Event/EventData/Data[@Name='updateCount']"))
                    try { $row.count = $event.GetPropertyValues($selector)[0] }
                    finally { $selector.Dispose() }
                }
                [pscustomobject]$row
            } finally { $event.Dispose() }
        } finally { $reader.Dispose() }
    } catch { [pscustomobject]@{source=$source;error=(Get-QueryError $_)} }
}
Read-UpdateEvent 'search' 'Microsoft-Windows-WindowsUpdateClient/Operational' 'EventID=25 or EventID=26'
Read-UpdateEvent 'ready' 'System' 'EventID=17 or EventID=18'

# OpenSubKey defaults to read-only. No registry values or paths are returned.
$flags = @{
    update='SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
    servicing='SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
}
foreach ($source in $flags.Keys) {
    try {
        $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($flags[$source])
        if ($key) { $key.Dispose() }
        [pscustomobject]@{source=$source;present=($null -ne $key)}
    } catch { [pscustomobject]@{source=$source;error=(Get-QueryError $_)} }
}
"""

SOURCES = {"search": "Latest update search", "ready": "Installation-ready history",
           "update": "Windows Update restart", "servicing": "Component servicing restart"}


def historical_result(row: dict, scan: datetime) -> tuple[str, str]:
    """A dated detection count is never a live count of pending updates."""
    source = row["source"]
    if row.get("empty") is True:
        return "No matching event retained", "No search data." if source == "search" else ""
    when = datetime.fromisoformat(row["utc"])
    if when.tzinfo is None or when > scan or type(row.get("id")) is not int:
        raise ValueError
    event_id = row["id"]
    gap = ""
    if source == "ready" and event_id in (17, 18):
        description = "Ready to install at that time"
    elif source == "search" and event_id == 25:
        description = "Search failed"
        gap = "Latest recorded search failed."
    elif source == "search" and event_id == 26 and type(row.get("count")) is int and 0 <= row["count"] < 2**32:
        description = f"Found {row['count']} in this search"
    else:
        raise ValueError
    if scan - when > timedelta(days=STALE_DAYS):
        description += " (stale)"
        gap = f"More than {STALE_DAYS} days old. " + gap
    return f"{description} · event {event_id} · {local_time(when)}", gap.strip()


def restart_finding(present, scan):
    return Finding(
        "Restart requested", "Windows servicing", "Warning",
        "Restart flag present · " + ", ".join(present) + ".",
        "Windows may be waiting for a restart to finish maintenance.",
        "A component change or a lingering marker from earlier servicing can also explain this.",
        "Medium", "A local marker was present. It does not identify the update or prove a restart is urgent.",
        ["Review the restart notice in Windows Update settings. Check any workplace restart policy.",
         "If requested and permitted, save work and plan a normal restart at a convenient time."],
        "Rerun after the next restart. If the flag persists or installation fails, take the history to support.",
        latest=scan,
    )


def interpret(data: Query, scan_time: datetime) -> Check:
    gaps, rows, present = [], [], []
    if data.error:
        gaps.append("Update evidence · " + error_text(data.error))
    flags_read = 0
    useful = False
    for source, label in SOURCES.items():
        matches = [row for row in data.rows if row.get("source") == source]
        if len(matches) != 1 or matches[0].get("error"):
            if not data.error or matches:
                error = matches[0].get("error") if len(matches) == 1 else "malformed"
                gaps.append(f"{label} · {error_text(error)}")
            continue
        row = matches[0]
        if source in ("search", "ready"):
            try:
                result, gap = historical_result(row, scan_time)
                if gap:
                    gaps.append(f"{label} · {gap}")
                useful |= row.get("empty") is not True
            except (KeyError, ValueError, OverflowError, TypeError):
                gaps.append(f"{label} · Invalid date, event or count.")
                continue
        elif type(row.get("present")) is bool:
            flags_read += 1
            result = "Present" if row["present"] else "Absent"
            if row["present"]:
                present.append(label)
        else:
            gaps.append(f"{label} · Unreadable marker.")
            continue
        rows.append([label, result])

    gaps.append("Pending update count unverified. Local history cannot establish today's queue.")
    summary = f"Pending updates unknown. Restart flags present · {len(present)} of {flags_read} read."
    if not flags_read:
        summary = "Pending updates and restart state unknown."
    coverage = "Partial" if flags_read or useful else "Could not check"
    findings = [restart_finding(present, scan_time)] if present else []
    notes = [
        f"Windows Update Client events older than {STALE_DAYS} days are marked stale by this project. "
        "Each search may cover a different service. Even a recent zero cannot certify this PC is up to date.",
        "The scanner does not initiate an update search. Check Windows Update settings for current status. "
        "The two restart markers cannot cover every installer.",
    ]
    tables = [Table("Local update evidence", ["Source", "Observation"], rows)] if rows else []
    return Check("Windows Update and restart", summary, coverage, findings, gaps, tables, notes,
                 context_label="Queue unknown",
                 metrics={"restart_flags": len(present)} if flags_read == 2 else {})


def run(scan_time: datetime) -> Check:
    return interpret(query(UPDATES), scan_time)
