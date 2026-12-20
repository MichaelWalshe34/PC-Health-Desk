# PC Health Desk user and technical guide

**Version 5.3.0 · Windows 10/11 x64 target · Python 3.11+**

Start with [the offline case walkthrough](PC-Health-Desk-Showcase.html). A fictional laptop has recurring stop errors and a space warning. Follow the evidence, explain why a missing ping is inconclusive and see which finding clears on the next visit. Open [the full example report](PC-Health-Desk-DEMO.html) for the ranked findings and all 16 checks. Both pages use fictional data. They have no scripts, external fonts or web requests.

## Desktop app

Launch **PC-Health-Desk.exe** from Start or the portable folder. You can also run `PC-Health-Desk.exe --demo` for a self-contained fictional case. Use **Exit example** to return to your own session. The desktop and console editions use the same diagnostic code.

1. **Overview** shows a rolling minute of local CPU and memory samples. The Windows volume bar shows space used. The number above it shows space free. These live readings use Windows system times, physical memory status and volume capacity. History begins empty and pauses while minimised. The Performance sample in a scan is a separate measurement with its own timestamps.
2. **Run scan** starts a background worker. The progress bar advances as checks finish. **Stop scan** waits for the active check, discards the incomplete run and preserves the previous complete session. Navigating away does not cancel the scan.
3. **Diagnostics** displays the evidence for each check. **Findings** explains priority, confidence, alternative explanations, how to verify changes and which sources were unavailable. Wide tables scroll horizontally.
4. **Settings** includes live monitoring and animation controls. The motion preference initially follows Windows. All settings last for this session. External tests are disabled unless you enable the next-scan prompt and confirm the listed destinations. Choose No for local checks only, or Cancel to return without starting.
5. Set an existing local **Export folder** in Settings. The default is %LOCALAPPDATA%. **HTML** and **PDF** create standalone reports and offer to open them. **Save snapshot** on Overview stores a limited JSON record. These exports are manual. History has its own opt-in folder. A new completed scan replaces the previous in-memory scan. Close the app to discard unsaved results.
6. **Compare** two snapshots in chronological order, then optionally save a comparison report. The built-in sample pair uses only fictional values. Example mode disables personal file selection in Compare.

### Copy a ticket summary

Open **Compare** and select **Try sample pair**, compare two saved files, or compare two scans from **History**. Select **Copy ticket summary** and review the text before pasting it into an authorised ticket. Windows clipboard history or sync may retain a copy. The app sends nothing to a ticket service.

The sample shows 20 GiB and 42 GiB free. The space warning cleared. Both scans counted two stop errors in their respective time windows. Those counts alone cannot tell you whether any new crashes occurred. Check the event timestamps before closing the ticket.

### Live monitor

Use the time selector for the last 30 seconds, one minute or five minutes. Expand a chart to inspect it. **Pause charts** freezes the display and **Resume charts** returns to live readings. CPU and memory are percentages. Disk read and write rates are aggregate physical disk activity in MiB/s. The disk sampler runs while the monitor is in use. Missing counters can leave gaps. A gap cannot establish that the drive was idle. Charts are held in memory and do not start a diagnostic scan.

### Scan history

1. Open **History** and choose **Enable for this session**. If you already completed a scan, choose **Add last completed scan** to include it. Future completed scans save limited snapshots while enabled.
2. Select a trend and inspect a point. Compare two visits to see which warnings cleared, which persisted and which lost evidence. Open the example to explore eight fictional scans separately.
3. **Open folder** shows `%LOCALAPPDATA%\PC Health Desk\History`. Keep these files private. Each `.phd.json` file contains the scan time, check summaries and selected measurements. The app stores no machine identifier, so keep snapshots from different PCs separate. A snapshot cannot reconstruct the full PDF or HTML report.
4. Saving pauses at 100 snapshots. Move older files to a private local archive and select **Refresh**. **Turn off** stops future saves. Existing files survive closing the app and uninstalling. Enable history again in later sessions to continue.

### Appearance and release notifications

Choose the light or dark theme and adjust animation in **Settings**. The moving hardware drawings are illustrations. Use the evidence tables for actual readings.

Notifications start off. **Check once** requests the latest release after confirmation. **Notify this session** checks immediately and every six hours until you stop notifications or quit. This contacts `api.github.com` over HTTPS for this project's public release metadata. GitHub can see the connection address. The request contains no scan, history or report data. You decide whether to visit the release and install it. This permission is separate from the diagnostic connectivity prompt.

### Command-line use

Use a normal Windows account. Open the installed application folder or extract the portable ZIP. Use **PC-Health-Desk-CLI.exe** for automation. Double-click it to scan offline and save to the Windows Desktop. A standalone console waits for Enter before closing. Argument runs and redirected streams skip this final pause. You can also open PowerShell in the folder containing the EXE and use the following commands.

~~~powershell
$OutputDir = Join-Path $env:LOCALAPPDATA 'PC-Health-Desk\Reports'
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
.\PC-Health-Desk-CLI.exe --output-dir "$OutputDir"
~~~

