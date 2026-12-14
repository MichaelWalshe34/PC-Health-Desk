"""Read previous Windows servicing evidence. Never run a verification or repair."""
from datetime import datetime
import re

from results import Check, Finding, Table, local_time
from windows_data import Query, error_text, query


# Setup 1013 is a start. 1014 and 1015 have the same three named fields.
# Keep the newest result and any newer start. Never add overlapping summaries.
STORE = r"""
$filter = "*[System[Provider[@Name='Microsoft-Windows-Servicing'] and (EventID=1013 or EventID=1014 or EventID=1015)]]"
$type = [System.Diagnostics.Eventing.Reader.PathType]::LogName
$request = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new('Setup', $type, $filter)
$request.ReverseDirection = $true
$selector = [System.Diagnostics.Eventing.Reader.EventLogPropertySelector]::new([string[]]@(
    "Event/EventData/Data[@Name='errorCode']",
    "Event/EventData/Data[@Name='repaired']",
    "Event/EventData/Data[@Name='totalCorruption']"))
$reader = [System.Diagnostics.Eventing.Reader.EventLogReader]::new($request)
try {
    $started = $false
    while ($null -ne ($item = $reader.ReadEvent())) {
        try {
            $when = $item.TimeCreated.ToUniversalTime().ToString('o')
            if ($item.Id -eq 1013) {
                if (!$started) { [pscustomobject]@{id=1013;utc=$when}; $started=$true }
                continue
            }
            $fields = $item.GetPropertyValues($selector)
            $code = $null
            if ($fields[0] -match '^(0x[0-9a-f]{1,8}|[0-9]{1,10})$') { $code = $Matches[1] }
            [pscustomobject]@{id=$item.Id;utc=$when;code=$code;fixed=$fields[1];found=$fields[2]}
            break
        } finally { $item.Dispose() }
    }
} finally { $reader.Dispose(); $selector.Dispose() }
"""

# Read only a bounded tail of the active component servicing log. Return the
# last time and number of matching lines for each marker, never file names or text.
SFC_HISTORY = r"""
$path = [IO.Directory]::GetParent([Environment]::SystemDirectory).FullName
foreach ($part in 'Logs','CBS','CBS.log') {
    $path = [IO.Path]::Combine($path, $part)
    if ([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint) {
        [pscustomobject]@{marker='link'}
        return
    }
}
$file = [IO.File]::Open($path, 'Open', 'Read', [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete)
try {
    $limit = 8MB
    $start = [Math]::Max([long]0, $file.Length - $limit)
    if ($start) { [pscustomobject]@{marker='truncated'} }
    $file.Position = $start
    $reader = [IO.BinaryReader]::new($file)
    $text = [Text.Encoding]::UTF8.GetString($reader.ReadBytes($limit))
} finally { $file.Dispose() }
$pattern = '(?m)^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)[^\r\n]{1,120}\bCSI\b[^\r\n]{1,80}\[SR\]\s+(Cannot repair member file|Repairing corrupted file|Verify complete|Beginning Verify and Repair transaction|Verify and Repair Transaction completed)\b'
$counts = @{}
foreach ($hit in [regex]::Matches($text, $pattern, 'IgnoreCase')) {
    $kind = $hit.Groups[2].Value.ToLowerInvariant()
    $stamp = [DateTime]::ParseExact($hit.Groups[1].Value,'yyyy-MM-dd HH:mm:ss',[Globalization.CultureInfo]::InvariantCulture)
    if (!$counts.ContainsKey($kind)) { $counts[$kind] = @{marker=$kind;count=0} }
    $counts[$kind]['count']++
    $counts[$kind]['utc'] = $stamp.ToUniversalTime().ToString('o')
}
foreach ($entry in $counts.Values) { [pscustomobject]$entry }
"""

MARKERS = {
    "beginning verify and repair transaction": "Transaction started",
    "verify complete": "Verification step completed",
    "cannot repair member file": "File repair difficulty logged",
    "repairing corrupted file": "File repair attempted",
    "verify and repair transaction completed": "Transaction completed",
}


