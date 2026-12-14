"""Two views of the same results. No Windows calls or diagnostic decisions here."""
from datetime import datetime
from html import escape

from results import Check, Finding, Table, VERSION, local_time, ranked, redact

EMPTY = "No issues detected in the checks completed"
ORDER = "Problems first, then warnings. Ties go by confidence, recurrence and most recent evidence."
PRIVACY = "Review this local report before sharing. Startup entries, app names, hardware details and times may identify you."
DEMO = "DEMO — simulated data"


def coverage(checks: list[Check]) -> str:
    complete = sum(c.coverage == "Complete" for c in checks)
    partial = sum(c.coverage == "Partial" for c in checks)
    skipped = len(checks) - complete - partial
    return f"Coverage · {complete} of {len(checks)} complete · {partial} partial · {skipped} skipped"


def terminal(checks: list[Check], scan: datetime, seconds: float, demo=False) -> str:
    lines = [f"PC Health Desk {VERSION}  |  {local_time(scan)}  |  {seconds:.1f} s",
             coverage(checks), "", "Most likely issues"]
    if demo:
        lines.insert(0, DEMO)
    issues = ranked(checks)
    if not issues:
        lines.append(EMPTY)
    else:
        lines.append(ORDER)
    for i, f in enumerate(issues, 1):
        component = "" if f.component in f.title else " · " + f.component
        lines.extend([f"{i}. {f.severity} · {f.title}{component}",
                      f"   {f.observed}", f"   {f.interpretation} {f.alternatives}",
                      f"   Confidence {f.confidence} · {f.reason}"])
        lines.extend(f"   {n}) {step}" for n, step in enumerate(f.steps, 1))
        lines.append("   Verify · " + f.verify)
    lines.extend(["", "Checks"])
    gaps = []
    for c in checks:
        label = f"{c.label} · " if c.label else ""
        lines.append(f"  {c.name} [{label}{c.coverage}] {c.summary}")
        gaps.extend(f"  {c.name} · {gap}" for gap in c.gaps)
        if c.coverage in ("Not applicable", "Could not check") and not c.gaps:
            gaps.append(f"  {c.name} · {c.coverage} · {c.summary}")
    lines.extend(["", "Skipped or missing evidence", *(gaps or ["  None"]), PRIVACY])
    return "\n".join(redact(line) for line in lines)


def h(value: object) -> str:
    return escape(redact(value), quote=True)


def badge(label: str) -> str:
    style = {"Warning": "warn", "Problem": "bad", "OK": "ok"}.get(label, "neutral")
    return f'<span class="tag {style}">{h(label)}</span>'


def finding_html(item: Finding, number: int) -> str:
    steps = "".join(f"<li>{h(step)}</li>" for step in item.steps)
    stamp = local_time(item.latest) if item.latest else ""
    context = [item.component] if item.component not in item.title else []
    if stamp and stamp not in item.observed:
        context.append(stamp)
    return f"""
    <article>
      <header>{badge(item.severity)}<h3>{number}. {h(item.title)}</h3></header>
      <div class="columns">
        <div><small>{h(' · '.join(context))}</small>
          <p><strong>{h(item.observed)}</strong></p>
          <p>{h(item.interpretation)} {h(item.alternatives)}</p>
          <p><b>Confidence · {h(item.confidence)}</b> &nbsp;{h(item.reason)}</p>
        </div>
        <div class="action"><b>What to do first</b><ol>{steps}</ol>
          <p><b>Verify</b> &nbsp;{h(item.verify)}</p>
        </div>
      </div>
    </article>"""


def table_html(table: Table) -> str:
    heads = "".join(f'<th scope="col">{h(title)}</th>' for title in table.headers)
    rows = []
    for row in table.rows:
        cells = "".join(f"<td>{h(cell)}</td>" for cell in row)
        rows.append(f"<tr>{cells}</tr>")
    return f"""<div class="scroll"><table><caption>{h(table.title)}</caption>
        <thead><tr>{heads}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"""