**For privacy, use the explicit local folder above if your Desktop syncs to the cloud.** A sync client can copy a local report independently of this application. The app warns on common sync folder names. Detection is best effort. Review any report before sharing. Model names, hardware combinations and timestamps may be identifying. Share the labelled demo for an interview.

Each run prints its summary first, then saves a new UTF-8 file such as **PC-Health-Desk_2026-12-12_22-00-00.html**. A suffix prevents collisions. The saved location uses a relative path, a Windows folder abbreviation or the supplied $OutputDir plus the exact filename to keep personal directories out of the console. Paste an expression like %USERPROFILE%\Desktop into Explorer or use the folder you supplied.

The Desktop comes from the Windows Known Folder API with verification disabled. UNC, mapped, ambiguous, offline and redirected link paths are refused before following them. Local Desktop redirection to an ordinary directory is supported. Some safe mounts, substituted drives and cloud placeholders are conservatively refused too. Use an existing, writable local directory without parent traversal or junctions. The scanner never creates that directory.

## Console options

### Check external connectivity once

Only use this command when you want to make external requests. Set up $OutputDir above first.

~~~powershell
.\PC-Health-Desk-CLI.exe --connectivity --output-dir "$OutputDir"
~~~

The prompt lists **www.microsoft.com**, **www.cloudflare.com** and **www.google.com**. Type **YES** to approve one round. Enter, any other answer or end of input keeps the scan offline. The resolver can see the requested names and destinations may see your public IP. No diagnostic results are transmitted. Permission is never saved. Section 16 explains the measurements.

### Compare the included fictional scans

Run this from the extracted portable folder. Comparison reads only the two selected local snapshots. It requires no scan or network permission. Add `--output-dir "$OutputDir"` to save an HTML copy of the comparison.

~~~powershell
.\PC-Health-Desk-CLI.exe --compare .\examples\DEMO-before.phd.json .\examples\DEMO-after.phd.json
~~~

### Follow up on your own PC

Each ordinary scan saves an HTML report. A separate **.phd.json** snapshot requires both `--save-snapshot` and an explicit local folder. Choose a private folder outside sync. Common sync paths, links and remote locations are refused. Keep the generated filenames.

~~~powershell
# Run once now, then repeat at the follow-up visit on the same PC.
.\PC-Health-Desk-CLI.exe --save-snapshot --output-dir "$OutputDir"

# After two scans, check the filenames and compare the latest pair.
$Pair = @(Get-ChildItem -LiteralPath $OutputDir -Filter 'PC-Health-Desk_*.phd.json' -File |
    Sort-Object Name | Select-Object -Last 2)
$Pair.Name
if ($Pair.Count -eq 2) {
    .\PC-Health-Desk-CLI.exe --compare $Pair[0].FullName $Pair[1].FullName --output-dir "$OutputDir"
}
~~~

Snapshots contain a format tag, demo flag, UTC time, fixed check names, coverage, severity, finding counts and selected integers where available. These cover Windows free MiB and space rule, bugchecks, unclean restarts, missing drivers, disabled devices or drivers, restart flags and startup registrations. No machine identity, application names, paths, network addresses or raw evidence are stored. Use the same PC and pass the older file first. Demo and real files cannot be mixed. The files are plain text and can be altered, so keep them private.

**Read the comparison by check.** A persistent warning can have a different cause on the second visit. Resolution applies to a specific measured condition, such as the Windows volume returning above its thresholds or both restart markers clearing. Other findings can disappear as history expires. Lost coverage leaves recovery unconfirmed. Free-space changes below 512 MiB are hidden unless the rule changes. Review the full reports for individual devices and compare symptoms separately.

## Clean source setup and tests

Start in a clean local directory containing the **PC-Health-Desk-source.zip** release asset. For a Git checkout, open PowerShell in the repository root and skip the first two commands. Use PowerShell and a 64-bit Python installation with the Python launcher. The commands use Python 3.13, the build version. No activation or execution-policy change is needed.

~~~powershell
Expand-Archive -LiteralPath .\PC-Health-Desk-source.zip -DestinationPath .
Set-Location .\pc-health-desk
py -3.13 -m venv .venv
$Python = '.\.venv\Scripts\python.exe'
& $Python -m pip --disable-pip-version-check install --no-index -r .\requirements.txt
& $Python -m unittest discover -s tests -v
& $Python -m tests.demo
$OutputDir = Join-Path $PWD 'test-reports'
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
& $Python .\main.py --output-dir "$OutputDir"
~~~

The tests use injected data. The last command runs a **real** local scan. Omit the output argument only for a normal Desktop run. The demo generator replaces the two labelled HTML examples and two example snapshots. For the optional commands above, replace the EXE invocation with `& $Python .\main.py` when using source.

### Rebuild both executables

Continue in the extracted source folder. The CLI and core tests have no package dependencies. For the GUI and all tests, install from requirements-gui.txt and rerun the suite. For an offline rebuild, place approved Windows x64 wheels matching **requirements-dev.txt** and **requirements-gui.txt** in a local **wheelhouse** folder. Build dependencies are separate from the source archive.

