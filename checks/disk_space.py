"""Read local capacity once per volume and apply configurable space rules."""

import math
import re
from datetime import datetime

from results import Check, Finding, Table
from windows_data import Query, error_text, query

GIB = 1024 ** 3
# (percent free, GiB free for the combined rule, independent GiB floor)
PROBLEM = (5, 20, 2)
WARNING = (15, 50, 10)

# Win32_Volume covers local volumes rather than network mappings. Match its
# temporary volume IDs to partition metadata here. Never export IDs or paths.
VOLUMES = r"""
$parts = @{}
try {
    $partitions = Get-CimInstance -Namespace root\Microsoft\Windows\Storage -ClassName MSFT_Partition -Property AccessPaths,GptType,MbrType,IsSystem
    foreach ($partition in $partitions) {
        foreach ($path in $partition.AccessPaths) {
            if ($path -like '\\?\Volume{*') { $parts[$path] = $partition }
        }
    }
} catch {
    [pscustomobject]@{ partition_error = (Get-QueryError $_) }
}
$seen = @{}
$systemDrive = [System.Environment]::SystemDirectory.Substring(0,2)
$volumes = Get-CimInstance -ClassName Win32_Volume -Filter 'DriveType=3' -Property DeviceID,DriveLetter,Capacity,FreeSpace,SystemVolume,BootVolume
foreach ($volume in $volumes) {
    $key = $volume.DeviceID
    if ($seen.ContainsKey($key)) { continue }
    $seen[$key] = $true
    $part = $parts[$key]
    $role = 'Data'
    if ($volume.BootVolume -or $volume.DriveLetter -eq $systemDrive) {
        $role = 'Windows'
    } elseif ($part.GptType -eq '{de94bba4-06d1-4d40-a16a-bfd50179d6ac}' -or $part.MbrType -eq 0x27) {
        $role = 'Recovery'
    } elseif ($volume.SystemVolume -or $part.IsSystem -or $part.GptType -in @(
        '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}', '{e3c9e316-0b5c-4db8-817d-f92df00215ae}'
    )) {
        $role = 'Reserved'
    }
    $letter = $volume.DriveLetter
    if (!$letter) {
        # Folder mounts may contain names. Keep only the parent drive.
        foreach ($path in $part.AccessPaths) {
            if ($path -match '^[A-Z]:\\.') { $letter = $path.Substring(0,2); break }
        }
    }
    [pscustomobject]@{
        letter = $letter
        folder = [bool](!$volume.DriveLetter -and $letter)
        role = $role
        total = $volume.Capacity
        free = $volume.FreeSpace
    }
}
"""


def classify(total: int, free: int) -> tuple[str, str]:
    """Classify valid byte counts. Compare integers so rounding cannot change a result."""
    for severity, limits in (("Problem", PROBLEM), ("Warning", WARNING)):
        percent, combined, floor = limits
        if free < floor * GIB:
            return severity, f"Free space is below {floor} GiB."
        if free * 100 < percent * total and free < combined * GIB:
            return severity, f"Free space is below both {percent}% and {combined} GiB."
    return "OK", ""


def rule_text(severity: str, limits: tuple[int, int, int]) -> str:
    percent, combined, floor = limits
    return f"{severity} below both {percent}% and {combined} GiB, or below {floor} GiB at any percentage."


def free_space_goal(total: int) -> str:
    """Clear each absolute floor and at least one half of each AND rule."""
    size = total / GIB
    goal = 0
    for percent, combined, floor in (PROBLEM, WARNING):
        goal = max(goal, floor, min(size * percent / 100, combined))
    if goal > size:
        return "This volume is smaller than a configured floor. Review its purpose with support."
    # Round the suggested target up so the displayed goal clears the threshold.
    return f"Aim for at least {math.ceil(goal * 10) / 10:.1f} GiB free at this capacity."


