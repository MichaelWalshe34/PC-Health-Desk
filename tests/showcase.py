"""Create a self-contained portfolio case study from the test fixtures."""
from pathlib import Path
import unittest

from report import DEMO, h, table_html
from results import VERSION, ranked
from snapshots import compare


def showcase(checks, earlier, later):
    # Count discovered cases here. The release verification runs the suite separately.
    count = unittest.defaultTestLoader.discover(str(Path(__file__).parent)).countTestCases()
    history = ranked(checks)[0]
    followup, measurements = compare(earlier, later)
    parts = {
        "VERSION": h(VERSION),
        "BANNER": DEMO,
        "EVIDENCE": h(history.observed),
        "HISTORY": table_html(checks[2].tables[0]),
        "NETWORK": table_html(checks[-1].tables[0]),
        "FOLLOWUP": table_html(followup),
        "CHANGES": table_html(measurements),
        "COUNT": str(count),
    }
    page = Path(__file__).with_name("showcase.html").read_text(encoding="utf-8")
    for key, body in parts.items():
        page = page.replace("{{" + key + "}}", body)
    return page
