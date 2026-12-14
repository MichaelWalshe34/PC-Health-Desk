"""Short local samples. Always divide counter changes by measured elapsed time."""
from datetime import datetime
import re

from results import Check, Table, redact
from windows_data import Query, error_text, query

MIB = 1024**2
TICKS = 10_000_000  # Windows performance timers use 100 ns units.

# Collect the slower per-process disk reports outside the CPU interval, avoiding
# most of our own sampling overhead. Each disk report gets its own clock reading.
# Keep PIDs and start times inside PowerShell. An opaque row number joins samples.
SAMPLE = r"""
$clock = [Diagnostics.Stopwatch]::StartNew()
$keys = @{}
function Slot($key) {
    if (!$keys.ContainsKey($key)) { $keys[$key] = $keys.Count + 1 }
    $keys[$key]
}
function Read-ProcessIO {
    try {
        $apps = [Windows.System.Diagnostics.ProcessDiagnosticInfo,Windows.System.Diagnostics,ContentType=WindowsRuntime]::GetForProcesses()
        $errors = @{}
        $deadline = $clock.ElapsedMilliseconds + 6500
        foreach ($app in $apps) {
            if ($clock.ElapsedMilliseconds -gt $deadline) {
                $errors['timeout']=$true
                break
            }
            try {
                if (!$app.ProcessId) { continue }
                $born = $app.ProcessStartTime.UtcTicks
                if (!$born) { continue }
                $slot = Slot "io-$($app.ProcessId)-$born"
                $io = $app.DiskUsage.GetReport()
                if (!$io) { $errors['failed']=$true; continue }
                [pscustomobject]@{kind='io'; slot=$slot; round=$round; t=$clock.Elapsed.Ticks
                    name=$app.ExecutableFileName; read=$io.BytesReadCount; write=$io.BytesWrittenCount}
            } catch { $errors[(Get-QueryError $_)] = $true }
        }
        foreach ($errorCode in $errors.Keys) { [pscustomobject]@{kind='io';error=$errorCode} }
    } catch { [pscustomobject]@{kind='io';error=(Get-QueryError $_)} }
}
foreach ($round in 0,1) {
    if ($round -eq 0) { Read-ProcessIO }
    try {
        $cpu = Get-CimInstance -OperationTimeoutSec 4 -Query "SELECT PercentIdleTime,Timestamp_Sys100NS FROM Win32_PerfRawData_PerfOS_Processor WHERE Name='_Total'"
        [pscustomobject]@{kind='cpu';round=$round; idle=$cpu.PercentIdleTime;t=$cpu.Timestamp_Sys100NS}
    } catch { [pscustomobject]@{kind='cpu';error=(Get-QueryError $_)} }
    try {
        $sys = [Windows.System.Diagnostics.SystemDiagnosticInfo,Windows.System.Diagnostics,ContentType=WindowsRuntime]::GetForCurrentSystem()
        $ram = $sys.MemoryUsage.GetReport()
        [pscustomobject]@{kind='ram';round=$round;t=$clock.Elapsed.Ticks
            total=$ram.TotalPhysicalSizeInBytes;free=$ram.AvailableSizeInBytes}
    } catch { [pscustomobject]@{kind='ram';error=(Get-QueryError $_)} }
    # Keep a second pair in case the primary performance provider times out.
    try {
        $times = $sys.CpuUsage.GetReport()
        if ($times) {
            [pscustomobject]@{kind='cpu_alt';round=$round;t=$clock.Elapsed.Ticks
                idle=$times.IdleTime.Ticks;kernel=$times.KernelTime.Ticks;user=$times.UserTime.Ticks}
        }
    } catch { } # Optional fallback. The main counter has its own error reporting.
    try {
        Get-CimInstance -OperationTimeoutSec 4 -Query 'SELECT Name,PercentIdleTime,DiskReadBytesPersec,DiskWriteBytesPersec,Timestamp_Sys100NS FROM Win32_PerfRawData_PerfDisk_PhysicalDisk' |
            ForEach-Object {
                if ($_.Name -match '^([0-9]+)( |$)') {
                    [pscustomobject]@{kind='disk';slot=[int]$Matches[1];round=$round;t=$_.Timestamp_Sys100NS
                        idle=$_.PercentIdleTime;read=$_.DiskReadBytesPersec;write=$_.DiskWriteBytesPersec}
                }
            }
    } catch { [pscustomobject]@{kind='disk';error=(Get-QueryError $_)} }
    try {
        Get-CimInstance -OperationTimeoutSec 4 -Query 'SELECT IDProcess,Name,ElapsedTime,PercentProcessorTime,WorkingSet,Timestamp_Sys100NS FROM Win32_PerfRawData_PerfProc_Process' |
            ForEach-Object {
                if ($_.IDProcess -gt 0 -and $_.ElapsedTime) {
                    $slot = Slot "cpu-$($_.IDProcess)-$($_.ElapsedTime)"
                    [pscustomobject]@{kind='process';slot=$slot;round=$round;name=$_.Name
                        cores=[Environment]::ProcessorCount;t=$_.Timestamp_Sys100NS
                        cpu=$_.PercentProcessorTime;ram=$_.WorkingSet}
                }
            }
    } catch { [pscustomobject]@{kind='process';error=(Get-QueryError $_)} }
    if ($round -eq 0) { Start-Sleep -Seconds 3 } else { Read-ProcessIO }
}
"""