def stamp(row: dict, scan: datetime) -> datetime:
    value = datetime.fromisoformat(row["utc"])
    if value.tzinfo is None or value > scan:
        raise ValueError
    return value


def store_result(data: Query, scan: datetime, gaps: list[str], findings: list[Finding]) -> Table:
    table = Table("Component store · Windows Setup", ["Local time", "Record", "Previous evidence"], [])
    if data.error:
        gaps.append("Setup log · " + error_text(data.error))
        return table
    if not data.rows:
        gaps.append("No retained component-store detection record was found in Setup.")
    for row in data.rows:
        try:
            when = stamp(row, scan)
            event = row["id"]
            if event == 1013:
                table.rows.append([local_time(when), "1013", "Started. No later completion was found."])
                gaps.append("A start record has no matching outcome in the newer Setup history.")
                continue
            found, fixed = row["found"], row["fixed"]
            if (event not in (1014, 1015) or type(found) is not int or type(fixed) is not int
                    or not 0 <= fixed <= found < 2**32):
                raise ValueError
        except (KeyError, ValueError, TypeError, OverflowError):
            gaps.append("A servicing record had an unusable time or count.")
            continue

        code = row.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}|[0-9]{1,10}", code):
            code = "unknown"
        detail = f"Found {found}, repaired {fixed}. Status {code}."
        table.rows.append([local_time(when), str(event), detail])
        if code == "unknown" or int(code, 16 if code.lower().startswith("0x") else 10) != 0:
            gaps.append("The previous servicing operation lacks a confirmed success status.")
        if found > fixed:
            findings.append(Finding(
                "Review earlier component-store errors", "Windows servicing", "Warning",
                f"Setup event {event} on {local_time(when)}. {detail}",
                "That operation reported more damaged items than repairs.",
                "It may have been detection-only. A later repair or update may have resolved the issue.",
                "Low", "A historical count cannot establish current corruption.",
                ["Compare this date with recent update failures or recurring Windows errors.",
                 "If symptoms persist, show support the status and counts before approving any repair."],
                "Look for a newer successful servicing result and check whether symptoms recur.",
                latest=when,
            ))
        break
    return table


def sfc_result(data: Query, scan: datetime, gaps: list[str]) -> Table:
    table = Table("System File Checker · CBS history", ["Latest local time", "Marker", "Lines"], [])
    if data.error:
        gaps.append("Active CBS log · " + error_text(data.error))
        return table
    for row in data.rows:
        marker = row.get("marker")
        if marker == "link":
            gaps.append("Skipped a redirected CBS location.")
            continue
        if marker == "truncated":
            gaps.append("Only the final 8 MiB of the active CBS log were examined.")
            continue
        try:
            when = stamp(row, scan)
            count = row["count"]
            if type(count) is not int or count <= 0:
                raise ValueError
            table.rows.append([local_time(when), MARKERS[marker], str(count)])
        except (ValueError, KeyError, TypeError, OverflowError):
            gaps.append("An SFC history marker was incomplete or unrecognised.")
    if not table.rows:
        gaps.append("No usable SFC markers were found in the active CBS log sample.")
    table.rows.sort(reverse=True)
    return table


def interpret(store: Query, sfc: Query, scan_time: datetime) -> Check:
    gaps, findings = [], []
    tables = [store_result(store, scan_time, gaps, findings), sfc_result(sfc, scan_time, gaps)]
    tables = [table for table in tables if table.rows]
    if tables:
        summary = "Earlier servicing activity found. Current integrity is unknown."
        coverage = "Partial" if gaps else "Complete"
    else:
        summary = "No usable integrity history. Current integrity is unknown."
        coverage = "Could not check"
    return Check("System integrity history", summary, coverage, findings, list(dict.fromkeys(gaps)), tables,
                 ["The latest retained component-store result and file-check markers are historical. "
                  "Individual CBS lines can repeat within one operation and cannot establish its final outcome.",
                  "No verification or repair was run. SFC and DISM guidance is available separately in the README. "
                  "Any repair requires explicit approval."], context_label="History only")


def run(scan_time: datetime) -> Check:
    return interpret(query(STORE), query(SFC_HISTORY), scan_time)
