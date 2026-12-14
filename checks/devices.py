"""Report present devices by class and Device Manager code without instance IDs."""
from collections import Counter
from datetime import datetime

from results import Check, Finding, Table
from windows_data import Query, error_text, query

# Names can include personal Bluetooth names and serial numbers. A class and
# status code are enough to find the relevant entry in Device Manager.
DEVICES = r"""
Get-CimInstance -OperationTimeoutSec 8 -Query 'SELECT Present, PNPClass, ConfigManagerErrorCode FROM Win32_PnPEntity' |
    ForEach-Object {
        [pscustomobject]@{present=$_.Present; category=$_.PNPClass; code=$_.ConfigManagerErrorCode}
    }
"""

CLASSES = {
    "audioendpoint": "Audio", "bluetooth": "Bluetooth", "camera": "Camera",
    "diskdrive": "Disk drive", "display": "Display adapter", "hidclass": "Input",
    "image": "Imaging", "keyboard": "Keyboard", "media": "Audio or video",
    "monitor": "Monitor", "mouse": "Mouse", "net": "Network adapter",
    "ports": "Ports", "printer": "Printer", "scsiadapter": "Storage controller",
    "system": "System", "usb": "USB", "usbdevice": "USB device",
}

# Configuration states need context. They do not by themselves prove a fault.
STATES = {
    21: "Removal in progress", 22: "Disabled in Windows", 29: "Disabled by firmware",
    32: "Driver service disabled", 45: "Disconnected", 46: "Shutdown in progress",
    47: "Prepared for removal", 54: "Being reset",
}
ISSUES = {
    1: "Device is not configured correctly", 10: "Device could not start",
    12: "Resource conflict", 14: "Restart requested to finish setup",
    18: "Driver installation needs attention", 19: "Configuration is incomplete or damaged",
    24: "Device unavailable or not working", 28: "Driver not installed",
    31: "Windows could not load the required drivers", 37: "Driver could not initialise",
    39: "Driver could not load", 43: "Device reported a problem and Windows stopped it",
    48: "Driver blocked", 51: "Waiting for another device", 52: "Driver signature not verified",
}


def problem(code: int, category: str, count: int, meaning: str, scan: datetime) -> Finding:
    missing = code == 28
    return Finding(
        "Missing device driver" if missing else "Device needs review", category, "Warning",
        f"Device Manager Code {code} · {category} · {count} affected.",
        meaning + ". The associated function may be unavailable.",
        "Setup could be incomplete or Windows may lack a matching driver." if missing else
        "A setup change, driver issue or connected accessory could explain this state.",
        "High" if missing else "Medium",
        "Windows specifically reports that the driver is not installed." if missing else
        "Windows reported a problem code. This alone cannot isolate the cause.",
        [f"Open Device Manager. Check Properties → General for Code {code} in this category.",
         "Confirm whether the feature works and note recent setup changes. "
         "Ask support to check the exact model before considering driver changes."],
        "Rescan after setup finishes. Check that the code clears and the feature works. "
        "If the code persists, take it to support.", latest=scan,
    )


def interpret(data: Query, scan_time: datetime) -> Check:
    gaps, findings = [], []
    grouped = Counter()
    checked = 0
    if data.error:
        gaps.append("Device inventory · " + error_text(data.error))
    for row in data.rows:
        if row.get("present") is False:
            continue
        code = row.get("code")
        if row.get("present") is not True or type(code) is not int or not 0 <= code < 0xFFFFFFFF:
            gaps.append("A device had no reliable presence or problem code.")
            continue
        checked += 1
        if code:
            key = row.get("category")
            category = CLASSES.get(key.lower(), "Other devices") if isinstance(key, str) else "Other devices"
            grouped[code, category] += 1

    if not checked:
        return Check("Device Manager", "No readable present devices.", "Could not check",
                     gaps=list(dict.fromkeys(gaps)) or ["No present device records were returned."])

    table = Table("Devices with nonzero codes", ["Category", "Count", "Code", "Windows state"], [])
    for (code, category), count in sorted(grouped.items()):
        meaning = STATES.get(code) or ISSUES.get(code, "Windows reported a device problem")
        table.rows.append([category, str(count), str(code), meaning])
        if code not in STATES:
            findings.append(problem(code, category, count, meaning, scan_time))
    missing = sum(count for (code, _), count in grouped.items() if code == 28)
    disabled = sum(count for (code, _), count in grouped.items() if code in (22, 29, 32))
    summary = (f"Present devices · {checked}. Nonzero codes · {sum(grouped.values())}. "
               f"Disabled devices or drivers · {disabled}. Missing drivers (Code 28) · {missing}.")
    return Check("Device Manager", summary, "Partial" if gaps else "Complete",
                 findings, list(dict.fromkeys(gaps)), [table] if grouped else [],
                 ["Only present devices are checked. Categories replace device names for privacy. "
                  "Disabled or transitional states are listed separately from fault alerts. "
                  "A disabled device may be intentional. Confirm its purpose before changing it.",
                  "Driver age and update availability were not assessed. A code cannot establish hardware failure."],
                 metrics={"missing_drivers": missing, "disabled": disabled})


def run(scan_time: datetime) -> Check:
    return interpret(query(DEVICES), scan_time)
