"""Regenerate the public demo offline from synthetic values. Run from project root."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import time

from checks import battery, crash_events, disk_space, performance, physical_disks, sensors, system_info
from checks import defender, devices, event_history, integrity, services, updates
from checks import adapters, connectivity, startup
from report import html_report
import snapshots
from windows_data import Query

SCAN = datetime.fromisoformat("2026-12-12T12:00:00Z")


def fixture(name):
    return json.loads((Path(__file__).parent / "fixtures" / name).read_text(encoding="utf-8"))


def examples():
    history = fixture("crashes.json")
    logs = fixture("event_history.json")
    past = fixture("integrity.json")
    return [
        system_info.interpret(Query(fixture("system.json")), SCAN),
        disk_space.interpret(Query(fixture("disks.json")), SCAN),
        crash_events.interpret(Query(history["events"]), Query(history["dumps"]), SCAN),
        performance.interpret(Query(fixture("performance.json")), SCAN),
        physical_disks.interpret(Query(fixture("physical_disks.json")), SCAN),
        sensors.interpret(Query(fixture("sensors.json")), SCAN),
        battery.interpret(Query(fixture("battery.json")), SCAN),
        event_history.interpret(Query(logs["system"]), Query(logs["application"]), SCAN),
        devices.interpret(Query(fixture("devices.json")), SCAN),
        updates.interpret(Query(fixture("updates.json")), SCAN),
        defender.interpret(Query(fixture("defender.json")), SCAN),
        integrity.interpret(Query(past["store"]), Query(past["sfc"]), SCAN),
        services.interpret(Query(fixture("services.json")), SCAN),
        startup.interpret(Query(fixture("startup.json")), SCAN),
        adapters.interpret(Query(fixture("adapters.json")), SCAN),
        connectivity.interpret(Query(fixture("connectivity.json")), SCAN),
    ]


def example_pair():
    """Keep the same crash history. Change just the fictional free space."""
    first = examples()
    later_time = SCAN + timedelta(days=1)
    later = list(first)
    disks = fixture("disks.json")
    disks[0]["free"] = 42 * 2**30
    later[1] = disk_space.interpret(Query(disks), later_time)
    return (snapshots.capture(first, SCAN, demo=True),
            snapshots.capture(later, later_time, demo=True))


if __name__ == "__main__":
    from tests.showcase import showcase
    start = time.monotonic()
    checks = examples()
    content = html_report(checks, SCAN, time.monotonic() - start, demo=True)
    Path("PC-Health-Desk-DEMO.html").write_text(content, encoding="utf-8")
    earlier, later = example_pair()
    Path("examples").mkdir(exist_ok=True)
    for label, data in (("before", earlier), ("after", later)):
        path = Path("examples") / f"DEMO-{label}.phd.json"
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    Path("PC-Health-Desk-Showcase.html").write_text(showcase(checks, earlier, later), encoding="utf-8")
