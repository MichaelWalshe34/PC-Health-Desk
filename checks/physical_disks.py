"""Keep Windows health, driver predictions and measured disk data separate."""
from datetime import datetime

from results import Check, Finding, Table
from windows_data import Query, error_text, query


# MSFT_Disk represents the disks Windows sees. With RAID or virtualisation
# these can be logical devices. The temporary device paths never leave PowerShell.
INVENTORY = r"""
$disks = Get-CimInstance -Namespace root\Microsoft\Windows\Storage -ClassName MSFT_Disk -Property Number,BusType,HealthStatus,Size,Path -OperationTimeoutSec 4 | Sort-Object Number
"""

STORAGE = INVENTORY + r"""
function Read-Driver($class, $property) {
    try {
        Get-CimInstance -Namespace root\wmi -ClassName $class -Property Active,InstanceName,$property -OperationTimeoutSec 4 |
            Where-Object { $_.Active -and $_.InstanceName }
    } catch { [pscustomobject]@{ error=(Get-QueryError $_) } }
}

# Match a single active instance by its complete device path, never by row
# order or a partial model name. Drop the driver's trailing instance suffix.
function Match-Driver($records, $path) {
    foreach ($record in $records) {
        if ($record.error) { return $record }
    }
    $hits = @(
        foreach ($record in $records) {
            $name = $record.InstanceName -replace '_[0-9]+$', ''
            $prefix = '\\?\' + $name.Replace('\','#') + '#'
            if ($path -and $path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
                $record
            }
        }
    )
    if ($hits.Count -eq 1) { return $hits[0] }
    return @{error='unmatched'}
}

$status = @(Read-Driver 'MSStorageDriver_FailurePredictStatus' 'PredictFailure')
$data = @(Read-Driver 'MSStorageDriver_FailurePredictData' 'VendorSpecific')
foreach ($disk in $disks) {
    # Loading the Storage cmdlet can replace numeric CIM values with labels.
    # Always read the original values, including nulls, from the CIM properties.
    $bus = $disk.CimInstanceProperties['BusType'].Value
    $health = $disk.CimInstanceProperties['HealthStatus'].Value
    $row = @{number=$disk.Number; bus=$bus; size=$disk.Size; health=$health}
    $prediction = Match-Driver $status $disk.Path
    $row.predicted = $prediction.PredictFailure
    $row.predict_error = $prediction.error

    # ATA SMART stores 30 twelve-byte entries after the revision word.
    # Keep only IDs and normalized current values. Ignore proprietary raw bytes.
    if ($bus -in 3,11) {
        $block = Match-Driver $data $disk.Path
        $bytes = $block.VendorSpecific
        if ($block.error) { $row.smart_error = $block.error }
        elseif ($bytes.Count -eq 512 -and (($bytes | Measure-Object -Sum).Sum % 256) -eq 0) {
            $row.attributes = @(
                for ($i = 2; $i -lt 362; $i += 12) {
                    if ($bytes[$i] -in 5,9,187,188,194,197,198,199,233) {
                        [pscustomobject]@{id=$bytes[$i]; current=$bytes[$i+3]}
                    }
                }
            )
        } else { $row.smart_error = 'malformed' }
    }

    try {
        # The storage cmdlet handles the association with this specific disk.
        $counter = @(Get-StorageReliabilityCounter -Disk $disk)
        if ($counter.Count -eq 1) {
            $row.hours = $counter[0].PowerOnHours
            $row.wear = $counter[0].Wear
            $row.read = $counter[0].ReadErrorsUncorrected
            $row.write = $counter[0].WriteErrorsUncorrected
        } else { $row.counter_error = 'unmatched' }
    } catch { $row.counter_error = Get-QueryError $_ }
    [pscustomobject]$row
}
"""

BUSES = {1: "SCSI", 3: "ATA", 7: "USB", 8: "RAID", 10: "SAS", 11: "SATA",
         14: "Virtual", 15: "File-backed", 16: "Storage Spaces", 17: "NVMe"}
HEALTH = {0: "Healthy", 1: "Warning", 2: "Unhealthy"}
NOTES = [
    "Disk numbers are Windows devices, separate from volume letters. Generic Windows health "
    "and reliability counters do not constitute a SMART test. A clear prediction cannot rule out failure.",
    "USB bridges can hide SMART. NVMe uses different health logs. RAID and virtual disks can "
    "hide underlying devices. No matching driver data means those readings are unknown.",
]


def number(value: object, maximum: int = 2**64 - 1) -> bool:
    return type(value) is int and 0 <= value <= maximum


def attributes(items: object) -> str:
    """Normalized ATA values have vendor-specific scales, never assume counts or °C."""
    if not isinstance(items, list):
        return ""
    values = {}
    for item in items:
        if not isinstance(item, dict):
            return ""
        key, current = item.get("id"), item.get("current")
        if not number(key, 254) or not key or key in values or not number(current, 253) or not current:
            return ""
        values[key] = current
    return " · ".join(f"ID {key} = {value}" for key, value in values.items())


