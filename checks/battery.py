"""Laptop battery estimates. Keep each pack and each source separate."""
from datetime import datetime

from results import Check, Finding, Table
from windows_data import Query, error_text, query

WEAR_WARNING = 20
UNKNOWN = 0xFFFFFFFF
RELATIVE = 0x40000000  # Windows BATTERY_CAPACITY_RELATIVE flag

# Instance names may contain private device information. Assign temporary
# numbers locally. Include Tag so a pack change cannot join two different packs.
BATTERY_SCRIPT = r"""
$desktop = $false
try {
    $pc = Get-CimInstance -Query 'SELECT PCSystemType FROM Win32_ComputerSystem' -OperationTimeoutSec 3
    $desktop = $pc.PCSystemType -in 1,3,4,5,7
} catch { [pscustomobject]@{source='type'; error=(Get-QueryError $_)} }
try {
    $packs = @(Get-CimInstance -Query 'SELECT DesignCapacity, FullChargeCapacity FROM Win32_Battery' -OperationTimeoutSec 3)
    [pscustomobject]@{source='inventory'; desktop=$desktop; count=$packs.Count}
    if ($desktop -and $packs.Count -eq 0) { return }
    foreach ($pack in $packs) {
        [pscustomobject]@{source='fallback'; design=$pack.DesignCapacity; full=$pack.FullChargeCapacity}
    }
} catch { [pscustomobject]@{source='inventory'; error=(Get-QueryError $_)} }

$slots = @{}
function Read-BatteryField($source, $statement, $field) {
    try {
        $records = Get-CimInstance -Namespace root\wmi -Query $statement -OperationTimeoutSec 3
        foreach ($record in $records) {
            if ($record.Active -eq $false) { continue }
            if (!$record.InstanceName -or !$record.Tag) {
                [pscustomobject]@{source=$source; error='malformed'}
                continue
            }
            $key = $record.InstanceName + '#' + $record.Tag
            if (!$slots.ContainsKey($key)) { $slots[$key] = $slots.Count + 1 }
            [pscustomobject]@{source=$source; slot=$slots[$key]; value=$record.$field
                              flags=$record.Capabilities}
        }
    } catch { [pscustomobject]@{source=$source; error=(Get-QueryError $_)} }
}
Read-BatteryField 'design' 'SELECT Active, InstanceName, Tag, DesignedCapacity, Capabilities FROM BatteryStaticData' 'DesignedCapacity'
Read-BatteryField 'full' 'SELECT Active, InstanceName, Tag, FullChargedCapacity FROM BatteryFullChargedCapacity' 'FullChargedCapacity'
Read-BatteryField 'cycles' 'SELECT Active, InstanceName, Tag, CycleCount FROM BatteryCycleCount' 'CycleCount'
"""

SOURCES = {"type": "Computer type", "inventory": "Battery inventory",
           "design": "Design capacity", "full": "Full-charge capacity", "cycles": "Cycle count"}


def group_packs(rows: list[dict], gaps: list[str]) -> list[dict]:
    """A missing or duplicated measurement must never shift another pack's values."""
    packs = {}
    fallback = []
    for row in rows:
        source = row.get("source")
        if not isinstance(source, str) or source not in (*SOURCES, "fallback"):
            gaps.append("Unrecognised battery data was skipped.")
        elif row.get("error"):
            gaps.append(f"{SOURCES.get(source, 'Battery')} · {error_text(row['error'])}")
        elif source == "fallback":
            # Win32_Battery supplies both capacities on the same object, in mWh.
            fallback.append({"design": row.get("design"), "full": row.get("full"), "flags": 0})
        elif source in ("design", "full", "cycles"):
            slot = row.get("slot")
            if type(slot) is not int or slot <= 0:
                gaps.append("A battery measurement could not be matched to a pack.")
                continue
            pack = packs.setdefault(slot, {})
            if source in pack:
                pack[source] = None
                if source == "design":
                    pack["flags"] = None
                gaps.append(f"Duplicate {SOURCES[source].lower()} readings were excluded.")
            else:
                pack[source] = row.get("value")
                if source == "design":
                    pack["flags"] = row.get("flags")
    # Win32_Battery uses a different identifier. Never join it by row order.
    if not packs and fallback:
        gaps.append("Using Win32_Battery capacity fallback. Detailed pack telemetry was unavailable.")
        return fallback
    return [packs[key] for key in sorted(packs)]