~~~powershell
$Python = '.\.venv\Scripts\python.exe'
& $Python -m pip --disable-pip-version-check install --no-index --find-links .\wheelhouse -r .\requirements-dev.txt -r .\requirements-gui.txt
& $Python -m pip --disable-pip-version-check check
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PWD 'build\cache'
& $Python -m unittest discover -s tests -v
& $Python -m PyInstaller --onefile --windowed --noupx --icon desktop\brand.ico --name PC-Health-Desk --add-data "tests/fixtures:tests/fixtures" --add-data "licenses:licenses" gui.py
& $Python -m PyInstaller --onefile --console --noupx --icon desktop\brand.ico --name PC-Health-Desk-CLI main.py
& .\dist\PC-Health-Desk.exe --demo
& .\dist\PC-Health-Desk-CLI.exe --output-dir .\test-reports
~~~

If you choose to obtain build tools online on a separate build machine, this optional preparation command contacts the configured Python package index and its file hosts. Run it in the extracted project with the virtual environment set up, then copy the wheelhouse locally. The scanner never runs pip.

~~~powershell
& .\.venv\Scripts\python.exe -m pip --disable-pip-version-check download --only-binary=:all: --dest .\wheelhouse -r .\requirements-dev.txt -r .\requirements-gui.txt
~~~

The executable uses the caller's privileges. No administrator manifest or elevation request is added. The one-file bootloader extracts its bundled runtime temporarily. For the CLI, exit 0 means the requested scan or comparison finished, including any warnings or skipped checks. Exit 1 means saving failed. Exit 2 means an unsupported runtime, invalid input or invalid command line.

### Build the installer

Use the setup instructions above to build both executables in `dist` first. The installer needs the Unicode NSIS 3 compiler with the Modern UI 2 headers. Version 3.04 was used for this release. With `makensis.exe` on PATH, run from the project root.

~~~powershell
& makensis.exe .\installer\setup.nsi
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed' }
Get-FileHash .\dist\PC-Health-Desk-Setup-5.3.0-x64.exe -Algorithm SHA256
~~~

The installer packages the desktop app, CLI, licence notices, README, this guide, the example images, two HTML examples and their two fictional snapshots. A standard installation uses the current account's local Programs folder, Start menu and Installed apps entry. No scan runs during setup. To update the same installation, close the scanner before running setup. Uninstallation removes only the installed files and shortcuts. Reports are retained.

For release testing, use a fresh, nondefault directory with the NSIS `/D=` switch as the last argument. This stages the payload without Start menu or uninstall registration. The following commands avoid live diagnostics and run only the included comparison.

~~~powershell
$Stage = Join-Path $PWD ("build\test-" + [guid]::NewGuid())
$Setup = '.\dist\PC-Health-Desk-Setup-5.3.0-x64.exe'
$Process = Start-Process -FilePath $Setup -ArgumentList "/S /D=$Stage" -PassThru -Wait -WindowStyle Hidden
if ($Process.ExitCode -ne 0) { throw 'Staging failed' }
& "$Stage\PC-Health-Desk-CLI.exe" --compare "$Stage\examples\DEMO-before.phd.json" "$Stage\examples\DEMO-after.phd.json"
Start-Process -FilePath "$Stage\Uninstall.exe" -ArgumentList '/S' -Wait -WindowStyle Hidden
~~~

For release verification, download `SHA256SUMS.txt` beside the installer. Run the same Get-FileHash command with the downloaded file path and compare all 64 hexadecimal characters against the matching filename. A checksum can identify a corrupt download. The release does not include an Authenticode signature.

## Read the report in one minute

1. **Most likely issues** ranks Problems before Warnings. Ties use higher confidence, then more occurrences, then newer evidence. Start with the first card. Confidence describes the stated interpretation. High confidence that space is low says nothing about which files caused it.
2. **What to do first** lists low-risk actions. Follow the verification line to compare a later scan. If symptoms recur or data is at risk, get support before making changes.
3. **Skipped or missing evidence** explains blind spots. Complete covers the intended readable sources. Partial means some evidence was usable. Could not check means no usable result. Not applicable means no eligible target. Only evaluated evidence receives a severity. An OK on a partial check only applies to the readable portion.
4. **What Windows reported** links to all 16 evidence sections. Select a name to jump to the readings. Labels such as **History only**, **Queue unknown** and **Verify provider** mean a current judgement is unavailable. Compare event timestamps between runs because older events eventually leave the window. An empty findings list cannot certify the whole PC.

## What the 16 checks read

### 1. System information

Built-in Windows PowerShell returns selected fields from Win32_OperatingSystem, Win32_Processor, Win32_VideoController, Win32_ComputerSystem and Win32_BaseBoard. A read-only registry lookup supplies DisplayVersion or, on older builds, ReleaseId. Each source has its own error handling. The CIM operations request a four-second timeout. The shared process timeout is 25 seconds per invocation. If that whole process times out, the inventory is unavailable and other checks continue.