def concern(device: str, health: str, predicted: object, errors: bool, scan: datetime) -> Finding:
    severe = predicted is True or health == "Unhealthy"
    evidence = [f"Windows health · {health}"]
    if predicted is True:
        evidence.append("Driver predicts failure")
    if errors:
        evidence.append("Uncorrected errors recorded")
    return Finding(
        "Storage failure risk" if severe else "Storage warning", device,
        "Problem" if severe else "Warning", ". ".join(evidence) + ".",
        "The disk or its storage path has raised a concern. Protect important files first.",
        "The drive, controller or connection could be involved. Error counts may be historical.",
        "High" if predicted is True else "Medium",
        "The driver explicitly predicts failure." if predicted is True else
        "Windows reported a warning or error evidence. This snapshot cannot isolate the cause.",
        ["Check that important files have a current, readable backup on separate storage.",
         "Avoid stress tests. If files are unreadable or no backup exists, seek support promptly."],
        "Ask support to compare these readings with the device diagnostics. A cleared warning "
        "alone does not confirm recovery.", latest=scan,
    )


def interpret(data: Query, scan_time: datetime) -> Check:
    name = "Physical disk health"
    if not data.rows:
        reason = error_text(data.error) if data.error else "No disks were returned."
        return Check(name, "Disk health unavailable.", "Could not check",
                     gaps=["Physical disk inventory · " + reason], notes=NOTES.copy())
    status = Table("Windows disks", ["Device", "Bus", "Size GiB", "Windows health", "Driver prediction"], [])
    counters = Table("Storage reliability counters", ["Device", "Hours on", "Wear used", "Uncorrected reads",
                                                      "Uncorrected writes"], [])
    smart = Table("ATA SMART · normalized values", ["Device", "Attribute ID and value"], [])
    notes, findings, missing = NOTES.copy(), [], {}
    evaluated = 0
    for index, row in enumerate(data.rows, 1):
        device = f"Disk {row['number']}" if number(row.get("number"), 65535) else f"Device #{index}"

        def gap(source, error):
            reason = "No unique matching reading." if error == "unmatched" else error_text(error)
            missing.setdefault(f"{source} · {reason}", []).append(device)

        bus = row.get("bus")
        size = row.get("size")
        code = row.get("health")
        health = HEALTH.get(code) if number(code) else None
        if not health:
            gap("Windows health", "unsupported")
        prediction = row.get("predicted")
        if type(prediction) is not bool:
            gap("Driver failure prediction", row.get("predict_error") or "unmatched")
            prediction = None
        label = "Unknown" if prediction is None else ("Failure predicted" if prediction else "No failure predicted")
        status.rows.append([device, BUSES.get(bus, "Other") if number(bus) else "Unknown",
                            f"{size / 2**30:,.1f}" if number(size) and size else "Unknown",
                            health or "Unknown", label])

        if bus in (3, 11):
            values = attributes(row.get("attributes"))
            if values:
                smart.rows.append([device, values])
            else:
                gap("ATA SMART attributes", row.get("smart_error") or "unmatched")
        hours, wear, read, write = (row.get(k) for k in ("hours", "wear", "read", "write"))
        cells = [str(hours) if number(hours) else "—", f"{wear}%" if number(wear, 100) else "—",
                 str(read) if number(read) else "—", str(write) if number(write) else "—"]
        if "—" in cells:
            gap("Reliability counters", row.get("counter_error") or "unmatched")
        if any(cell != "—" for cell in cells):
            counters.rows.append([device, *cells])
        errors = any(number(value) and value > 0 for value in (read, write))
        if health or prediction is not None or errors:
            evaluated += 1
        if prediction or health in ("Unhealthy", "Warning") or errors:
            findings.append(concern(device, health or "Unknown", prediction, errors, scan_time))

    gaps = [f"{reason} ({', '.join(devices)})" for reason, devices in missing.items()]
    if data.error:
        gaps.append("Disk query · " + error_text(data.error))
    if smart.rows:
        notes.append("Normalized SMART values use vendor-specific scales. They are not raw counts or temperatures.")
    if counters.rows:
        notes.append("Dashes mean unavailable. Uncorrected error counts may span the device lifetime.")
    coverage = "Partial" if gaps else "Complete"
    if not evaluated:
        coverage = "Could not check"
    summary = (f"Health assessed for {evaluated} of {len(status.rows)} disks. "
               f"ATA SMART readings for {len(smart.rows)}. Alerts · {len(findings)}.")
    return Check(name, summary, coverage, findings, gaps,
                 [table for table in (status, smart, counters) if table.rows], notes)


def run(scan_time: datetime) -> Check:
    return interpret(query(STORAGE), scan_time)
