# PC Health Desk

A read-only Windows diagnostic tool for help desk triage. Run one scan, open a local HTML report and see what to investigate first, what Windows actually reported and how to verify an improvement.

**[Download the Windows x64 installer](https://github.com/MichaelWalshe34/PC-Health-Desk/releases/download/v4.0.0/PC-Health-Desk-Setup-4.0.0-x64.exe)** · [Portable ZIP](https://github.com/MichaelWalshe34/PC-Health-Desk/releases/latest/download/PC-Health-Desk-Portable.zip) · [Release notes and checksums](https://github.com/MichaelWalshe34/PC-Health-Desk/releases/latest) · [Full guide](GUIDE.md)

![Fictional support case with two repeated Windows stop errors and a separate low-space warning](docs/walkthrough.png)

## Try the example first

Open **Fictional walkthrough** from the Start menu or open `PC-Health-Desk-Showcase.html` in the portable folder. No scan or internet connection is needed. The fictional case shows why a recurring stop code needs a separate investigation even after freeing 22 GiB of space. Open `PC-Health-Desk-DEMO.html` for the complete example report.

## Install and run

1. Download the installer from [Releases](https://github.com/MichaelWalshe34/PC-Health-Desk/releases). The installer and scanner are **unsigned**. Compare the SHA-256 digest with `SHA256SUMS.txt` before running. Follow the software policy for your device.
2. Run setup under your normal Windows account. It installs in `%LOCALAPPDATA%\Programs\PC Health Desk`, creates Start menu shortcuts and registers an uninstaller for the current user. No Python installation or administrator access is required.
3. Open **PC Health Desk** from Start. A console displays the findings and the location of a new HTML report on your Windows Desktop. Open the file in a browser. If the Desktop syncs to a cloud service, use the local folder command below instead.
4. Read **Most likely issues** first. Use **Skipped or missing evidence** to identify gaps, then check the suggested verification step against your symptoms.

To remove the installed copy, close the scanner and uninstall **PC Health Desk** in Windows Settings under **Apps**. Your reports and snapshots remain. For portable use, extract the ZIP to a local folder and run `PC-Health-Desk.exe` directly.

**Compatibility** · Built and tested on Windows 11 x64. Windows 10 x64 is a target and has not been tested live. The scanner uses built-in Windows PowerShell and the bundled Python runtime.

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

Open PowerShell in the extracted portable folder. For an installed copy, first run `Set-Location "$env:LOCALAPPDATA\Programs\PC Health Desk"`.

```powershell
# Verify the included fictional follow-up without scanning your PC.
.\PC-Health-Desk.exe --compare .\examples\DEMO-before.phd.json .\examples\DEMO-after.phd.json

# Run a real offline scan into a private local folder.
$Reports = Join-Path $env:LOCALAPPDATA 'PC-Health-Desk\Reports'
New-Item -ItemType Directory -Force -Path $Reports | Out-Null
.\PC-Health-Desk.exe --output-dir "$Reports"
```

| Option | Behaviour |
| --- | --- |
| `--output-dir PATH` | Save to an existing local directory. Each scan creates a new report. |
| `--save-snapshot` | With an explicit output directory, save a limited JSON file for a later comparison. |
| `--compare OLDER NEWER` | Compare two snapshots from the same PC offline. Add an output directory to save HTML. |
| `--connectivity` | Ask for permission before one round of external tests. Enter skips the tests. |
| `--version` | Print the version without scanning. |

## Privacy and limits

The scanner runs offline by default and performs no repairs. External tests require `--connectivity` and explicit confirmation for each run. The configured resolver looks up `www.microsoft.com`, `www.cloudflare.com` and `www.google.com`. The scanner attempts an HTTPS HEAD request and an ICMP echo for each usable result. The sites can see your public IP. No report data is sent.

**Keep real reports private.** Hardware details, timestamps, process names and startup entries can identify a system. Use the fictional examples for demonstrations. Never attach a personal report, snapshot, log or crash dump to a GitHub issue.

## Development

Python 3.11 or newer on Windows x64 can run the scanner and tests using only the standard library. From a source checkout with the Python launcher installed, run the following in PowerShell.

```powershell
py -3.13 -m venv .venv
$Python = '.\.venv\Scripts\python.exe'
& $Python -m unittest discover -s tests -v
& $Python -m tests.demo
```

The 177 automated cases cover thresholds, missing evidence, malicious-looking inputs, redaction, timeouts, connectivity consent and snapshot comparisons. They use synthetic inputs and mocked network calls. The [technical guide](GUIDE.md) explains data sources, the ranking rules, test coverage, troubleshooting and how to build the EXE and installer.

To report a problem, include the application version, Windows version, affected check, expected behaviour and a short redacted description of what happened. Reproduce with fictional data when possible.