Windows may reserve some physical RAM. Fast Startup can reload an earlier kernel session, so uptime can exceed the time since the last power-on. Blank or generic motherboard strings are missing evidence. Specifications alone cannot establish performance.

### 2. Disk space

Win32_Volume selects fixed local volumes. MSFT_Partition provides role and mount information. Windows matches volume identities in memory and returns no unique IDs. One mount is shown per eligible volume. The boot volume containing Windows is labelled. Folder-only mounts show a parent drive and number to hide personal paths. Unmounted volumes are skipped. If partition metadata is unavailable, lettered volumes can still be measured with reduced coverage. Recovery and reserved partitions are excluded when positively identified. Size alone never establishes a partition role.

One GiB is 1,073,741,824 bytes. The project checks exact byte counts in the following order. Values on the boundary do not satisfy a strict “below” test. Display rounding can hide small differences.

| Severity | Free space rule |
| --- | --- |
| Problem | Below both 5% and 20 GiB, or below 2 GiB |
| Warning | Below both 15% and 50 GiB, or below 10 GiB |
| OK | Neither rule matches |

These are starter heuristics. Space pressure can interfere with updates and saves. It cannot identify a failing physical device. This check does not inspect file contents, device health or SMART.

### 3. Crash and shutdown history

One UTC scan time anchors both inclusive 30-day searches. EventLogReader filters the local System log by time, provider and ID. Windows Minidump directory enumeration is a separate call, filtering modification times before returning metadata. Times are displayed with local offsets.

- **Microsoft-Windows-Kernel-Power 41** records an unclean restart. Even several such events cannot tell you whether someone forced a reset, power failed or Windows crashed.
- **Microsoft-Windows-WER-SystemErrorReporting 1001** requires a nonzero hexadecimal stop code at the start of the named param1 field for verification. Unrelated providers are rejected. Missing or unexpected codes remain unknown and reduce coverage. Two or more verified records in 30 days produce a Problem. One produces a Warning.
- **Minidumps** show only the safe numeric filename or a redacted alias, modification time and size. Missing, empty, denied and failed directories have different results. Links are skipped. A modified file alone cannot identify a driver.
- One ranked stability finding uses verified bugchecks first, then restart evidence, dump activity or an unverified error report. Counts stay separate because the same incident can leave several traces. There is no time-based pairing or combined crash total. The timeline shows the latest eight entries. The log reader keeps up to 500 matches and checks the oldest retained timestamp. Known truncation or limited retention is flagged. Cleared history and disabled dump creation can hide past incidents.

### 4. Performance sample

Run the scan during the slowdown you want to investigate. Keep your usual applications open. For a reference point, repeat after returning to an idle desktop. A single busy interval is weak evidence. The scanner itself uses resources and does not generate alarms from a short spike.

Two local snapshots include a **three-second pause**. Each rate uses the measured interval printed beside it. Raw Windows counters with “per second” names are cumulative until two samples are compared.

| Reading | Calculation and limit |
| --- | --- |
| System CPU | One minus the idle-time fraction from the aggregate Windows processor counter. If that pair fails, Windows system CPU times supply a separate fallback pair. Its denominator is the change in kernel time plus user time across processors. |
| RAM | Physical memory minus available memory, averaged across both endpoints. |
| Physical disk activity | Each disk's non-idle fraction and read/write byte changes divided by elapsed seconds. High activity can occur with plenty of free space. |
| Five highest CPU shares | Process CPU time change divided by elapsed time and logical processor count. One saturated core on an eight-core system contributes about 12.5%. |
| Five largest working sets | Mean resident memory at the two endpoints in MiB. Shared pages may appear in more than one working set. |
| Five highest Windows process disk I/O rates | ProcessDiagnosticInfo.DiskUsage byte changes in MiB/s, ranked by combined reads and writes. These can include cached, network and device transfers. For physical device traffic use the per-disk table. |

Process disk reports are slower to read. They bracket the central sample, with an individual clock for each process and a 6.5-second enumeration budget per pass. Their intervals can therefore be longer. The application reads local counters only and sends no traffic to measure them. One MiB is 1,048,576 bytes.

PowerShell pairs each process by its ID and start time, passing only a temporary slot number and the necessary counters and names into Python. Apps starting or exiting during the sample are excluded from paired rankings. Duplicate endpoints, negative changes, denied reads and invalid denominators cannot generate large false rates. A small idle timing overrun up to 5% is clamped to zero activity. Larger discrepancies are excluded. Rankings show up to five readable instances. **Process names can reveal what you were running.** Review the report before sharing. Command lines, window titles and personal file contents are never queried.

**Example from the demo.** In performance.py, delta subtracts the first counter from the second. The example disk read 24 MiB more over three seconds. Dividing the change by 3 gives 8 MiB/s. Another 6 MiB written over the same interval gives 2 MiB/s. The physical disk table shows 10 MiB/s total and independently reports 18% active time.

### 5. Physical disk health

Windows disk numbers identify devices seen by the storage stack. One disk may contain several volumes. A volume letter alone cannot identify a failing device.