def space_finding(mount: str, severity: str, observed: str, trigger: str, total: int,
                  scan_time: datetime) -> Finding:
    return Finding(
        title=f"Low free space on {mount}",
        component=mount,
        severity=severity,
        observed=observed,
        interpretation=f"{trigger} Large saves, installs or updates may run out of room.",
        alternatives="Temporary files or an intentional large download could explain this. "
                     "Space alone cannot establish drive failure.",
        confidence="High",
        reason="Windows reported the capacity and available bytes directly. The cause is unknown.",
        steps=[
            "Check Storage in Windows Settings to see which categories take the most room.",
            "If needed, back up personal files you recognise before moving them. Leave system folders alone.",
        ],
        verify=free_space_goal(total) + " Scan again and compare free GiB. "
               "Ask support if space keeps dropping or you are unsure what is safe to move.",
        latest=scan_time,
    )


def interpret(volumes: Query, scan_time: datetime) -> Check:
    table = Table("Local fixed volumes", ["Mount", "Total GiB", "Used GiB", "Free GiB", "Free", "Result"], [])
    findings, gaps = [], []
    notes = [
        "Project rules, evaluated before rounding. " + rule_text("Problem", PROBLEM)
        + " " + rule_text("Warning", WARNING),
        "One mount per volume. Folder locations are masked. Unmounted volumes and "
        "identified recovery and reserved partitions are outside these rules.",
    ]
    if volumes.error:
        gaps.append("Local volume query — " + error_text(volumes.error))

    seen = set()
    metrics = {}
    folders = 0
    # CIM enumeration order can vary. Put the Windows volume first, then sort by letter.
    def mount_order(row: dict) -> tuple[bool, str]:
        return row.get("role") != "Windows", str(row.get("letter"))

    for row in sorted(volumes.rows, key=mount_order):
        if "partition_error" in row:
            gaps.append("Partition roles and folder mounts — " + error_text(row["partition_error"]))
            continue
        role = row.get("role")
        letter = row.get("letter")
        if role in ("Recovery", "Reserved") or ("letter" in row and not letter):
            continue
        if role not in ("Windows", "Data") or not re.fullmatch("[A-Z]:", str(letter)):
            gaps.append("A volume had invalid mount or role information.")
            continue
        if row.get("folder"):
            folders += 1
            mount = f"{letter} folder {folders}"
        else:
            mount = letter
        if mount in seen:
            continue
        mount_key = mount
        if role == "Windows":
            mount += " (Windows)"
        if row.get("error"):
            gaps.append(f"{mount} — " + error_text(row["error"]))
            continue
        total, free = row.get("total"), row.get("free")
        if type(total) is not int or type(free) is not int or total <= 0 or not 0 <= free <= total:
            gaps.append(f"{mount} — missing or invalid capacity data. The volume may be unavailable.")
            continue
        seen.add(mount_key)
        severity, trigger = classify(total, free)
        if role == "Windows":
            metrics["free_mib"] = free // 2**20
            metrics["space_level"] = {"OK": 0, "Warning": 1, "Problem": 2}[severity]
        percentage = f"{free * 100 / total:.2f}%"
        available = f"{free / GIB:,.2f}"
        table.rows.append([mount, f"{total / GIB:,.2f}", f"{(total-free) / GIB:,.2f}",
                           available, percentage, severity])
        if severity != "OK":
            observed = f"{available} GiB free out of {total / GIB:,.2f} GiB ({percentage})."
            findings.append(space_finding(mount, severity, observed, trigger, total, scan_time))

    if table.rows:
        coverage = "Partial" if gaps else "Complete"
        noun = "volume" if len(table.rows) == 1 else "volumes"
        summary = f"Checked {len(table.rows)} fixed {noun}. {len(findings)} low on space."
    else:
        coverage = "Could not check" if gaps else "Not applicable"
        summary = "No eligible local volumes could be assessed."
    return Check("Disk space", summary, coverage, findings, gaps, [table] if table.rows else [], notes,
                 metrics=metrics)


def run(scan_time: datetime) -> Check:
    return interpret(query(VOLUMES), scan_time)
