"""Group system and application errors without formatting sensitive event messages."""
from collections import defaultdict
from datetime import datetime, timedelta
import re

from checks.crash_events import POWER, WER, utc_time
from results import Check, Finding, Table, local_time, redact
from windows_data import Query, error_text, query

# Only the two literal log names below and the shared clock enter this query.
# Read named error fields, never the whole event payload, message or XML.
EVENTS = r"""
$start = $scanUtc.AddDays(-30).ToString('o')
$end = $scanUtc.ToString('o')
$filter = "*[System[(Level=1 or Level=2) and TimeCreated[@SystemTime >= '$start' and @SystemTime <= '$end']]]"
$type = [System.Diagnostics.Eventing.Reader.PathType]::LogName
$request = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new($log, $type, $filter)
$request.ReverseDirection = $true
$fields = [string[]]@("Event/EventData/Data[@Name='ErrorCode']",
                      "Event/EventData/Data[@Name='ExceptionCode']",
                      "Event/EventData/Data[@Name='HResult']")
$selector = [System.Diagnostics.Eventing.Reader.EventLogPropertySelector]::new($fields)
$reader = [System.Diagnostics.Eventing.Reader.EventLogReader]::new($request)
try {
    $count = 0
    while ($null -ne ($item = $reader.ReadEvent())) {
        try {
            if (++$count -gt 10000) {
                [pscustomobject]@{status='truncated'}
                break
            }
            $code = $null
            try {
                foreach ($value in $item.GetPropertyValues($selector)) {
                    if ([string]$value -match '^(0x[0-9a-f]{1,8}|[0-9]{1,10}|[0-9a-f]{8})$') {
                        $code = [string]$value
                        break
                    }
                }
            } catch { }  # Some providers expose only the event header.
            $stamp = $null
            if ($item.TimeCreated) { $stamp = $item.TimeCreated.ToUniversalTime().ToString('o') }
            [pscustomobject]@{utc=$stamp; provider=$item.ProviderName; id=$item.Id
                level=$item.Level; task=$item.Task; version=$item.Version; code=$code}
        } finally { $item.Dispose() }
    }
} finally { $reader.Dispose(); $selector.Dispose() }

# The oldest retained timestamp can reveal a gap before the first match.
try {
    $old = [System.Diagnostics.Eventing.Reader.EventLogReader]::new($log, $type)
    try {
        $first = $old.ReadEvent()
        if ($null -eq $first) { [pscustomobject]@{status='empty'} }
        else {
            [pscustomobject]@{status='oldest'; utc=$first.TimeCreated.ToUniversalTime().ToString('o')}
            $first.Dispose()
        }
    } finally { $old.Dispose() }
} catch { [pscustomobject]@{status='retention'; error=(Get-QueryError $_)} }
"""
SYSTEM = "$log='System'\n" + EVENTS
APPLICATION = "$log='Application'\n" + EVENTS
CRASH_KEYS = {("System", POWER.casefold(), 41), ("System", WER.casefold(), 1001)}


def run(scan_time: datetime) -> Check:
    return interpret(query(SYSTEM, scan_time), query(APPLICATION, scan_time), scan_time)


def safe_example(row: dict) -> str:
    """Reconstruct the latest example using a small allowlist of diagnostic fields."""
    fields = ["Critical" if row["level"] == 1 else "Error"]
    code = row.get("code")
    if isinstance(code, str) and re.fullmatch(r"0[xX][\da-fA-F]{1,8}|[0-9]{1,10}|[0-9a-fA-F]{8}", code):
        fields.append("code " + code)
    for key in ("task", "version"):
        value = row.get(key)
        if type(value) is int and 0 <= value <= 65535:
            fields.append(f"{key} {value}")
    return " · ".join(fields)


