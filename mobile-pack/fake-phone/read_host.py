#!/usr/bin/env python3
"""Read the host's own data: what it stored, what its phone context says, and how often the job ran.

Nothing here is the phone's opinion. The store and the context come from the connector's own code
(`device/bridge.py`, the module the plugin serves from), reading the database the host wrote, and the job
runs are counted from the lines the job itself appended.

    python3 read_host.py <connector-dir> <hermes-home> <job-log> <checkpoint-name> [scratch-dir] \
        [--now <time>]

The scratch directory, when given, is what the database path is shown relative to; the JSON has no absolute
path.

`--now` is a moment in the simulated week (RFC 3339). The host reads its context against its own clock, and a
journey in progress counts as travelling only while it is younger than twelve hours, so a checkpoint taken in
the middle of Tuesday's bus ride has to be read as the host would read it then. Without `--now` the host's own
clock, today's, is used, as it was for every earlier checkpoint.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str]) -> int:
    connector, home, job_log, checkpoint = (Path(argv[1]), Path(argv[2]), Path(argv[3]), argv[4])
    rest = argv[5:]
    now: float | None = None
    if "--now" in rest:
        at = rest.index("--now")
        now = datetime.fromisoformat(rest[at + 1]).timestamp()
        rest = rest[:at] + rest[at + 2 :]
    scratch = Path(rest[0]) if rest else None
    bridge = load(connector / "device" / "bridge.py", "host_bridge")
    root = connector / "plugin-data" / "hermes-mobile-device-access"
    databases = sorted(home.glob("**/bridge.db")) or sorted(root.glob("*.db"))
    if not databases:
        print(json.dumps({"checkpoint": checkpoint, "error": "no host database yet"}))
        return 0
    # The plugin writes in WAL mode while this reader runs, and the bridge's read-only layer cannot read a WAL
    # it does not own. sqlite3's backup API takes a consistent copy; the host's own code reads the copy.
    import sqlite3

    copy = databases[0].with_name("host-copy.db")
    with sqlite3.connect(str(databases[0])) as live, sqlite3.connect(str(copy)) as taken:
        live.backup(taken)
    store = bridge.Store(copy) if now is None else bridge.Store(copy, clock=lambda: now)
    signals = store.signals(window=10**9)
    context = store.signal_context(window=10**9)
    by_kind: dict[str, int] = {}
    for row in signals:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1
    runs = 0
    if job_log.is_file():
        runs = sum(1 for line in job_log.read_text(encoding="utf-8").splitlines() if "job-ran" in line)
    database = str(databases[0])
    if scratch is not None and databases[0].is_relative_to(scratch):
        database = str(databases[0].relative_to(scratch))
    meal_events = [
        {"event_id": row["event_id"], "occurred_at": row["occurred_at"], "data": row["data"]}
        for row in signals
        if row["kind"] == "meal.logged"
    ]
    network_events = [
        {
            "event_id": row["event_id"],
            "kind": row["kind"],
            "label": row["label"],
            "occurred_at": row["occurred_at"],
        }
        for row in signals
        if row["kind"].startswith("network.")
    ]
    focus_events = [
        {
            "event_id": row["event_id"],
            "kind": row["kind"],
            "label": row["label"],
            "occurred_at": row["occurred_at"],
            "data": row["data"],
        }
        for row in signals
        if row["kind"] == "focus.changed"
    ]
    audio_events = [
        {
            "event_id": row["event_id"],
            "kind": row["kind"],
            "label": row["label"],
            "occurred_at": row["occurred_at"],
            "data": row["data"],
        }
        for row in signals
        if row["kind"].startswith("audio.")
    ]
    journey_events = [
        {
            "event_id": row["event_id"],
            "kind": row["kind"],
            "occurred_at": row["occurred_at"],
            "data": row["data"],
        }
        for row in signals
        if row["kind"].startswith("journey.")
    ]
    airplane_events = [
        {
            "event_id": row["event_id"],
            "kind": row["kind"],
            "occurred_at": row["occurred_at"],
            "data": row["data"],
        }
        for row in signals
        if row["kind"] == "airplane.changed"
    ]
    place_events = [
        {
            "event_id": row["event_id"],
            "kind": row["kind"],
            "label": row["label"],
            "occurred_at": row["occurred_at"],
        }
        for row in signals
        if row["kind"].startswith("place.")
    ]
    places = [
        {"label": place["label"], "radius_m": place["radius_m"], "on": place["on"]}
        for place in store.geofences()
    ]
    print(
        json.dumps(
            {
                "checkpoint": checkpoint,
                "events_stored": len(signals),
                "event_ids": [row["event_id"] for row in signals],
                "by_kind": dict(sorted(by_kind.items())),
                "context": context,
                "last_meal": context.get("last_meal"),
                "network": context.get("network"),
                "meal_events": meal_events,
                "network_events": network_events,
                "focus_events": focus_events,
                "audio_events": audio_events,
                "journey_events": journey_events,
                "airplane_events": airplane_events,
                "place_events": place_events,
                "places": places,
                "job_runs": runs,
                "devices": len(store.devices()),
                "database": database,
            },
            indent=2,
            sort_keys=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
