"""Read exposed thermal zones and actual fan speeds without installing a monitor."""
from datetime import datetime
import math
import re

from results import Check, Table
from windows_data import Query, error_text, query


# Prefer the Windows thermal counters which are often readable without elevation.
# The ACPI provider can describe the same zones, so only use it as a fallback.
# Win32_Fan.DesiredSpeed is a requested speed, not a tachometer reading.
SENSORS = r"""
$zones = 0
try {
    Get-CimInstance -OperationTimeoutSec 4 -Query 'SELECT Name, HighPrecisionTemperature, Temperature FROM Win32_PerfFormattedData_Counters_ThermalZoneInformation' |
        ForEach-Object {
            if ($_.Name -ne '_Total') {
                $precise = $_.HighPrecisionTemperature
                $whole = $_.Temperature
                if (($precise -ge 2232 -and $precise -le 4731) -or
                    ($whole -ge 224 -and $whole -le 473)) { $zones++ }
                [pscustomobject]@{source='Windows'; decikelvin=$precise; kelvin=$whole}
            }
        }
} catch { [pscustomobject]@{source='Windows'; error=(Get-QueryError $_)} }

if ($zones -eq 0) {
    try {
        Get-CimInstance -Namespace root\wmi -OperationTimeoutSec 4 -Query 'SELECT Active, CurrentTemperature FROM MSAcpi_ThermalZoneTemperature' |
            ForEach-Object {
                if ($_.Active) {
                    [pscustomobject]@{source='ACPI'; decikelvin=$_.CurrentTemperature}
                }
            }
    } catch { [pscustomobject]@{source='ACPI'; error=(Get-QueryError $_)} }
}

# Read the local sensor tables only if a supported monitor has already published
# one. Never start a utility. Omit instance IDs, parent IDs and custom names.
foreach ($monitor in 'LibreHardwareMonitor','OpenHardwareMonitor') {
    try {
        Get-CimInstance -Namespace ('root\' + $monitor) -OperationTimeoutSec 4 -Query "SELECT Name, SensorType, Value FROM Sensor WHERE SensorType='Temperature' OR SensorType='Fan'" |
            ForEach-Object {
                $label = ''
                if ($_.Name -match '^(CPU Package|CPU Core #[0-9]{1,3}|GPU Core|GPU Hot Spot|GPU Memory|CPU Fan|GPU Fan|Fan #[0-9]{1,2}|System Fan|Motherboard)$') {
                    $label = $_.Name
                }
                [pscustomobject]@{source=$monitor; kind=$_.SensorType; value=$_.Value; label=$label}
            }
    } catch {
        # A missing optional namespace is normal on a clean Windows install.
        if ($_.Exception.StatusCode -notin 3,5,'InvalidNamespace','InvalidClass') {
            [pscustomobject]@{source=$monitor; error=(Get-QueryError $_)}
        }
    }
}
"""

PROVIDERS = {
    "Windows": "Windows thermal counters",
    "ACPI": "ACPI firmware",
    "LibreHardwareMonitor": "LibreHardwareMonitor",
    "OpenHardwareMonitor": "OpenHardwareMonitor",
}
LABEL = re.compile(r"CPU Package|CPU Core #[0-9]{1,3}|GPU Core|GPU Hot Spot|GPU Memory|"
                   r"CPU Fan|GPU Fan|Fan #[0-9]{1,2}|System Fan|Motherboard", re.I)


def reading(row: dict) -> tuple[str, float] | None:
    """Reject missing values and implausible units. These are data checks, not alarm limits."""
    source = row.get("source")
    if source in ("Windows", "ACPI"):
        tenths = row.get("decikelvin")
        kelvin = row.get("kelvin")
        if type(tenths) is int and 2232 <= tenths <= 4731:
            return "Temperature", tenths / 10 - 273.15
        if source == "Windows" and type(kelvin) is int and 224 <= kelvin <= 473:
            return "Temperature", kelvin - 273.15
        return None

    if source not in ("LibreHardwareMonitor", "OpenHardwareMonitor"):
        return None
    kind, value = row.get("kind"), row.get("value")
    if type(value) not in (int, float) or (isinstance(value, float) and not math.isfinite(value)):
        return None
    if kind == "Temperature" and -50 <= value <= 200:
        return kind, value
    if kind == "Fan" and 0 <= value <= 100_000 and value != 65535:
        return kind, value
    return None


def interpret(data: Query, scan_time: datetime) -> Check:
    rows, gaps = [], []
    counts = {"Temperature": 0, "Fan": 0}
    if data.error:
        gaps.append("Sensors — " + error_text(data.error))
    for row in data.rows:
        source = row.get("source")
        if not isinstance(source, str) or source not in PROVIDERS:
            gaps.append("Ignored a reading from an unrecognised source.")
            continue
        provider = PROVIDERS[source]
        if row.get("error"):
            gaps.append(f"{provider} — {error_text(row['error'])}")
            continue
        measurement = reading(row)
        if measurement is None:
            gaps.append(f"{provider} — missing or invalid sensor value.")
            continue
        kind, value = measurement
        counts[kind] += 1
        if source in ("Windows", "ACPI"):
            label = "Thermal zone"
        else:
            label = row.get("label")
            if (not isinstance(label, str) or not LABEL.fullmatch(label)
                    or ("fan" in label.casefold()) != (kind == "Fan")):
                label = kind
        text = f"{value:.1f} °C" if kind == "Temperature" else f"{value:,.0f} RPM"
        rows.append([f"{label} · {counts[kind]}", provider, text])

    if not counts["Temperature"]:
        gaps.append("No usable temperature reading was exposed.")
    if not counts["Fan"]:
        gaps.append("No measured fan speed was exposed. A target speed cannot confirm rotation.")
    coverage = "Partial" if gaps else "Complete"
    if not rows:
        coverage = "Could not check"
    summary = f"Temperature readings · {counts['Temperature']}  |  Fan speeds · {counts['Fan']}"
    return Check(
        "Temperatures and fans", summary, coverage, gaps=list(dict.fromkeys(gaps)),
        tables=[Table("Sensor readings", ["Sensor", "Source", "Reading"], rows)] if rows else [],
        notes=[
            "A thermal zone represents a region defined by firmware. It cannot be assumed to be "
            "the CPU. Sensor numbers apply to this scan only.",
            "These are single readings. A fan may stop at idle. Check the device's own limits "
            "before interpreting a temperature or speed. OK only indicates readable measurements.",
        ],
    )


def run(scan_time: datetime) -> Check:
    return interpret(query(SENSORS), scan_time)