def run(scan_time: datetime) -> Check:
    return interpret(query(SAMPLE), scan_time)


def counter(row, field):
    value = row.get(field)
    if type(value) is not int or not 0 <= value < 2**64:
        raise ValueError
    return value


def delta(first, last, field):
    change = counter(last, field) - counter(first, field)
    if change < 0:
        raise ValueError  # Restarted or wrapped counter. Do not invent a rate.
    return change


def busy(first, last, elapsed):
    idle = delta(first, last, "idle") / elapsed
    # Providers refresh independently. A small timing skew can exceed 100% idle.
    if idle > 1.05:
        raise ValueError
    return max(0.0, 100 * (1 - idle))


def process_name(row):
    name = row.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[\w .()+#-]{1,75}", name):
        return "[masked app]"
    return redact(name)


LABELS = {"cpu": "CPU", "cpu_alt": "CPU fallback", "ram": "RAM", "disk": "Physical disk activity",
          "process": "Process CPU and memory", "io": "Process disk I/O"}


def paired(rows, gaps):
    """Join only records with the same source and process lifetime or disk number."""
    pairs = {}
    for row in rows:
        kind = row.get("kind")
        if not isinstance(kind, str) or kind not in LABELS:
            gaps.add("Unrecognised performance record.")
            continue
        if row.get("error"):
            if kind == "io" and row["error"] == "failed":
                gaps.add("Process disk I/O · Some readings were unavailable. An app may have exited.")
            else:
                gaps.add(LABELS[kind] + " · " + error_text(row["error"]))
            continue
        slot = 0 if kind in ("cpu", "cpu_alt", "ram") else row.get("slot")
        phase = row.get("round")
        if type(slot) is not int or slot < 0 or type(phase) is not int or phase not in (0, 1):
            gaps.add(LABELS[kind] + " · Invalid sample key.")
            continue
        group = pairs.setdefault((kind, slot), {})
        if phase in group:
            gaps.add(LABELS[kind] + " · Duplicate counter skipped.")
            group[phase] = None
        else:
            group[phase] = row
    for (kind, slot), group in sorted(pairs.items()):
        if group.get(0) and group.get(1):
            yield kind, slot, group[0], group[1]
        elif kind == "disk":
            gaps.add(f"Disk {slot} · Missing one sample.")


def interpret(data: Query, scan_time: datetime) -> Check:
    name = "Performance sample"
    if data.error:
        return Check(name, "No performance sample.", "Could not check",
                     gaps=["Performance · " + error_text(data.error)])
    gaps = set()
    overview, disks, cpu_top, memory_top, io_top = [], [], [], [], []
    summary = []
    for kind, slot, first, last in paired(data.rows, gaps):
        if kind == "cpu_alt" and overview:
            continue  # Sorted pairs put the primary CPU reading first.
        try:
            ticks = delta(first, last, "t")
            if ticks <= 0:
                raise ValueError
            seconds = ticks / TICKS
            duration = f"{seconds:.2f} s"
            if kind in ("cpu", "cpu_alt"):
                total = ticks
                if kind == "cpu_alt":
                    # Windows kernel time includes idle time across logical CPUs.
                    total = delta(first, last, "kernel") + delta(first, last, "user")
                    if not total:
                        raise ValueError
                    gaps.add("CPU · Using system CPU times because the primary pair was unavailable.")
                load = busy(first, last, total)
                summary.append(f"CPU {load:.1f}% over {duration}")
                overview.append(["CPU", f"{load:.1f}% busy", duration])
            elif kind == "ram":
                size = counter(first, "total")
                available = [counter(row, "free") for row in (first, last)]
                if not size or size != counter(last, "total") or max(available) > size:
                    raise ValueError
                used = size - sum(available) / 2
                summary.append(f"RAM {100 * used / size:.1f}%")
                overview.append(["RAM", f"{used / 2**30:.2f} of {size / 2**30:.2f} GiB used", duration])
            elif kind == "process":
                # One invalid CPU counter does not invalidate the memory readings.
                label = process_name(last)
                try:
                    working = (counter(first, "ram") + counter(last, "ram")) / (2 * MIB)
                    memory_top.append((working, [label, f"{working:,.1f}", duration]))
                except ValueError:
                    gaps.add("Process memory · Invalid working set skipped.")
                cores = counter(last, "cores")
                if not cores or cores != counter(first, "cores"):
                    raise ValueError
                usage = 100 * delta(first, last, "cpu") / (ticks * cores)
                if usage > 101:
                    raise ValueError
                cpu_top.append((usage, [label, f"{min(usage, 100):.2f}%", duration]))
            else:
                read = delta(first, last, "read") / (MIB * seconds)
                write = delta(first, last, "write") / (MIB * seconds)
                speeds = [f"{read:.3f}", f"{write:.3f}", f"{read + write:.3f}", duration]
                if kind == "io":
                    io_top.append((read + write, [process_name(last), *speeds]))
                else:
                    active = busy(first, last, ticks)
                    disks.append((active, [f"Disk {slot}", f"{active:.1f}%", *speeds]))
        except ValueError:
            gaps.add(LABELS[kind] + " · A counter was missing, reset or inconsistent.")
    if disks:
        active, row = max(disks)
        summary.append(f"Busiest physical disk · {row[0]} at {active:.1f}% active")
    for label, values in (("CPU", [r for r in overview if r[0] == "CPU"]),
                          ("RAM", [r for r in overview if r[0] == "RAM"]),
                          ("Physical disks", disks), ("Per-process CPU", cpu_top),
                          ("Per-process memory", memory_top), ("Per-process disk I/O", io_top)):
        if not values:
            gaps.add(label + " · No usable pair of readings.")
    tables = []
    rates = ["Read MiB/s", "Write MiB/s", "Total MiB/s", "Interval"]
    if overview:
        tables.append(Table("System load", ["Resource", "Measured", "Interval"], overview))
    if disks:
        tables.append(Table("Physical disk activity", ["Device", "Active", *rates],
                            [row for _, row in sorted(disks, reverse=True)]))
    for title, headers, entries in [
        ("CPU", ["CPU share", "Interval"], cpu_top),
        ("memory", ["Working set MiB", "Interval"], memory_top),
        ("disk I/O · Windows process counters", rates, io_top),
    ]:
        if entries:
            tables.append(Table("Top five by " + title, ["Process", *headers],
                                [row for _, row in sorted(entries, reverse=True)[:5]]))
    notes = [
        "Two snapshots separated by a 3 s pause. RAM and working sets average the endpoints. "
        "CPU share is relative to all logical processors. MiB/s means 1,048,576 bytes per second.",
        "Disk activity measures busy time, separate from free space. Windows process disk I/O "
        "is timed separately and may include cached, network or device I/O. Use the physical "
        "disk rows for actual storage traffic. Do not add the two sets of rates.",
        "Only processes present in both samples are ranked. Instances can share a name. "
        "The scanner contributes some load. A short spike is weak evidence. Repeat during "
        "a slowdown and compare with an idle scan before drawing conclusions.",
    ]
    coverage = "Partial" if gaps else "Complete"
    if not tables:
        coverage = "Could not check"
    return Check(name, " · ".join(summary) or ("Process readings only." if tables else "No usable sample."),
                 coverage, gaps=sorted(gaps), tables=tables, notes=notes)