def check_html(check: Check, index: int) -> str:
    status = badge(check.label) if check.label else ""
    tables = "".join(table_html(t) for t in check.tables)
    notes = "".join(f"<p>{h(note)}</p>" for note in check.notes)
    return f"""<article id="check-{index}"><header><h3>{h(check.name)}</h3>{status}{badge(check.coverage)}</header>
        <p>{h(check.summary)}</p>{tables}<div class="notes">{notes}</div></article>"""


CSS = """
* { box-sizing:border-box }
body { margin:0; background:#f0f4f7; color:#162d40; font:15px/1.5 "Segoe UI",sans-serif }
main,.mast { max-width:1060px; margin:auto; padding:0 28px 38px }
.top { background:#102c42; color:white; border-top:5px solid #13b39c }
.mast { padding-block:22px }
header,.line { display:flex; align-items:center; gap:12px; flex-wrap:wrap }
.line { justify-content:space-between }
.title { font-weight:650; font-size:22px; letter-spacing:-.5px }
.mark { color:#61e0c7; font:bold 24px monospace; margin-right:8px }
.meta { color:#d0e2eb; font-size:14px; font-variant-numeric:tabular-nums }
.demo { background:#ffe49f; color:#543600; text-align:center; font-weight:700; padding:6px }
h2 { font-size:24px; margin:24px 0 0; letter-spacing:-.6px }
h3 { font-size:18px; margin:0; line-height:1.3 }
p { margin:6px 0 0 }
small,.muted,.notes,footer { color:#475f71; font-size:14px }
article,.gap { background:white; margin-top:14px; padding:18px 22px; border:1px solid #d7e1e7; border-radius:10px }
.gap { border-left:4px solid #56728c }
.tag { display:inline-block; padding:3px 10px; font-size:13px; font-weight:700; border-radius:5px }
.bad { color:#9a1e2c; background:#ffe3e7 }
.warn { color:#754000; background:#ffebbe }
.ok { color:#05614c; background:#d8f5ea }
.neutral { color:#35536a; background:#eaf0f6 }
.columns { display:grid; grid-template-columns:1fr 1fr; gap:22px; margin-top:12px }
.action { padding-left:22px; border-left:1px solid #dbe4ea }
.action b { color:#006859 }
ol,ul { margin:5px 0; padding-left:22px }
li+li { margin-top:4px }
li::marker { font-weight:700 }
.scroll { overflow:auto }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; font-size:14px }
caption { text-align:left; padding:14px 0 6px; font-weight:650 }
th,td { text-align:left; padding:7px 10px; border-bottom:1px solid #dfe7ed; vertical-align:top }
th { background:#edf3f7 }
td { overflow-wrap:anywhere }
td:first-child { font-weight:600 }
.notes,footer { margin-top:14px }
nav { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:6px; margin:14px 0 22px }
nav a { display:flex; align-items:center; justify-content:space-between; gap:6px; background:white;
        color:#15485a; font-weight:600; font-size:14px; text-decoration:none; padding:8px 10px;
        border:1px solid #cfdae1; border-radius:6px }
nav a:hover,nav a:focus { border-color:#007b69; text-decoration:underline }
nav .tag { white-space:nowrap; font-size:12px; padding:3px 7px }
article:target { outline:2px solid #007b69; scroll-margin-top:12px }
footer { padding-top:12px; border-top:1px solid #c7d5de }
@media(max-width:720px) {
  main,.mast { padding-inline:12px } article { padding:14px }
  .columns { grid-template-columns:1fr; gap:12px }
  .action { padding:12px 0 0; border-left:0; border-top:1px solid #dbe4ea }
  th,td { padding:5px; min-width:75px }
}
@media print {
  @page { margin:13mm }
  body,.top,.demo { background:white; color:black; font-size:10pt }
  .meta,.mark,.tag { color:black }
  main,.mast { padding:0 }
  .tag { border:1px solid }
  h2,h3,header,caption { break-after:avoid }
  h2 { font-size:16pt }
  article,.gap,tr { break-inside:avoid }
  .scroll { overflow:visible }
  nav { display:none }
  table,small,.muted,.notes,footer { font-size:9pt }
  article { padding:10px }
}
"""