def collect_groups(data, log, scan_time, groups, gaps):
    """Return whether this log provided usable evidence, even if it had no matches."""
    if data.error:
        gaps.append(f"{log} log · {error_text(data.error)}")
        return False

    cutoff = scan_time - timedelta(days=30)
    invalid = matches = 0
    for row in data.rows:
        try:
            status = row.get("status")
            if status == "truncated":
                gaps.append(f"{log} · Only the newest 10,000 matches were read. Counts are minima.")
                continue
            if status == "empty":
                gaps.append(f"{log} · Empty log. Earlier events may be unavailable.")
                continue
            if status == "retention":
                gaps.append(f"{log} retention · " + error_text(row.get("error")))
                continue
            when = utc_time(row["utc"])
            if status == "oldest":
                if when > cutoff:
                    gaps.append(f"{log} · Oldest retained entry {local_time(when)}. Earlier events may be lost.")
                continue
            if not cutoff <= when <= scan_time:
                continue
            level, provider, number = row["level"], row["provider"], row["id"]
            if type(level) is not int or not 0 <= level <= 5:
                raise ValueError
            if level not in (1, 2):
                continue
            if type(number) is not int or not 0 <= number <= 65535:
                raise ValueError
            if not isinstance(provider, str) or not provider.strip():
                raise ValueError
            groups[log, provider.casefold(), number].append((when, row))
            matches += 1
        except (KeyError, TypeError, ValueError, OverflowError):
            invalid += 1
    if invalid:
        gaps.append(f"{log} · Skipped {invalid} invalid event records.")
    return not invalid or matches > 0


def review_critical(component, times):
    """A retry burst alone never triggers a warning."""
    latest = max(times)
    return Finding(
        "Recurring critical event", component, "Warning",
        f"{len(times)} Critical records spanning at least 24 hours. Latest {local_time(latest)}.",
        "Windows recorded this critical event on separate occasions. Compare it with any symptoms.",
        "A temporary service interruption or repeated software fault could explain these records.",
        "Low", "The event type recurred, but the cause and effect on your work are unknown.",
        ["Compare the latest time with any freezing, failed launches or interruptions.",
         "If symptoms recur, take the log name, provider, ID and times to support."],
        "After normal use, rerun and look for a newer timestamp and a repeat of the symptom.",
        recurrence=len(times), latest=latest,
    )


def interpret(system: Query, application: Query, scan_time: datetime) -> Check:
    groups = defaultdict(list)
    gaps, findings = [], []
    readable = [collect_groups(data, log, scan_time, groups, gaps)
                for log, data in (("System", system), ("Application", application))]
    headers = ["Log", "Provider", "ID", "Records", "Latest local time", "Redacted example"]
    events = Table("Critical and Error events · last 30 days", headers, [])
    linked = Table("See crash and shutdown history · excluded from other counts", headers, [])
    masked = {}
    total = 0
    for key, records in groups.items():
        log, source, number = key
        when, latest = max(records, key=lambda entry: entry[0])
        provider = latest["provider"]
        if not re.fullmatch(r"[\w .()+-]{1,100}", provider) or redact(provider) != provider:
            provider = masked.setdefault(source, f"Masked provider {len(masked)+1}")
        row = [log, provider, str(number), str(len(records)), local_time(when), safe_example(latest)]
        if key in CRASH_KEYS:
            linked.rows.append(row)
            continue
        total += len(records)
        events.rows.append(row)
        critical = [stamp for stamp, item in records if item["level"] == 1]
        if critical and max(critical) - min(critical) >= timedelta(days=1):
            findings.append(review_critical(f"{log} · {provider} · ID {number}", critical))

    tables = [table for table in (events, linked) if table.rows]
    for table in tables:
        table.rows.sort(key=lambda row: (int(row[3]), row[4]), reverse=True)
    coverage = "Partial" if gaps else "Complete"
    unit = "record" if total == 1 else "records"
    group = "group" if len(events.rows) == 1 else "groups"
    summary = f"Observed {total:,} {unit} across {len(events.rows)} {group} outside crash history."
    if events.rows:
        log, provider, event_id, count = events.rows[0][:4]
        summary += f" Largest group · {log} · {provider} {event_id} ({count})."
    if linked.rows:
        summary += f" Groups cross-referenced to crash history · {len(linked.rows)}."
    if not any(readable):
        coverage = "Could not check"
        summary = "No usable log history."
    notes = [
        "Records can overlap. System Kernel-Power 41 and WER 1001 appear only as references here. "
        "See crash and shutdown history for stop-code verification.",
        "Examples use the latest event’s level and available numeric fields. Messages are omitted. "
        "A Warning requires Critical entries for the same log, provider and ID spanning at least 24 hours. "
        "Frequency alone cannot establish a fault. Compare event times with symptoms.",
    ]
    return Check("Windows event history", summary, coverage, findings, gaps, tables, notes,
                 context_label="Records found" if total else "")
