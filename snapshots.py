"""Opt-in local snapshots use a positive list of fields. No free-text evidence."""
from datetime import datetime, timezone
import json
from pathlib import PureWindowsPath
import re

from destination import attributes, destination
from report import DEMO
from results import Check, Table, local_time

FORMAT = "pc-health-desk/1"
LIMIT = 32 * 1024
# Fixed labels double as the schema. Never save app names, device IDs, raw
# findings, event text or tables. Each number is supplied by an interpreter.
FIELDS = {
    "System information": (), "Disk space": ("free_mib", "space_level"),
    "Crash and shutdown history": ("bugchecks", "restarts"),
    "Performance sample": (), "Physical disk health": (), "Temperatures and fans": (),
    "Battery": (), "Windows event history": (),
    "Device Manager": ("missing_drivers", "disabled"),
    "Windows Update and restart": ("restart_flags",), "Defender protection": (),
    "System integrity history": (), "Windows services": (),
    "Startup entries": ("entries",), "Local adapters": (), "External connectivity": (),
}
COVERAGE = ("Complete", "Partial", "Could not check", "Not applicable")
ALERTS = ("Problem", "Warning")
NAMES = {"free_mib": "Windows free space", "space_level": "Windows space rule",
         "bugchecks": "Verified bugchecks · 30 days", "restarts": "Unclean restarts · 30 days",
         "missing_drivers": "Missing drivers", "disabled": "Disabled devices or drivers",
         "restart_flags": "Restart markers", "entries": "Startup registrations"}


def capture(checks: list[Check], scan: datetime, *, demo=False) -> dict:
    rows = {}
    for check in checks:
        metrics = {field: check.metrics[field] for field in FIELDS[check.name] if field in check.metrics}
        rows[check.name] = {"coverage": check.coverage, "severity": check.severity,
                            "alerts": len(check.findings), "metrics": metrics}
    snapshot = {"format": FORMAT, "demo": demo, "utc": scan.astimezone(timezone.utc).isoformat(),
                "checks": rows}
    validate(snapshot)
    return snapshot


def validate(snapshot: dict) -> datetime:
    """Treat even a locally saved snapshot as untrusted input."""
    if not isinstance(snapshot, dict) or set(snapshot) != {"format", "demo", "utc", "checks"}:
        raise ValueError
    if snapshot["format"] != FORMAT or type(snapshot["demo"]) is not bool:
        raise ValueError
    stamp = snapshot["utc"]
    if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?\+00:00", stamp):
        raise ValueError
    when = datetime.fromisoformat(stamp)
    rows = snapshot["checks"]
    if not 2000 <= when.year <= 2100 or not isinstance(rows, dict) or rows.keys() != FIELDS.keys():
        raise ValueError
    for key, row in rows.items():
        if not isinstance(row, dict) or set(row) != {"coverage", "severity", "alerts", "metrics"}:
            raise ValueError
        state, level, count, values = row["coverage"], row["severity"], row["alerts"], row["metrics"]
        if state not in COVERAGE or level not in (None, "OK", *ALERTS):
            raise ValueError
        if type(count) is not int or not 0 <= count <= 100_000 or bool(count) != (level in ALERTS):
            raise ValueError
        if not isinstance(values, dict) or not values.keys() <= set(FIELDS[key]):
            raise ValueError
        if state in COVERAGE[2:] and (level is not None or values):
            raise ValueError
        for field, value in values.items():
            maximum = {"free_mib": 2**44, "space_level": 2, "restart_flags": 2}.get(field, 1_000_000)
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError
    return when


def unique_fields(items):
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError
    return fields


def load_snapshot(filename: str) -> dict:
    # Validate every ancestor before touching the file, including mapped drives.
    source = PureWindowsPath(filename)
    if (not re.fullmatch(r"[A-Za-z0-9_ -]{1,120}\.phd\.json", source.name, re.I)
            or re.fullmatch(r"CON|NUL|AUX|PRN|COM\d|LPT\d", source.name.split(".")[0].strip(), re.I)):
        raise ValueError
    parent, cloud = destination(str(source.parent))
    if cloud:
        raise ValueError
    path = parent / source.name
    flags = attributes(str(path))
    if flags & (0x10 | 0x400 | 0x1000 | 0x40000 | 0x400000):
        raise ValueError
    with path.open("rb") as handle:
        data = handle.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError
    snapshot = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    validate(snapshot)
    return snapshot