def html_report(checks: list[Check], scan: datetime, seconds: float, demo=False) -> str:
    issues = "".join(finding_html(f, i) for i, f in enumerate(ranked(checks), 1))
    if not issues:
        issues = f"<article><strong>{EMPTY}</strong><p>Check the coverage below for limits.</p></article>"
    gaps = []
    for check in checks:
        skipped = check.coverage in ("Not applicable", "Could not check")
        for gap in check.gaps or ([check.coverage + " · " + check.summary] if skipped else []):
            gaps.append(f"<li><b>{h(check.name)}</b> · {h(gap)}</li>")
    missing = '<ul>' + "".join(gaps) + '</ul>' if gaps else "<p>None reported.</p>"
    evidence = "".join(check_html(c, i) for i, c in enumerate(checks))
    links = ""
    for i, check in enumerate(checks):
        # Highlight alerts first. Otherwise show the most important limit.
        status = check.severity if check.findings else check.coverage
        if status == "Complete":
            status = check.label or status
        links += f'<a href="#check-{i}">{h(check.name)}{badge(status)}</a>'
    banner = f'<div class="demo">{DEMO}</div>' if demo else ""
    duration = "Simulated snapshot" if demo else h(f"{seconds:.1f} s")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>PC Health Desk · {h(local_time(scan))}</title><style>{CSS}</style></head>
<body>{banner}<div class="top"><div class="line mast">
<div><div class="title"><span class="mark" aria-hidden="true">[+]</span>PC Health Desk</div>
<div class="meta">v{h(VERSION)} · {h(local_time(scan))} · {duration}</div></div>
<div><strong>{h(coverage(checks))}</strong>
<div class="meta">Hardware · Performance · Reliability · Startup · Connectivity</div></div>
</div></div>
<main><h2>Most likely issues</h2><p class="muted">{ORDER}</p>{issues}
<section class="gap"><h3>Skipped or missing evidence</h3>{missing}</section>
<h2>What Windows reported</h2>
<p class="muted">OK applies only to evidence assessed. Times include the local UTC offset. 1 GiB = 1,073,741,824 bytes.</p>
<nav aria-label="Jump to evidence">{links}</nav>
{evidence}<footer><b>{PRIVACY}</b><p>Read-only checks. No repair was performed. These results cover only the sources above.</p></footer>
</main></body></html>"""


LIMITS = ("Compare scans from the same PC. Snapshots have no machine identifier. "
          "Alert counts describe each check as a whole. A missing source cannot confirm recovery. "
          "Older records can leave the 30-day window. Confirm improvements against symptoms.")
NO_CHANGES = "No alerts or meaningful changes in the saved fields."


def comparison_text(tables: list[Table], interval: str, demo: bool) -> str:
    lines = [f"PC Health Desk {VERSION} · Snapshot comparison", interval]
    if demo:
        lines.insert(0, DEMO)
    for table in tables:
        lines.extend(["", table.title, " | ".join(table.headers)])
        lines.extend(" | ".join(row) for row in table.rows)
    if not tables:
        lines.append(NO_CHANGES)
    lines.extend(["", LIMITS, "Review before sharing. No scan or external test was run."])
    return "\n".join(redact(line) for line in lines)


def comparison_html(tables: list[Table], interval: str, demo: bool) -> str:
    banner = f'<div class="demo">{DEMO}</div>' if demo else ""
    body = "".join("<article>" + table_html(t) + "</article>" for t in tables)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>PC Health Desk · Snapshot comparison</title><style>{CSS}</style></head>
<body>{banner}<div class="top"><div class="mast">
<div class="title">PC Health Desk · Snapshot comparison</div>
<div class="meta">v{h(VERSION)} · {h(interval)}</div></div></div>
<main><h2>What changed?</h2><p class="muted">{LIMITS}</p>
{body or f'<article>{NO_CHANGES}</article>'}
<footer>Review before sharing. No scan or external test was run.</footer></main></body></html>"""
