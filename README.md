# PC Health Desk

A Windows desktop app for help desk triage. Watch CPU, memory and disk activity, run 16 read-only checks, then follow the evidence behind each finding. Save a PDF or standalone HTML report or compare two local snapshots when you need a follow-up.

**[Download the Windows x64 installer](https://github.com/MichaelWalshe34/PC-Health-Desk/releases/download/v5.2.0/PC-Health-Desk-Setup-5.2.0-x64.exe)** · [Portable ZIP](https://github.com/MichaelWalshe34/PC-Health-Desk/releases/latest/download/PC-Health-Desk-Portable.zip) · [Release notes and checksums](https://github.com/MichaelWalshe34/PC-Health-Desk/releases/latest) · [Full guide](GUIDE.md)

![Desktop dashboard with a fictional Windows scan, two findings and example readings](docs/desktop.png)

## Explore the desktop

- **Overview** shows live CPU and memory history, Windows drive space and scan progress. You can stop after the current check. The previous complete scan stays available.
- **Live monitor** plots CPU load, RAM use and disk reads and writes. Pause the charts, expand a trace or switch between 30 seconds, one minute and five minutes.
- **History** saves a limited snapshot after each completed scan when enabled. Explore eight trends and compare two visits. Try the fictional timeline before saving anything.
- **Diagnostics** groups all checks by topic. Select a check to see its sources, units, tables and coverage gaps.
- **Findings** ranks issues and explains alternatives, confidence, next steps and how to verify an improvement.
- **Compare** reads two local snapshots. Try the built-in fictional pair to see one warning clear while the restart investigation stays open.
- **Settings** controls light and dark themes, motion, live monitoring, the export folder and separate prompts for connectivity tests and GitHub updates.

![Live monitor with fictional CPU, memory and disk activity](docs/monitor.png)

[See scan history in light mode](docs/history.png) · [Inspect crash evidence](docs/evidence.png) · [Download the fictional PDF](https://github.com/MichaelWalshe34/PC-Health-Desk/releases/download/v5.2.0/PC-Health-Desk-DEMO.pdf)

## Try the example first

Choose **Try example** inside the app, open **Fictional walkthrough** from the Start menu or open `PC-Health-Desk-Showcase.html` in the portable folder. No scan or internet connection is needed. The fictional case shows why a recurring stop code needs a separate investigation even after freeing 22 GiB of space. Open `PC-Health-Desk-DEMO.html` for the complete example report.

## Install and run

1. Download the installer from [Releases](https://github.com/MichaelWalshe34/PC-Health-Desk/releases). The installer and scanner are **unsigned**. Compare the SHA-256 digest with `SHA256SUMS.txt` before running. Follow the software policy for your device.
2. Run setup under your normal Windows account. It installs in `%LOCALAPPDATA%\Programs\PC Health Desk`, creates Start menu shortcuts and registers an uninstaller for the current user. No Python installation or administrator access is required.
3. Open **PC Health Desk** from Start. Click **Run scan**. Review the highest priority finding, then select **Details** for the measurements and next steps.
4. To keep a copy, check **Settings → Export folder** and choose **HTML**, **PDF** or **Save snapshot**. Desktop results stay in memory unless you export them or enable History. Exports default to `%LOCALAPPDATA%` and never overwrite an existing file.

**Upgrading** · Close the existing scanner before running setup. If upgrading from v4, the Start menu now opens the GUI. Update scripts to use `PC-Health-Desk-CLI.exe`. The CLI still saves an HTML file automatically, using the Desktop unless you supply `--output-dir`.

To remove the installed copy, close the scanner and uninstall **PC Health Desk** in Windows Settings under **Apps**. Your reports and snapshots remain. For portable use, extract the ZIP to a local folder and run `PC-Health-Desk.exe` directly. The standalone GUI download also works on its own.

**Compatibility** · Built and tested on Windows 11 x64. Windows 10 x64 is a target and has not been tested live. Windows PowerShell supplies the diagnostic data. The desktop build includes Python and Qt for Python.

## What the 16 checks cover

| Area | Evidence | How to interpret it |
| --- | --- | --- |
| Hardware and capacity | System inventory, free space, physical disks, temperatures and fans, battery | A full volume and a failing drive require different investigations. Some controllers hide SMART data. |
| Stability | Crash and shutdown history, grouped Windows events, integrity history | A sudden restart alone cannot identify a faulty part. Overlapping event records are cross-referenced. |
| Performance | Timed resource sample, startup registrations and measured delays | Short samples give leads. Startup impact requires a measured delay. |
| Maintenance | Device Manager, Windows Update and restart markers, Defender, selected services | A previous update search cannot confirm the current queue. |
| Connectivity | Local adapters and optional external checks | Missing ping replies can coexist with successful HTTPS responses. |

The report separates **severity** from **coverage**. An inaccessible log cannot prove a clean history. Each warning includes evidence, possible explanations, confidence, next steps and a way to check the result.

## PowerShell quick start

Use the separate CLI in the installer or portable package for scripts. Open PowerShell in the extracted portable folder. For an installed copy, first run `Set-Location "$env:LOCALAPPDATA\Programs\PC Health Desk"`.

```powershell
# Verify the included fictional follow-up without scanning your PC.
.\PC-Health-Desk-CLI.exe --compare .\examples\DEMO-before.phd.json .\examples\DEMO-after.phd.json

# Run a real offline scan into a private local folder.
$Reports = Join-Path $env:LOCALAPPDATA 'PC-Health-Desk\Reports'
New-Item -ItemType Directory -Force -Path $Reports | Out-Null
.\PC-Health-Desk-CLI.exe --output-dir "$Reports"
```

| Option | Behaviour |
| --- | --- |
| `--output-dir PATH` | Save to an existing local directory. Each scan creates a new report. |
| `--save-snapshot` | With an explicit output directory, save a limited JSON file for a later comparison. |
| `--compare OLDER NEWER` | Compare two snapshots from the same PC offline. Add an output directory to save HTML. |
| `--connectivity` | Ask for permission before one round of external tests. Enter skips the tests. |
| `--version` | Print the version without scanning. |

## Privacy and limits

The scanner runs offline by default and performs no repairs. External tests require enabling the next-scan prompt in Settings or passing `--connectivity` in the CLI and explicit confirmation for each run. The configured resolver looks up `www.microsoft.com`, `www.cloudflare.com` and `www.google.com`. The scanner attempts an HTTPS HEAD request and an ICMP echo for each usable result. The sites can see your public IP. No report data is sent.

**Scan history is optional.** Choose **History → Enable for this session** to save local snapshots under `%LOCALAPPDATA%\PC Health Desk\History`. Saving pauses at 100 snapshots. Turning it off or uninstalling leaves your files intact. Live chart samples stay in memory.

**Update checks are optional.** In Settings, check once or enable notifications for this session. After approval the app contacts GitHub for the latest public release. GitHub can see your IP address. No diagnostic data is included. Downloads and installation are manual.

**Keep real reports private.** Hardware details, timestamps, process names and startup entries can identify a system. Use the fictional examples for demonstrations. Never attach a personal report, snapshot, log or crash dump to a GitHub issue.

## Development

The command-line scanner uses the Python standard library. The desktop app and GUI tests need PySide6 Essentials. The installation step below contacts the configured Python package index. From a source checkout with the Python launcher installed, run the following in PowerShell.

```powershell
py -3.13 -m venv .venv
$Python = '.\.venv\Scripts\python.exe'
& $Python -m pip install -r .\requirements-gui.txt
& $Python -m unittest discover -s tests -v
& $Python -m tests.demo
& $Python .\gui.py --demo
```

The 216 automated cases cover thresholds, missing evidence, malicious-looking inputs, redaction, timeouts, window resizing, motion, cancellation, connectivity consent and snapshot comparisons. They also exercise disk counters, chart controls, history limits, PDF output, themes and update prompts. They use synthetic inputs and mocked network calls. The [technical guide](GUIDE.md) explains data sources, the ranking rules, test coverage, troubleshooting and how to build the EXE and installer.

To report a problem, include the application version, Windows version, affected check, expected behaviour and a short redacted description of what happened. Reproduce with fictional data when possible.

## Credits

The custom processor artwork and resource charts use Qt painting and property animations. The implementation follows [Python GUIs’ animated widget tutorial](https://www.pythonguis.com/tutorials/pyside6-animated-widgets/) and [Microsoft’s Windows timing and easing guidance](https://learn.microsoft.com/en-us/windows/apps/design/motion/timing-and-easing). See [third-party notices](licenses/NOTICE.txt) for library credits, sources and licence terms.