- MSFT_Disk supplies the bus, size and generic Windows health. The app asks Get-StorageReliabilityCounter for power-on hours, wear and uncorrected read/write counts for that specific disk.
- A uniquely matched active driver instance can expose a failure prediction. For ATA/SATA the app checks the 512-byte SMART block checksum and shows selected normalized values by attribute ID. These use vendor-specific scales. The report omits proprietary raw bytes, serial numbers and device paths. It never starts a self-test.
- An unhealthy Windows status or explicit driver failure prediction triggers a Problem. A warning status or nonzero uncorrected errors triggers a Warning. Errors can be historical. Check backup availability before further investigation.
- USB bridges, virtual devices and RAID controllers can hide the backing disks. NVMe uses a different health log. This version uses exposed Windows counters and does not request a direct NVMe protocol log. Generic Healthy with unavailable SMART remains partial evidence. An authorised administrator retry may help with access denial. It cannot create a missing driver interface.

### 6. Temperatures and fans

Windows thermal-zone counters supply kelvin or tenths of kelvin. If unavailable the scanner checks active ACPI thermal zones. It converts the readings to degrees Celsius. A zone identifies a firmware-defined area and cannot establish CPU temperature. If an already-running LibreHardwareMonitor or OpenHardwareMonitor publishes local sensor readings, the app accepts labelled temperature and measured RPM values from those namespaces. It never starts a monitor or installs a driver.

A desired fan speed does not prove rotation. Zero RPM may be normal at idle. Sanity checks exclude impossible ranges and common sentinel values. No universal temperature alarm is inferred. Compare repeated readings with the device's specifications and observed symptoms. Missing telemetry is a coverage gap.

### 7. Battery

The scanner checks the computer type and Win32_Battery inventory first. A desktop or server with an empty successful inventory is **Not applicable**. Missing laptop telemetry is **Could not check**. Detailed design, full-charge and cycle data are joined per pack by temporary matches of instance and tag, never by row position. Win32_Battery can provide a capacity fallback when detailed rows are absent.

Design and full-charge capacity use milliwatt-hours (mWh). Wear is 100 × (design − full charge) / design. The demo's 60,000 mWh design and 55,200 mWh full charge give 8% estimated wear. Relative or uncertain units, missing or zero capacities, and full charge above design suppress the estimate. A zero cycle count can mean unsupported. The **20% wear** review point is a configurable project heuristic in battery.py. Compare real runtime under similar loads before considering service. Full-charge capacity differs from today's remaining charge.

### 8. Windows event history

The System and Application logs are searched separately for Critical and Error records from the same inclusive 30-day UTC window as crash history. Each query reads up to the newest 10,000 matches. Any known truncation or short retention appears in the gaps. A failed query cannot supply a zero count.

Each group has a log, provider, event ID, count, latest local timestamp and a reconstructed example. The sample includes the level and available numeric error, task and version fields. Raw messages, event XML and arbitrary payloads stay out of the report. Provider labels that fail validation are masked.

The table sorts by frequency, then latest time. The same event type can be logged many times during one incident. The project flags repeated **Critical** records within one group only when they span at least 24 hours. Compare the times against symptoms before treating a recurring record as the cause. System Kernel-Power 41 and System WER 1001 are shown as references outside the new totals. Their original crash assessment owns the alert.

**Walk through the demo.** The two fictional Application errors have the same provider and ID 123. In event_history.py, collect_groups stores each under the same key. The interpreter counts two records and uses the newer code 0x80070002 as the example. A System event with ID 123 would get a separate row. The three overlapping crash records in the demo stay in the reference table and trigger no second crash finding.

### 9. Device Manager

The scanner requests only presence, device class and ConfigManagerErrorCode from Win32_PnPEntity. It groups present devices by category and code. Personal device names, serial numbers and instance IDs are omitted.

| Example code | Interpretation |
| --- | --- |
| 0 | Windows did not report a problem code on this device. |
| 22 | Disabled in Windows. This may be intentional. |
| 28 | Windows reports that a driver is missing. |
| 10, 31 or 43 | A start, loading or device problem needs review. The code alone cannot identify the cause. |

In Device Manager, check the category and the General tab for the matching code. A category can contain multiple devices. Do not infer a driver update from age. This version does not contact a driver catalogue, claim an update is available or install drivers.

### 10. Windows Update and restart

The most recent retained WindowsUpdateClient Operational event 25 or 26 supplies the search outcome, when available. The most recent matching System event 17 or 18 can show a prior ready-to-install state. A search can cover only one service, and software may have changed since then. The scanner marks results older than seven days stale. A recent result of zero cannot establish the machine is up to date. The **current pending count remains unverified**, so local update evidence is at most Partial.

The scanner checks for the Windows Update RebootRequired and Component Based Servicing RebootPending registry keys using read-only handles. One or both markers produce a single restart Warning. A marker may linger and some installers use other mechanisms. Check Windows Update for its current notice. If Windows requests a restart, save work and plan a normal restart when permitted. Compare the markers on the next run. The scanner never searches for updates, initiates a restart or changes the registry.

### 11. Defender protection

