"""Compare selected local services with their expected startup behaviour."""
from datetime import datetime

from results import Check, Finding, Table
from windows_data import Query, error_text, query

# Query only a fixed list and never request paths, command lines or service accounts.
# TriggerInfo existence is a conservative hint, not proof a particular trigger fired.
SERVICES = r"""
$age = $null
try {
    $boot = (Get-CimInstance -Query 'SELECT LastBootUpTime FROM Win32_OperatingSystem' -OperationTimeoutSec 3).LastBootUpTime
    if ($boot) { $age = [math]::Floor(($scanUtc - $boot.ToUniversalTime()).TotalSeconds) }
} catch { [pscustomobject]@{boot_error=(Get-QueryError $_)} }

$items = Get-CimInstance -OperationTimeoutSec 5 -Query "SELECT Name,State,StartMode,DelayedAutoStart,ExitCode FROM Win32_Service WHERE Name='RpcSs' OR Name='DcomLaunch' OR Name='EventLog' OR Name='Winmgmt' OR Name='Schedule' OR Name='CryptSvc' OR Name='BITS' OR Name='wuauserv' OR Name='Spooler' OR Name='WSearch' OR Name='WlanSvc'"
foreach ($service in $items) {
    $row = @{name=$service.Name; mode=$service.StartMode; delayed=$service.DelayedAutoStart
             state=$service.State; exit=$service.ExitCode; uptime=$age}
    $key = $null
    try {
        # A read-only handle to the service's trigger subkey. Never read trigger payloads.
        $path = 'SYSTEM\CurrentControlSet\Services\' + $service.Name + '\TriggerInfo'
        $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($path, $false)
        $row.trigger = ($null -ne $key -and $key.SubKeyCount -gt 0)
    } catch { $row.trigger_error = Get-QueryError $_ }
    finally { if ($key) { $key.Dispose() } }
    [pscustomobject]$row
}
"""

CORE = {
    "RpcSs": "Remote Procedure Call", "DcomLaunch": "DCOM Server Process Launcher",
    "EventLog": "Windows Event Log", "Winmgmt": "Windows Management Instrumentation",
    "Schedule": "Task Scheduler", "CryptSvc": "Cryptographic Services",
}
ON_DEMAND = {"BITS": "Background transfer", "wuauserv": "Windows Update"}
OPTIONAL = {"Spooler": "Print Spooler", "WSearch": "Windows Search", "WlanSvc": "WLAN AutoConfig"}
NAMES = {**CORE, **ON_DEMAND, **OPTIONAL}
MODES = ("Manual", "Auto", "Disabled")
STATES = ("Running", "Stopped", "Paused", "Start Pending", "Stop Pending",
          "Pause Pending", "Continue Pending")


def assess(key: str, row: dict, gaps: list[str]) -> tuple[str, bool]:
    """Return the reason for the decision beside the evidence in the table."""
    if row["state"] == "Running":
        return "Running now", False
    if row["state"] != "Stopped":
        return "Paused or changing state. Recheck later.", False
    if key in OPTIONAL:
        return "Optional feature. Check only if needed.", False
    if row["mode"] == "Disabled":
        if key in CORE:
            return "Core service disabled. Confirm policy.", True
        return "Disabled. Check policy if the feature fails.", False
    if key in ON_DEMAND or row["mode"] == "Manual":
        return "May stop between requests.", False
    if row.get("trigger") is True:
        return "Triggers configured. May wait for a specific event.", False
    if row.get("trigger") is not False or type(row.get("delayed")) is not bool:
        gaps.append(f"{key} · Cannot confirm startup behaviour.")
        return "Startup timing unknown.", False
    uptime = row.get("uptime")
    if type(uptime) is not int or uptime < 0:
        gaps.append(f"{key} · Time since boot unavailable.")
        return "Startup grace period unknown.", False
    grace = 600 if row["delayed"] else 300
    if uptime < grace:
        return "Still within the startup grace period.", False
    return f"Expected running after {grace // 60} minutes. No trigger found.", True


def interpret(data: Query, scan_time: datetime) -> Check:
    table = Table("Selected Windows services", ["Service", "Startup", "State", "Exit code", "Assessment"], [])
    gaps, findings = [], []
    if data.error:
        gaps.append("Service inventory · " + error_text(data.error))
    records = {}
    for row in data.rows:
        if "boot_error" in row:
            gaps.append("Service startup timing · " + error_text(row["boot_error"]))
            continue
        key = row.get("name")
        if not isinstance(key, str) or key not in NAMES:
            gaps.append("An unrecognised service record was ignored.")
            continue
        if key in records:
            gaps.append(f"{key} · Duplicate service results excluded.")
            records[key] = None
        else:
            records[key] = row

    for key, title in NAMES.items():
        if key not in records:
            if records and key not in OPTIONAL:
                gaps.append(f"{key} · No record returned.")
            continue
        row = records[key]
        if row is None:
            continue
        mode, state = row.get("mode"), row.get("state")
        if mode not in MODES or state not in STATES:
            gaps.append(f"{key} · Unknown startup mode or service state.")
            continue
        if type(row.get("trigger")) is not bool:
            gaps.append(f"{key} triggers · " + error_text(row.get("trigger_error", "malformed")))
        if mode == "Auto" and row.get("delayed") is True:
            mode += " · delayed"
        if row.get("trigger") is True:
            mode += " · trigger"
        code = row.get("exit")
        exit_text = str(code) if type(code) is int and 0 <= code <= 0xFFFFFFFF else "Unknown"
        reason, alert = assess(key, row, gaps)
        table.rows.append([f"{title} ({key})", mode, state, exit_text, reason])
        if alert:
            findings.append(Finding(
                "Core service needs review", title, "Warning",
                f"{key} · {mode} · {state} · exit code {exit_text}.",
                reason + " Dependent Windows features may be unavailable.",
                "A policy, planned maintenance or a startup error could explain the state.",
                "Medium", "This snapshot shows the configuration and current state. It cannot confirm a cause.",
                ["Check whether the related feature is failing or maintenance is underway.",
                 "Review the matching time in the System log with support before changing any service setting."],
                "Run another scan after normal startup. If the service remains stopped or symptoms persist, "
                "give support the service name and exit code.", latest=scan_time,
            ))
    if not table.rows:
        return Check("Windows services", "Service states unavailable.", "Could not check",
                     gaps=gaps or ["No selected services were returned."])
    return Check("Windows services", f"Services assessed · {len(table.rows)}. Review · {len(findings)}.",
                 "Partial" if gaps else "Complete", findings, gaps, [table],
                 ["Core services are expected to run after five minutes of kernel uptime, or ten for "
                  "delayed auto-start. These are review heuristics. Fast Startup can preserve kernel uptime.",
                  "Manual, triggered and on-demand services may stop normally. Printing, search and wireless "
                  "features are optional. A previous exit code alone cannot establish a current fault."])


def run(scan_time: datetime) -> Check:
    return interpret(query(SERVICES, scan_time), scan_time)
