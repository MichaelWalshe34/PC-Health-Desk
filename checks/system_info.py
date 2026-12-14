"""Inventory only. Model names and memory size cannot diagnose performance."""

from datetime import datetime

from results import Check, Table, local_time, redact
from windows_data import Query, error_text, query


# Keep each source independent, but start PowerShell only once. Select just
# the properties we need so that IDs, serial numbers and account names stay out.
SYSTEM_SCRIPT = r"""
function Read-Part($source, [scriptblock]$read) {
    try {
        & $read | ForEach-Object {
            $_['source'] = $source
            [pscustomobject]$_
        }
    } catch {
        [pscustomobject]@{source=$source; error=(Get-QueryError $_)}
    }
}

Read-Part 'Windows' {
    Get-CimInstance -Query 'SELECT Caption, BuildNumber, OSArchitecture, LastBootUpTime FROM Win32_OperatingSystem' -OperationTimeoutSec 4 |
        ForEach-Object {
            $boot = $_.LastBootUpTime
            if ($boot) { $boot = $boot.ToUniversalTime().ToString('o') }
            @{edition=$_.Caption; build=$_.BuildNumber; architecture=$_.OSArchitecture; boot=$boot}
        }
}
Read-Part 'Display version' {
    $key = 'HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $version = [Microsoft.Win32.Registry]::GetValue($key, 'DisplayVersion', $null)
    # Older Windows 10 releases used ReleaseId. On newer builds it can be stale.
    if (!$version) {
        $build = [Microsoft.Win32.Registry]::GetValue($key, 'CurrentBuildNumber', $null)
        if ($build -and [int]$build -lt 19042) {
            $version = [Microsoft.Win32.Registry]::GetValue($key, 'ReleaseId', $null)
        }
    }
    @{version=$version}
}
Read-Part 'CPU' {
    Get-CimInstance -Query 'SELECT Name FROM Win32_Processor' -OperationTimeoutSec 4 |
        ForEach-Object { @{cpu=$_.Name} }
}
Read-Part 'Graphics' {
    Get-CimInstance -Query 'SELECT Name FROM Win32_VideoController' -OperationTimeoutSec 4 |
        ForEach-Object { @{gpu=$_.Name} }
}
Read-Part 'Memory' {
    Get-CimInstance -Query 'SELECT TotalPhysicalMemory FROM Win32_ComputerSystem' -OperationTimeoutSec 4 |
        ForEach-Object { @{ram=$_.TotalPhysicalMemory} }
}
Read-Part 'Motherboard' {
    Get-CimInstance -Query 'SELECT Manufacturer, Product FROM Win32_BaseBoard' -OperationTimeoutSec 4 |
        ForEach-Object { @{maker=$_.Manufacturer; model=$_.Product} }
}
"""

FIELDS = {
    "Windows": {"edition": "Windows edition", "build": "Build",
                "architecture": "OS architecture", "boot": "Last kernel boot"},
    "Display version": {"version": "Display version"},
    "CPU": {"cpu": "CPU model"},
    "Graphics": {"gpu": "Graphics adapter"},
    "Memory": {"ram": "Physical RAM reported by Windows"},
    "Motherboard": {"maker": "Motherboard manufacturer", "model": "Motherboard model"},
}

PLACEHOLDERS = {
    "", "na", "none", "null", "unknown", "notspecified", "notapplicable",
    "notavailable", "notprovided", "defaultstring", "tobefilledbyoem", "oem",
    "systemproductname", "systemmanufacturer", "baseboardmanufacturer",
    "baseboardproductname", "baseboardproduct", "systemversion", "invalid",
}


def display_value(key: str, value: object, scan_time: datetime) -> str:
    """An empty string indicates missing or unusable evidence."""
    if key == "ram":
        if type(value) is int and 0 < value < 2**64:
            return f"{value / 2**30:.2f} GiB"
        return ""
    if not isinstance(value, str):
        return ""
    if key == "boot":
        try:
            boot = datetime.fromisoformat(value)
            if boot.tzinfo is None or boot > scan_time:
                return ""
            minutes = int((scan_time - boot).total_seconds() // 60)
            days, rest = divmod(minutes, 1440)
            hours, minutes = divmod(rest, 60)
            return f"{local_time(boot)} · Uptime since Windows kernel boot: {days}d {hours}h {minutes}m"
        except (ValueError, OverflowError):
            return ""
    # Ignore case, spaces and punctuation in OEM placeholders.
    normalized = "".join(char for char in value.casefold() if char.isalnum())
    if normalized in PLACEHOLDERS:
        return ""
    return redact(" ".join(value.split()))[:180]


def interpret(data: Query, scan_time: datetime) -> Check:
    name = "System information"
    if data.error:
        return Check(name, "Inventory unavailable.", "Could not check",
                     gaps=[f"System inventory — {error_text(data.error)}"])

    rows = []
    gaps = []
    known = 0
    for source, fields in FIELDS.items():
        records = [item for item in data.rows if item.get("source") == source]
        if not records:
            gaps.append(f"{source} — Windows returned no information.")
        for number, record in enumerate(records, 1):
            suffix = f" {number}" if len(records) > 1 else ""
            error = record.get("error")
            if error:
                reason = error_text(error if isinstance(error, str) else "malformed")
                gaps.append(f"{source}{suffix} — {reason}")
                continue
            for key, label in fields.items():
                value = display_value(key, record.get(key), scan_time)
                if value:
                    known += 1
                else:
                    gaps.append(f"{label}{suffix} — missing, generic or invalid value.")
                rows.append([label + suffix, value or "Unavailable"])

    if not known:
        return Check(name, "No usable inventory fields.", "Could not check", gaps=gaps)
    return Check(
        name, f"{known} inventory fields available. Specifications alone do not measure performance.",
        "Partial" if gaps else "Complete", gaps=gaps,
        tables=[Table("System inventory", ["Item", "Windows reported"], rows)],
        notes=[
            "Fast Startup can restore the previous Windows kernel session after shutdown. "
            "Uptime can therefore exceed the time since you pressed the power button.",
            "Windows may report less physical RAM than installed because some memory is reserved. "
            "Missing firmware details alone do not indicate a fault.",
        ],
    )


def run(scan_time: datetime) -> Check:
    return interpret(query(SYSTEM_SCRIPT), scan_time)