The local Defender CIM status gives the running mode, antivirus and real-time flags, signature time or age and an outdated flag. The tool also counts other antivirus registrations in Security Center without exporting product names. Registrations can be old, duplicated or localised. Confirm the active provider in Windows Security.

In Normal mode without a known alternative registration, off flags, an explicit outdated flag or signature age of at least seven days trigger a grouped Warning. The age threshold is a project review rule. Passive mode or another provider can explain Defender's state. In those cases the report asks for provider verification instead of declaring the computer unprotected. No scan, update or security setting change is performed.

### 12. System integrity history

The scanner reads the latest retained Microsoft-Windows-Servicing Setup result (1014 or 1015) and a newer start (1013), if present. It compares recorded found and repaired counts without summing overlapping summaries. More detected than repaired triggers one low-confidence historical Warning. A detection-only operation or later maintenance can explain it.

The scanner also samples the final 8 MiB of the active Windows CBS log for a narrow list of dated SFC markers. It rejects redirected paths. Only marker categories, counts and times are returned. CBS timestamps are interpreted as local Windows time. Rotation, other languages or formats, incomplete operations and inaccessible data can limit history. Several markers may belong to one operation. No marker alone proves a complete scan. A previous successful scan cannot confirm current integrity.

**Optional separate guidance.** If symptoms warrant it, request a guided integrity review separately. Confirm the problem and backup status first. SFC verification examines protected files. SFC repair can replace them using local copies. DISM health checks examine the Windows component store. A DISM repair can change that store and may download repair content from Windows Update unless a suitable local source is used. These operations generally require an administrator console. Agree on the specific operation, its consequences and network choice, then obtain explicit approval before any repair. PC Health Desk executes none of these commands. Approval for a development phase never authorises repair.

### 13. Windows services

The selected core services are Remote Procedure Call, DCOM Server Process Launcher, Windows Event Log, Windows Management Instrumentation, Task Scheduler and Cryptographic Services. The table shows startup mode, current state, exit code and the assessment. The scanner checks trigger configuration by reading metadata only. It never requests accounts or executable paths.

Stopped automatic core services with no triggers are reviewed after five minutes of kernel uptime, or ten minutes for delayed starts. These are project grace periods. A stopped disabled core service warrants policy review. A manual or triggered service can wait for work. Background Intelligent Transfer Service and Windows Update may stop between requests. Printing, search and wireless features are optional. A prior exit code on its own does not identify a current fault. If startup timing or trigger information is unavailable, the report identifies that gap.

### 14. Startup entries

The scanner reads Run and RunOnce value names for the current user and machine, including the 32-bit machine view. It also lists filenames from the local user and shared Startup folders. It skips unsafe folder paths and masks sensitive or command-like names. It never reads the registered commands, opens the files or resolves shortcut targets. Registrations may be disabled, duplicated or temporary. Scheduled tasks and packaged app registrations are outside this inventory.

The separate timing table uses up to 50 recent Diagnostics-Performance event 101 records over 30 days. **Heavy** means at least 1,000 ms of measured degradation in one recorded launch. The threshold is a project rule. Windows logs selected delays, so the table cannot establish typical launch time or Task Manager's rating. A historical executable name cannot reliably identify a current registration. Without valid measurements the impact is **Could not check**. An authorised administrator may have access to a restricted log.

### 15. Local adapters

MSFT_NetAdapter supplies visible adapters and their administrative, operational and media states. Each receives a temporary category and number. For connected Wi-Fi the scanner requests Windows Runtime signal bars only for a uniquely matched existing connection. No Wi-Fi scan is started. Names, interface identifiers and addresses stay out of the report. Signal bars range from 0 to 5 and cannot predict throughput. A disconnected spare adapter is often normal.

### 16. External connectivity

Skipped by default. After permission each listed host gets one lookup through the configured resolver, which may have a cached answer. The scanner waits up to 2.5 seconds. A late answer cannot trigger a connection. Without a usable public IPv4 address it skips HTTPS and ping for that host.

For each successful lookup, the scanner uses one address for both tests. A direct HTTPS HEAD request to / on port 443 checks the certificate and hostname, with a three-second budget through the HTTP status line. It sends no cookies or credentials and follows no redirects. A 302 or 403 still confirms an authenticated server response. One Windows ICMP echo has a one-second timeout. Filtered or rate-limited echoes can explain a missing ping even when HTTPS succeeds.

Only failure across all three DNS or HTTPS paths raises a low-confidence connectivity warning. A required proxy, IPv6-only network, site policy or temporary problem can affect the result. Compare with ordinary browsing. A single sample cannot establish sustained latency, bandwidth or a general outage.

## Project map