def wear_finding(label: str, design: int, full: int, wear: float, scan_time: datetime) -> Finding:
    return Finding(
        "Reduced full-charge capacity", label, "Warning",
        f"{full:,} mWh at full charge versus {design:,} mWh by design · {wear:.1f}% estimated wear.",
        f"This reaches the project's {WEAR_WARNING}% review threshold. Runtime may be shorter.",
        "Normal ageing, temperature or an inaccurate firmware estimate could explain the difference.",
        "Medium", "This compares two values reported by the battery. Actual runtime depends on workload.",
        ["Compare runtime during familiar tasks with what you usually see.",
         "If runtime is much shorter or shutdowns recur, ask support to review the manufacturer's guidance."],
        "Repeat the scan after normal use. Compare capacity and runtime under similar conditions.",
        latest=scan_time,
    )


def valid_count(value: object) -> bool:
    return type(value) is int and 0 < value < UNKNOWN


def interpret(data: Query, scan_time: datetime) -> Check:
    name = "Battery"
    if data.error:
        return Check(name, "Battery query unavailable.", "Could not check",
                     gaps=["Battery · " + error_text(data.error)])

    gaps, findings = [], []
    packs = group_packs(data.rows, gaps)
    inventory = next((r for r in data.rows if r.get("source") == "inventory" and not r.get("error")), {})
    count = inventory.get("count")
    if type(count) is int and count == 0 and inventory.get("desktop") is True and not packs and not gaps:
        return Check(name, "Windows reports a desktop or server with no battery.", "Not applicable")
    if not packs:
        gaps.append("No usable pack telemetry. A portable PC may have a missing battery or limited firmware support.")
        return Check(name, "Battery data unavailable.", "Could not check", gaps=gaps)
    if type(count) is int and count != len(packs):
        gaps.append("Inventory and telemetry pack counts differ. Some readings may be incomplete.")

    table = Table("Battery capacity", ["Pack", "Design", "Full charge", "Estimated wear", "Cycles"], [])
    measured = 0
    for index, pack in enumerate(packs, 1):
        label = f"Battery {index}"
        flags, cycles = pack.get("flags"), pack.get("cycles")
        design, full = pack.get("design"), pack.get("full")
        unit = "mWh"
        if type(flags) is not int or not 0 <= flags < UNKNOWN:
            unit = "(unit unknown)"
        elif flags & RELATIVE:
            unit = "relative units"
        readings = []
        for title, value in (("design capacity", design), ("full-charge capacity", full)):
            if valid_count(value):
                readings.append(f"{value:,} {unit}")
                measured += 1
            else:
                readings.append("Unavailable")
                gaps.append(f"{label} · Missing or invalid {title}.")
        wear_text = "Unavailable"
        if unit != "mWh":
            gaps.append(f"{label} · Capacity units cannot be verified as mWh. Wear was withheld.")
        elif valid_count(design) and valid_count(full):
            if full > design:
                gaps.append(f"{label} · Full charge exceeds design. Calibration or manufacturing variation can explain this.")
            else:
                wear = (design - full) * 100 / design
                wear_text = f"{wear:.1f}%"
                if wear >= WEAR_WARNING:
                    findings.append(wear_finding(label, design, full, wear, scan_time))
        if valid_count(cycles):
            cycle_text = f"{cycles:,}"
            measured += 1
        elif type(cycles) is int and cycles == 0:
            cycle_text = "0 (unconfirmed)"
            gaps.append(f"{label} · Zero cycles can also mean the counter is unsupported.")
        else:
            cycle_text = "Unavailable"
            gaps.append(f"{label} · Cycle count unavailable.")
        table.rows.append([label, *readings, wear_text, cycle_text])

    coverage = "Partial" if gaps else "Complete"
    if not measured:
        coverage = "Could not check"
    notes = ["Full charge is an estimate of maximum stored energy, separate from current charge. "
             f"Wear = 100 × (design − full charge) / design. The {WEAR_WARNING}% review point is a project heuristic.",
             "Pack numbers apply only to this scan. Firmware may omit cycle counts or report relative units."]
    return Check(name, f"Battery records · {len(packs)}. Wear estimates · "
                 f"{sum(row[3] != 'Unavailable' for row in table.rows)}.", coverage,
                 findings, list(dict.fromkeys(gaps)), [table], notes)


def run(scan_time: datetime) -> Check:
    return interpret(query(BATTERY_SCRIPT), scan_time)
