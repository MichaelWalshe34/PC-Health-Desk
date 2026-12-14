"""Read visible local link states and existing Wi-Fi signal bars. No probes."""
from collections import Counter
from datetime import datetime

from results import Check, Table
from windows_data import Query, error_text, query


# The interface GUID is used only inside this process to avoid attaching a
# signal to the wrong adapter. Never ask for profile names, addresses or keys.
ADAPTERS = r"""
$items = Get-CimInstance -Namespace root\StandardCimv2 -OperationTimeoutSec 5 -Query 'SELECT InterfaceType, NdisPhysicalMedium, InterfaceAdminStatus, InterfaceOperationalStatus, MediaConnectState, HardwareInterface, Virtual, InterfaceGuid FROM MSFT_NetAdapter WHERE Hidden = FALSE'
foreach ($item in $items) {
    $kind = 'other'
    if ($item.Virtual -or $item.HardwareInterface -eq $false) { $kind = 'software' }
    elseif ($item.InterfaceType -eq 71 -or $item.NdisPhysicalMedium -in 1,9) { $kind = 'wifi' }
    elseif ($item.NdisPhysicalMedium -eq 10) { $kind = 'bluetooth' }
    elseif ($item.NdisPhysicalMedium -eq 8) { $kind = 'mobile' }
    elseif ($item.InterfaceType -eq 6 -or $item.NdisPhysicalMedium -eq 14) { $kind = 'wired' }

    $row = @{kind=$kind; admin=$item.InterfaceAdminStatus
             state=$item.InterfaceOperationalStatus; media=$item.MediaConnectState}
    if ($kind -eq 'wifi' -and $row.admin -eq 1 -and $row.state -eq 1 -and $row.media -eq 1) {
        try {
            $id = [guid]$item.InterfaceGuid
            $profiles = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]::GetConnectionProfiles()
            $matchesForAdapter = @(
                foreach ($profile in $profiles) {
                    if ($profile.IsWlanConnectionProfile -and $profile.NetworkAdapter -and
                        $profile.NetworkAdapter.NetworkAdapterId -eq $id) { $profile }
                }
            )
            if ($id -ne [guid]::Empty -and $matchesForAdapter.Count -eq 1) {
                $row.bars = $matchesForAdapter[0].GetSignalBars()
            }
        } catch { $row.signal_error = Get-QueryError $_ }
    }
    [pscustomobject]$row
}
"""

KINDS = {"wired": "Ethernet", "wifi": "Wi-Fi", "bluetooth": "Bluetooth",
         "mobile": "Mobile broadband", "software": "Virtual or software", "other": "Other"}


def link_state(row: dict) -> str:
    """Admin status, operational status and media state describe different things."""
    admin, state, media = row.get("admin"), row.get("state"), row.get("media")
    if type(admin) is int and admin == 2:
        return "Disabled"
    if any(type(value) is not int for value in (admin, state, media)):
        return "Unknown"
    if admin != 1:
        return "Unknown"
    if state == 1 and media == 1:
        return "Connected"
    if state in (2, 5, 7) and media == 2:
        return "Disconnected"
    if state == 6:
        return "Not present"
    return "Unknown"


def interpret(data: Query, scan_time: datetime) -> Check:
    counts = Counter()
    rows, gaps, readings, wifi = [], [], [], []
    if data.error:
        gaps.append("Adapter inventory · " + error_text(data.error))
    for item in data.rows:
        kind = item.get("kind")
        if not isinstance(kind, str) or kind not in KINDS:
            gaps.append("An unrecognised adapter record was skipped.")
            continue
        counts[kind] += 1
        label = f"{KINDS[kind]} {counts[kind]}"
        state = link_state(item)
        if kind == "wifi":
            wifi.append(state)
        signal = "Not applicable"
        if state == "Unknown":
            gaps.append(label + " · Incomplete or inconsistent link state.")
            if kind == "wifi":
                signal = "Could not check"
        elif kind == "wifi" and state == "Connected":
            bars, error = item.get("bars"), item.get("signal_error")
            if not error and type(bars) is int and 0 <= bars <= 5:
                signal = f"{bars} of 5 bars"
                readings.append(signal)
            else:
                signal = "Could not check"
                reason = error_text(error) if error else "No unique, valid signal reading."
                gaps.append(f"{label} signal · {reason}")
        rows.append([label, state, signal])

    if not rows:
        return Check("Local adapters", "No usable local adapter inventory.", "Could not check",
                     gaps=gaps or ["Windows returned no visible adapters."])
    connected = sum(state == "Connected" for _, state, _ in rows)
    assessed = sum(state != "Unknown" for _, state, _ in rows)
    if readings:
        detail = "Wi-Fi signal · " + ", ".join(readings) + "."
    elif "Connected" in wifi or "Unknown" in wifi:
        detail = "Wi-Fi signal unavailable."
    elif wifi:
        detail = "No connected Wi-Fi link."
    else:
        detail = "No visible Wi-Fi adapter."
    coverage = "Partial" if gaps else "Complete"
    summary = f"Connected links · {connected} of {assessed} assessed. {detail}"
    if not assessed:
        coverage = "Could not check"
        summary = "Local link states unavailable."
    return Check(
        "Local adapters", summary, coverage,
        gaps=list(dict.fromkeys(gaps)),
        tables=[Table("Visible network adapters", ["Adapter", "Link state", "Wi-Fi signal"], rows)],
        notes=[
            "A local link cannot confirm internet access. A disconnected spare adapter can be normal.",
            "Windows reports signal bars for an existing Wi-Fi connection when available. "
            "Bars do not measure speed. Adapter numbers apply to this scan only.",
        ],
        context_label="Local only",
    )


def run(scan_time: datetime) -> Check:
    return interpret(query(ADAPTERS), scan_time)