~~~text
pc-health-desk/
  gui.py                     Desktop entry point and example mode
  desktop/                   Qt desktop components
    hardware.py              Animated diagnostic illustrations
    live.py                  Resource charts and Windows disk counters
    history.py               Local snapshots, timeline and trends
    pdf_report.py            Paginated PDF export
    releases.py              Optional GitHub release checks
    __init__.py              Package marker
    graphics.py              Icons, circuit illustration, transitions and charts
    brand.ico                Windows application icon
    monitor.py               Local live measurements
    widgets.py               Shared layouts, text and colours
    window.py                Navigation, background scans, evidence and exports
  licenses/                  Third-party notices and licence texts
  requirements-gui.txt       Qt desktop dependencies
  docs/desktop.png           Example scan overview
  docs/evidence.png          Example findings and actions
  main.py                    CLI, shared clock, isolation, exit codes and console pause
  results.py                 Check, Finding, Table, ranking, local time and redaction
  windows_data.py            Fixed PowerShell wrapper, JSON validation and error codes
  destination.py             Windows Desktop, local path checks and exclusive file creation
  snapshots.py               Limited schema, validation and comparison rules
  report.py                  Terminal and HTML from the same Check objects
  checks/
    __init__.py              Package marker
    system_info.py           Inventory and missing firmware details
    disk_space.py            Volume discovery, thresholds and free-space goals
    crash_events.py          Log and dump queries, timeline and grouped finding
    performance.py           Paired counters, throughput and process rankings
    physical_disks.py        Driver predictions, SMART and reliability counters
    sensors.py               Thermal zones and identified fan or temperature sensors
    battery.py               Per-pack capacity validation, wear and cycles
    event_history.py         System and Application groups with crash references
    devices.py               Present-device categories and problem codes
    updates.py               Local update history and two restart markers
    defender.py              Protection status, registrations and signature age
    integrity.py             Existing Setup and CBS evidence only
    services.py              Selected startup rules and observed service states
    startup.py               Run and Startup names and measured event 101 delays
    adapters.py              Local link states and existing Wi-Fi signal bars
    connectivity.py          Permission-gated DNS, HTTPS and echo measurements
  tests/
    __init__.py              Test package marker
    demo.py                  Builds the report, case walkthrough and snapshot pair
    showcase.py              Renders the fictional case and counts test cases
    showcase.html            Offline case template and styles
    fixtures/
      system.json            Fictional inventory with two adapters
      disks.json             Fictional Windows and data volumes
      crashes.json           Fictional overlapping records
      performance.json       Synthetic counter pairs for six applications
      physical_disks.json    Example ATA readings and limited USB coverage
      sensors.json           Example thermal zone, package sensor and fan
      battery.json           Fictional portable PC with one battery
      event_history.json     Simulated errors and references to crashes.json
      devices.json           Present devices including one disabled example
      updates.json           Previous search and restart flags
      defender.json          Simulated protection status and signature time
      integrity.json         Historical component-store and SFC markers
      services.json          Core and on-demand service examples
      startup.json           Registrations and a measured startup delay
      adapters.json          Wi-Fi and Ethernet examples
      connectivity.json      Simulated DNS, HTTPS and ICMP outcomes
    test_checks.py           System inventory and missing sources
    test_disks.py            Threshold boundaries, exclusions and coverage
    test_crashes.py          UTC window, providers, recurrence and missing evidence
    test_report.py           Ranking, privacy, rendering, transport and file safety
    test_performance.py      Rate calculations, exited apps and reset counters
    test_physical_disks.py   Status, SMART, invalid readings and device warnings
    test_sensors.py          Unit conversions, measured speeds and missing sources
    test_battery.py          Multiple packs, missing units and wear thresholds
    test_event_history.py    Grouping, retention, privacy and crash overlap
    test_devices.py          Codes, disabled states and ambiguous devices
    test_updates.py          Missing or stale history and restart grouping
    test_defender.py         Passive mode, provider uncertainty and age thresholds
    test_integrity.py        Prior results, absent evidence and bounded log history
    test_services.py         Trigger conditions, optional services and startup timing
    test_startup.py          Masking, denied access and measured delay rules
    test_adapters.py         Link state and signal uncertainty
    test_connectivity.py     Offline substitutes for DNS, TLS, HTTP and ping
    test_desktop.py          UI interaction, consent, stop and export tests
    test_snapshots.py        Consent, file safety, validation and follow-up
  examples/
    DEMO-before.phd.json     Fictional first visit
    DEMO-after.phd.json      Fictional second visit
  PC-Health-Desk-Showcase.html   Offline interview walkthrough
  PC-Health-Desk-DEMO.html   Standalone synthetic example
  requirements.txt           Empty runtime dependency set
  requirements-dev.txt       Pinned packaging tools
  .gitignore                 Excludes local reports, environments and builds
  README.md                  Installation, quick start and privacy
  GUIDE.md                   Data sources, build steps and troubleshooting
  docs/walkthrough.png       Fictional case preview
  installer/setup.nsi        Per-user installation and uninstallation
~~~

## Explain it in an interview

“I capture one time for the scan. I ask Windows for only the fields I need. Python validates the JSON and separates findings from missing evidence. I can test the same interpretation functions with synthetic data. Both reports use the same results, so a failed log query cannot silently become a clean history.”

The standard library handles JSON, timestamps, subprocess timeouts, escaping and Windows API calls. Built-in CIM exposes the required Windows inventory and volume properties. This scope needs neither psutil nor the Python wmi wrapper. Removing those runtime dependencies keeps the application easier to inspect and run offline.

