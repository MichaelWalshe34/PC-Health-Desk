"""Summarise local Defender telemetry without assuming which provider is active."""
from datetime import datetime, timedelta

from results import Check, Finding, Table, local_time
from windows_data import Query, error_text, query

REVIEW_DAYS = 7
DEFENDER = r"""
try {
    $status = Get-CimInstance -Namespace root\Microsoft\Windows\Defender -OperationTimeoutSec 5 -Query 'SELECT AMRunningMode, AntivirusEnabled, RealTimeProtectionEnabled, AntivirusSignatureLastUpdated, AntivirusSignatureAge, DefenderSignaturesOutOfDate FROM MSFT_MpComputerStatus'
    $stamp = $status.AntivirusSignatureLastUpdated
    if ($stamp) { $stamp = $stamp.ToUniversalTime().ToString('o') }
    [pscustomobject]@{source='status'; mode=$status.AMRunningMode; antivirus=$status.AntivirusEnabled
        realtime=$status.RealTimeProtectionEnabled; updated=$stamp; days=$status.AntivirusSignatureAge
        outdated=$status.DefenderSignaturesOutOfDate}
} catch { [pscustomobject]@{source='status';error=(Get-QueryError $_)} }

# Do not read product paths, IDs or registration bit fields. Display names
# stay here, used only to exclude common Defender names from the count.
try {
    $others = @(Get-CimInstance -Namespace root\SecurityCenter2 -OperationTimeoutSec 5 -Query 'SELECT displayName FROM AntiVirusProduct' |
        Where-Object { $_.displayName -and $_.displayName -notin 'Windows Defender','Microsoft Defender Antivirus','Microsoft Defender' })
    [pscustomobject]@{source='providers';others=$others.Count}
} catch { [pscustomobject]@{source='providers';error=(Get-QueryError $_)} }
"""

MODES = {"normal": "Normal", "passive": "Passive", "passive mode": "Passive",
         "sxs passive mode": "Side-by-side passive", "edr block mode": "EDR block mode"}


def signature_age(status, scan, gaps):
    """Prefer the exact last-update time. Never treat sentinel ages as days."""
    if status.get("updated"):
        try:
            stamp = datetime.fromisoformat(status["updated"])
            if stamp.tzinfo is None or stamp > scan or stamp.year < 2000:
                raise ValueError
            age = scan - stamp
            hours = int(age.total_seconds() // 3600)
            return f"{hours // 24}d {hours % 24}h · {local_time(stamp)}", age >= timedelta(days=REVIEW_DAYS)
        except (TypeError, ValueError, OverflowError):
            gaps.append("Defender signature date was invalid or in the future.")
    days = status.get("days")
    if type(days) is int and 0 <= days < 65535:
        return f"{days} days reported", days >= REVIEW_DAYS
    gaps.append("Defender signature age unavailable.")
    return "Unknown", False


def protection_finding(reasons, scan):
    return Finding(
        "Review Defender status", "Windows Security", "Warning", ". ".join(reasons) + ".",
        "Defender reported a protection setting or signature age that merits review.",
        "Another provider, organisational policy or delayed signature delivery could explain the result.",
        "Medium", "Defender reported normal mode. A snapshot cannot verify the PC's overall protection.",
        ["Review Virus & threat protection and the listed security providers in Windows Security.",
         "If no active provider is shown or the warning persists, contact support before changing settings."],
        "Compare the active provider and signature date in Windows Security with the next report.",
        latest=scan,
    )


def interpret(data: Query, scan_time: datetime) -> Check:
    gaps, rows, reasons = [], [], []
    if data.error:
        gaps.append("Defender evidence · " + error_text(data.error))

    def source(name, label):
        matches = [row for row in data.rows if row.get("source") == name]
        if len(matches) == 1 and not matches[0].get("error"):
            return matches[0]
        if matches or not data.error:
            error = matches[0].get("error") if len(matches) == 1 else "malformed"
            gaps.append(f"{label} · {error_text(error)}")
        return {}

    status = source("status", "Defender status")
    providers = source("providers", "Security Center registrations")
    others = providers.get("others")
    if type(others) is not int or others < 0:
        others = None
        if providers:
            gaps.append("Security Center registration count unreadable.")

    mode = MODES.get(str(status.get("mode")).strip().lower())
    if status and not mode:
        gaps.append("Defender running mode is unavailable or unrecognised.")
    if mode and mode != "Normal":
        gaps.append("Defender is not in normal mode. Confirm the primary provider in Windows Security.")
    elif others:
        gaps.append("Other registrations found. Verify the active provider in Windows Security.")
    rows.append(["Defender mode", mode or "Unknown"])
    rows.append(["Other antivirus registrations", str(others) if others is not None else "Unknown"])

    known = bool(mode)
    for field, label in (("antivirus", "Defender antivirus"), ("realtime", "Real-time protection")):
        value = status.get(field)
        state = "Unknown"
        if type(value) is bool:
            known = True
            state = "On" if value else "Off"
            if not value:
                reasons.append(label + " off")
        elif status:
            gaps.append(label + " state unavailable.")
        rows.append([label, state])

    age, stale = signature_age(status, scan_time, gaps) if status else ("Unknown", False)
    rows.append(["Defender signature age", age])
    flag = status.get("outdated")
    if type(flag) is bool:
        known = True
        rows.append(["Defender flags signatures as outdated", "Yes" if flag else "No"])
    if flag is True:
        reasons.append("Defender flagged outdated signatures")
    elif stale:
        reasons.append("Signature age · " + age)

    # Passive Defender can legitimately report disabled protection. A third-party
    # registration alone neither proves protection nor justifies an alarm.
    findings = []
    if reasons and mode == "Normal" and not others:
        findings.append(protection_finding(reasons, scan_time))
    coverage = "Partial" if gaps else "Complete"
    if not known and age == "Unknown":
        coverage = "Could not check"
    realtime = dict(rows)["Real-time protection"]
    summary = f"Defender mode · {mode or 'Unknown'}. Real-time protection · {realtime}. Signature age · {age}."
    notes = [
        "Security Center registrations can be stale or localised. A provider listing cannot verify active coverage. "
        "Defender may run passively alongside a different antivirus.",
        f"Signature age of {REVIEW_DAYS} days or more is a project review threshold. No scan or update was started.",
    ]
    return Check("Defender protection", summary, coverage, findings, gaps,
                 [Table("Local protection status", ["Source", "Reading"], rows)], notes,
                 context_label="Verify provider" if gaps else "")


def run(scan_time: datetime) -> Check:
    return interpret(query(DEFENDER), scan_time)
