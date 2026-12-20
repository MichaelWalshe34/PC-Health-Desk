# PC Health Desk

**Windows diagnostics for help desk triage.** Run 16 read-only checks, follow the evidence behind each finding, and compare results after a fix. The desktop app also shows live CPU, memory and disk activity and exports PDF or HTML reports.

[**Download for Windows x64**][installer] · [Portable ZIP][portable] · [Sample PDF][sample] · [User and technical guide](GUIDE.md)

![PC Health Desk dashboard showing a completed fictional scan, resource charts and two prioritised findings](docs/desktop.png)

**New in v5.3**  Compare two snapshots and select **Copy ticket summary** to paste findings, measurement changes and evidence limits into a support ticket.

## Get started

1. Run the [Windows installer][installer] with your normal Windows account, then open **PC Health Desk** from Start. For portable use, extract the [ZIP][portable] and launch **PC-Health-Desk.exe**.
2. Choose **Try example** to explore a fictional support case without scanning your PC. You’ll see a low-space warning clear on the second visit while a recurring stop error still needs investigation.
3. When you’re ready, click **Run scan**. Open **Findings** for priorities and next steps, then use **Diagnostics** to inspect the underlying measurements. Select **PDF** or **HTML** to keep a copy.

The packaged app includes Python and Qt and runs without administrator access. The v5.3.0 test suite passed on Windows 11 x64. Windows 10 x64 is a compatibility target. The installer and executables are unsigned. SHA-256 checksums are listed on the [release page][release]. Close PC Health Desk before upgrading.

## What you can do

| Task | How PC Health Desk helps |
| --- | --- |
| Triage a Windows issue | Review disk space and drive health, crash and event history, devices, updates, Defender, startup and other Windows evidence. Findings show why an issue was flagged and where the available evidence is limited. |
| Observe resource use | Watch CPU load, memory use and aggregate disk reads and writes. Pause or expand a chart and inspect the last 30 seconds, one minute or five minutes. |
| Follow up after a change | Compare two snapshots to see which warnings cleared or persisted. Enable local history for the session to save scans and explore eight trends. |
| Document a support case | Export a PDF for sharing with an authorised recipient or a standalone HTML report for local review. Use the separate CLI for PowerShell workflows. |

[Live monitor screenshot](docs/monitor.png) · [Scan history in light mode](docs/history.png) · [Crash evidence screenshot](docs/evidence.png) · [All 16 checks](GUIDE.md#what-the-16-checks-read)

The interface includes light and dark themes, animated hardware illustrations and a motion setting.

## Privacy

Scans run offline by default and perform no repairs. Scan history is opt-in and saves limited snapshots locally. External connectivity tests and GitHub update checks require separate approval. Neither sends diagnostic data. Use the fictional examples in public screenshots and bug reports.

## PowerShell and development

The installer and portable ZIP both include **PC-Health-Desk-CLI.exe**. From the application folder, compare the example snapshots without running a scan.

~~~powershell
.\PC-Health-Desk-CLI.exe --compare .\examples\DEMO-before.phd.json .\examples\DEMO-after.phd.json
~~~

See the guide for [CLI options](GUIDE.md#console-options), [source setup and tests](GUIDE.md#clean-source-setup-and-tests) and [installer build steps](GUIDE.md#build-the-installer).

To report a problem, include the app version, Windows version, affected check and steps to reproduce. Redact personal details before opening an [issue][issues].

## Credits

The desktop uses PySide6 Essentials. Its motion follows the [Python GUIs animation tutorial][animation] and [Microsoft’s Windows motion guidance][motion]. See the [third-party notices](licenses/NOTICE.txt) for dependencies and licences.

[installer]: https://github.com/MichaelWalshe34/PC-Health-Desk/releases/download/v5.3.0/PC-Health-Desk-Setup-5.3.0-x64.exe
[portable]: https://github.com/MichaelWalshe34/PC-Health-Desk/releases/download/v5.3.0/PC-Health-Desk-Portable.zip
[sample]: https://github.com/MichaelWalshe34/PC-Health-Desk/releases/download/v5.3.0/PC-Health-Desk-DEMO.pdf
[release]: https://github.com/MichaelWalshe34/PC-Health-Desk/releases/tag/v5.3.0
[issues]: https://github.com/MichaelWalshe34/PC-Health-Desk/issues
[animation]: https://www.pythonguis.com/tutorials/pyside6-animated-widgets/
[motion]: https://learn.microsoft.com/en-us/windows/apps/design/motion/timing-and-easing