def outcome(name, old, new):
    """Silence after lost coverage is not evidence of recovery."""
    before, after = old["alerts"], new["alerts"]
    if before and after:
        if old["severity"] != new["severity"]:
            return "Severity changed"
        return "Still flagged"
    if after:
        return "New alert" if old["coverage"] == "Complete" else "Now observed"
    if not before:
        return ""
    previous, current = old["metrics"], new["metrics"]
    if name == "Windows Update and restart" and current.get("restart_flags") == 0:
        return "Resolved · both markers clear"
    if new["coverage"] != "Complete":
        return "Unconfirmed · missing evidence"
    if name == "Disk space" and previous.get("space_level") and current.get("space_level") == 0:
        if before == 1:
            return "Resolved · Windows space rule cleared"
    if name in ("Crash and shutdown history", "Windows event history", "Startup entries"):
        return "No longer observed · history can expire"
    if new["severity"] != "OK":
        return "Unconfirmed · no current assessment"
    return "No longer flagged · verify symptoms"


def describe(row):
    if row["alerts"]:
        return f"{row['severity']} × {row['alerts']}"
    return row["severity"] or "Unrated"


def reading(field, value):
    if value is None:
        return "Unavailable"
    if field == "free_mib":
        return f"{value/1024:,.2f} GiB"
    if field == "space_level":
        return ("OK", "Warning", "Problem")[value]
    return str(value)


def compare(before: dict, after: dict) -> list[Table]:
    earlier, later = validate(before), validate(after)
    if later <= earlier or before["demo"] != after["demo"]:
        raise ValueError
    alerts = Table("Finding follow-up", ["Check", "Earlier", "Later", "Assessment"], [])
    measures = Table("Changed measurements", ["Measurement", "Earlier", "Later"], [])
    coverage = Table("Coverage changes", ["Check", "Earlier", "Later"], [])
    for name, fields in FIELDS.items():
        first, last = before["checks"][name], after["checks"][name]
        decision = outcome(name, first, last)
        if decision:
            alerts.rows.append([name, describe(first), describe(last), decision])
        if first["coverage"] != last["coverage"]:
            coverage.rows.append([name, first["coverage"], last["coverage"]])
        for field in fields:
            a, b = first["metrics"].get(field), last["metrics"].get(field)
            if a == b:
                continue
            if field == "free_mib" and None not in (a, b) and abs(a-b) < 512:
                if first["metrics"].get("space_level") == last["metrics"].get("space_level"):
                    continue
            measures.rows.append([NAMES[field], reading(field, a), reading(field, b)])
    return [t for t in (alerts, measures, coverage) if t.rows]


def period(before: dict, after: dict) -> str:
    return local_time(validate(before)) + " → " + local_time(validate(after))


def comparison_details(before: dict, after: dict):
    """Keep the displayed comparison and its clipboard text together."""
    tables = compare(before, after)
    interval = period(before, after)
    lines = ["PC Health Desk · Ticket summary", interval]
    if before["demo"]:
        lines.insert(0, DEMO)
    for table in tables:
        if table.title == "Coverage changes":
            continue
        for name, old, new, *note in table.rows:
            if name != NAMES["bugchecks"]:
                assessment = f" ({note[0]})" if note else ""
                lines.append(f"- {name}: {old} → {new}{assessment}")
    if not tables:
        lines.append("No alerts or meaningful changes in the saved fields.")

    first, last = before["checks"], after["checks"]
    crashes = "Crash and shutdown history"
    counts = [reading("bugchecks", checks[crashes]["metrics"].get("bugchecks"))
              for checks in (first, last)]
    lines.append(f"- {NAMES['bugchecks']}: {counts[0]} → {counts[1]}")
    if any(row[crashes]["metrics"].get("bugchecks") for row in (first, last)):
        lines.append("Window totals cannot establish recurrence. Check event timestamps for new crashes.")
    for name in FIELDS:
        old, new = first[name]["coverage"], last[name]["coverage"]
        if old != "Complete" or new != "Complete":
            state = new if old == new else f"{old} → {new}"
            lines.append(f"- Coverage · {name}: {state}")
    lines.append("Confirm both scans came from the same PC and verify symptoms before closing.")
    return tables, interval, before["demo"], "\n".join(lines)