**Walk through classify in checks/disk_space.py.** In the demo, total is 200 GiB and free is 20 GiB. Python receives integers in bytes. The test free × 100 < percent × total compares free percentage without rounding. At 10% free, neither Problem rule matches. Both 10% < 15% and 20 GiB < 50 GiB hold, so the function returns Warning and its reason. The interpreter attaches evidence and actions to a Finding. The renderer escapes that text and prints it next to the verification target of 30 GiB.

**Change one threshold.** The WARNING tuple contains percent, combined GiB limit and independent GiB floor. Changing (15, 50, 10) to (15, 50, 12) flags an 11 GiB remainder on a 40 GiB volume. The test named test_adjust_thresholds demonstrates this with a temporary override. For a permanent change, update the boundary expectations and this table, rerun tests and regenerate the demo and EXE.

**Extend later.** Define the smallest read-only input, write synthetic normal, failed and partial examples, then write a pure interpret function returning a Check. Add a run function using the common scan time. Register it in main.CHECKS, add the name and any approved numeric fields to snapshots.FIELDS, and version the schema when changing stored data. Revise the scope text and demo, then repeat the source and packaged tests. Keep rankings and HTML in the shared modules.

## Troubleshooting and permissions

- **Access denied.** Read the named gap. Policies can restrict event history, dump metadata or CIM. Keep the other results. An authorised administrator retry may help with permissions. Elevation cannot create absent evidence or unsupported telemetry. No step automatically requests it.
- **No report file.** Keep the terminal summary. Retry with the explicit local output command above. For source, run the same command with the virtual environment's Python and main.py. Check folder access, available space and cloud redirection.
- **Timeout or malformed data.** Retry when idle. If it persists, give support the affected source and Windows version. Do not disable security controls. The process timeout is per call, with 18 PowerShell calls in a full scan.
- **Launch closes or is blocked.** Run from PowerShell to keep the messages visible. The local EXE is unsigned. If policy blocks it, use the reviewed Python source where permitted or ask IT.
- **No integrity history.** See section 12 for limits and separate guidance. Missing evidence alone does not justify a repair.

## Verification for this build

### Automated coverage

The Windows 11 x64 test host passed all **220 tests** with Python 3.13.2 and PySide6 Essentials 6.9.3. Without the desktop packages, 38 Qt tests are skipped. Counts below describe test cases. They do not estimate the proportion of all possible Windows configurations covered.

| Area | Cases | Examples |
| --- | ---: | --- |
| Inventory, space and crash history | 29 | Missing fields, exact byte thresholds, overlapping evidence |
| Performance, physical disks, sensors and batteries | 40 | Counter resets, malformed SMART values, units, unavailable telemetry |
| Event history, devices, updates, Defender, integrity and services | 51 | Grouping, restart flags, stale evidence, optional services |
| Startup and adapters | 19 | Private labels, missing timings, delay boundary, uncertain links and signal |
| External connectivity | 11 | Mocked resolver, TLS, HTTP, ICMP, deadlines and refusal paths |
| Snapshots and CLI | 16 | Ticket summaries, consent, input validation, local paths, comparison and loss of evidence |
| Desktop and progress | 11 | Clipboard feedback, compact navigation, animation, cancellation, local exports and consent |
| Live charts, history, PDFs, themes and release checks | 29 | Counter gaps, opt-in behaviour, limits, pagination, consent and version parsing |
| Shared reporting and transport | 14 | Redaction, HTML escaping, ranking, failures and unique output |

### Previous v5.2 live and packaged checks

- **Ordinary account.** Offline Python and packaged scans agreed on ranked findings, stable evidence and table headings. Both produced all 16 sections and five rows in each process ranking. Dynamic readings can change between samples. Ordinary scans skipped the external check and saved no snapshot.
- **Executable.** The GUI and CLI are separate one-file x64 builds. Each uses the asInvoker manifest. The local packaging environment passed its dependency check. Comparison of the fictional pair worked in Python and the EXE.
- **Installer.** Staged, reinstalled and uninstalled in an isolated local folder. Checked installed file contents and used the fictional comparison. An unrelated file survived removal. See [Clean Windows installation](https://github.com/MichaelWalshe34/PC-Health-Desk/actions/workflows/windows-install.yml) for separate release checks of the default install location, shortcuts, uninstall registration and file preservation on Windows Server. The workflow uses silent setup. The interactive wizard is unverified.
- **Visual review.** Inspected both themes, live charts, scan history, the dashboard, example results, settings, comparison views and the eight-page example PDF. The browser walkthrough was also reviewed in Edge. All examples in the repository are fictional.
- **Limits.** Wi-Fi bars, measured startup delays, battery telemetry, SMART attributes, fan speeds, verified bugchecks and recent minidumps were exercised with synthetic inputs. Hardware support and permissions vary. Windows 10, Explorer double-click behaviour and paper printing were not exercised live. The application, CLI and installer are unsigned.
