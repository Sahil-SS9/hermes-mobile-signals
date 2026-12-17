#!/usr/bin/env python3
"""Break one rule at a time and check that a named test notices.

Each mutation replaces one piece of the plugin's own code, runs the phone-signal tests, puts the file back
exactly as it was, and reports which of them failed. A rule nothing notices is a rule nothing is holding, and
this exits non-zero for it.

    PHONE_SIGNALS_AWARENESS_REPO=... TMPDIR="$TMPDIR" python tests/mutation_run.py
    PHONE_SIGNALS_AWARENESS_REPO=... TMPDIR="$TMPDIR" python tests/mutation_run.py --list
    PHONE_SIGNALS_AWARENESS_REPO=... TMPDIR="$TMPDIR" python tests/mutation_run.py --only <name>

It is not collected by pytest (its name does not start with ``test_``). Nothing is committed, and every file is
restored in a ``finally`` so an interrupted run leaves the tree as it found it.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
RUN_TIMEOUT = 600
FAILURE = re.compile(r"^FAILED tests/test_phone_signals\.py::(test_t[2456]_\d\d)", re.MULTILINE)


@dataclass(frozen=True)
class Mutation:
    name: str
    expected: str
    path: str
    old: str
    new: str


MUTATIONS = (
    Mutation("the grant list goes back to sixteen names", "T2-01", "dashboard/device_api.py",
             "grants: list[str] = Field(max_length=32)", "grants: list[str] = Field(max_length=16)"),
    Mutation("setup forgets the five families", "T2-02", "dashboard/device_api.py",
             '"grants": sorted(set(_bridge.OPERATIONS.values()) | set(_bridge.SIGNAL_GRANTS))',
             '"grants": sorted(set(_bridge.OPERATIONS.values()))'),
    Mutation("setup forgets the eleven kinds", "T2-02", "dashboard/device_api.py",
             '"events": sorted({*_bridge.EVENTS, *_bridge.SIGNAL_KINDS})', '"events": sorted(_bridge.EVENTS)'),
    Mutation("a family cannot be registered as a feature", "T2-04", "device/bridge.py",
             "features = sorted(set(features or []) & (FEATURES | set(SIGNAL_FEATURES)))",
             "features = sorted(set(features or []) & FEATURES)"),
    Mutation("a signal is accepted without its feature", "T2-04", "device/bridge.py",
             'if spec.family not in json.loads(row["grants"]) or spec.feature not in json.loads(row["features"]):',
             'if spec.family not in json.loads(row["grants"]):'),
    Mutation("a signal is accepted without its grant", "T2-04", "device/bridge.py",
             'if spec.family not in json.loads(row["grants"]) or spec.feature not in json.loads(row["features"]):',
             'if spec.feature not in json.loads(row["features"]):'),
    Mutation("an event id may be in upper case", "T2-03", "device/bridge.py",
             "if str(parsed) != event_id or parsed.version != 4:", "if parsed.version != 4:"),
    Mutation("a night may last longer than a day", "T2-03", "device/bridge.py",
             'if kind == "sleep.ended" and not _whole_number(data["minutes"], 0, 1440):',
             'if kind == "sleep.ended" and not _whole_number(data["minutes"], 0, 1500):'),
    Mutation("data may carry a key its kind does not have", "T2-03", "device/bridge.py",
             "        if key not in spec.data:\n            raise SignalRefused(f\"data.{key}\")",
             "        if False:\n            raise SignalRefused(f\"data.{key}\")"),
    Mutation("an event id is remembered for longer than a week", "T2-05", "device/bridge.py",
             "SIGNAL_ID_SECONDS = 7 * 86400", "SIGNAL_ID_SECONDS = 8 * 86400"),
    Mutation("a duplicate is handed on to the queue again", "T2-06", "dashboard/device_api.py",
             'if outcome["status"] == "accepted" and not outcome["duplicate"]:\n'
             "        # The event is stored, and the phone is answered",
             'if outcome["status"] == "accepted":\n'
             "        # The event is stored, and the phone is answered"),
    Mutation("a drive with no end lasts five hours", "T2-08", "device/bridge.py",
             "SIGNAL_DRIVE_SECONDS = 4 * 3600", "SIGNAL_DRIVE_SECONDS = 5 * 3600"),
    Mutation("a charge at any hour means asleep", "T2-08", "device/bridge.py",
             'elif kind == "power.connected" and _signal_instant(row["occurred_at"]).hour >= 21:',
             'elif kind == "power.connected":'),
    Mutation("a trigger ignores the label it names", "T2-09", "device/triggers.py",
             'if wanted is not None and wanted != signal.get("label"):',
             "if False:"),
    Mutation("a missing job is reported on every event", "T2-09", "device/triggers.py",
             "if store.trigger_first_report(trigger[\"cron_job\"]):",
             "if store.trigger_first_report(trigger[\"cron_job\"]) or True:"),
    Mutation("a run in progress is read as a missing job", "T2-09", "device/triggers.py",
             'if reading == "joined":\n                report_joined(trigger["cron_job"])',
             'if reading == "joined":\n                report_missing(store, trigger["cron_job"], error)'),
    Mutation("a missing job is never reported", "T2-09", "device/triggers.py",
             "if store.trigger_first_report(trigger[\"cron_job\"]):\n                    report_missing",
             "if False:\n                    report_missing"),
    # The three rules the reviewer found nothing holding.
    Mutation("asleep starts an hour early", "T2-13", "device/bridge.py",
             'elif kind == "power.connected" and _signal_instant(row["occurred_at"]).hour >= 21:',
             'elif kind == "power.connected" and _signal_instant(row["occurred_at"]).hour >= 20:'),
    Mutation("a sleep that ended does not end the night", "T2-14", "device/bridge.py",
             'elif kind in ("day.started", "sleep.ended"):', 'elif kind == "day.started":'),
    Mutation("a body with both keys goes down the signal path", "T2-04", "dashboard/device_api.py",
             'if "kind" in body and "type" not in body:', 'if "kind" in body:'),
    # The two the fix round adds: the job must not be on the phone's thread, and it must run in the
    # profile the event belongs to.
    Mutation("the job runs on the phone's own thread", "T2-11", "dashboard/device_api.py",
             '_triggers.fire_in_background(value, outcome["event"])', '_triggers.fire(value, outcome["event"])'),
    Mutation("the job runs in the process's home", "T2-12", "device/triggers.py",
             "            if home is not None:\n                token = set_hermes_home_override(home)",
             "            if False:\n                token = set_hermes_home_override(home)"),
    Mutation("the queue write runs in the process's home", "T2-12", "device/awareness.py",
             "    token = None\n    if home is not None:", "    token = None\n    if False:"),
    Mutation("a meal type nobody defined is accepted", "T4-06", "device/bridge.py",
             'if data["meal"] not in SIGNAL_MEALS:', "if False:"),
    Mutation("a day of energy may go over the contract's range", "T4-06", "device/bridge.py",
             'if kcal is not None and not _whole_number(kcal, 0, 20000):',
             'if kcal is not None and not _whole_number(kcal, 0, 21000):'),
    Mutation("a network event needs no user label", "T4-06", "device/bridge.py",
             '"network.joined": SignalKind("signals.network", "signals.network", True, ()),',
             '"network.joined": SignalKind("signals.network", "signals.network", False, ()),'),
    Mutation("setup forgets the food family", "T4-06", "device/bridge.py",
             "SIGNAL_GRANTS = sorted({spec.family for spec in SIGNAL_KINDS.values()})",
             'SIGNAL_GRANTS = sorted({spec.family for spec in SIGNAL_KINDS.values() if spec.family != "signals.food"})'),
    Mutation("phone context forgets the last meal", "T4-07", "device/bridge.py",
             '                last_meal = {"meal": data.get("meal"), "at": row["occurred_at"],\n'
             '                             "kcal_today": data.get("kcal_today")}',
             "                last_meal = None"),
    Mutation("phone context forgets the day's energy", "T4-07", "device/bridge.py",
             '                last_meal = {"meal": data.get("meal"), "at": row["occurred_at"],\n'
             '                             "kcal_today": data.get("kcal_today")}',
             '                last_meal = {"meal": data.get("meal"), "at": row["occurred_at"],\n'
             '                             "kcal_today": 0}'),
    Mutation("a lost network does not clear its label", "T4-07", "device/bridge.py",
             '            elif kind == "network.lost":\n                active_networks.pop(row["label"], None)',
             '            elif kind == "network.lost":\n                pass'),
    Mutation("the network label is the first joined, not the latest", "T4-07", "device/bridge.py",
             "        network = next(reversed(active_networks)) if active_networks else None",
             "        network = next(iter(active_networks)) if active_networks else None"),
    Mutation("a focus state nobody defined is accepted", "T5-05", "device/bridge.py",
             'if kind == "focus.changed" and data["state"] not in SIGNAL_STATES:', "if False:"),
    Mutation("a focus event needs no user label", "T5-05", "device/bridge.py",
             '"focus.changed": SignalKind("signals.focus", "signals.focus", True, ("state",)),',
             '"focus.changed": SignalKind("signals.focus", "signals.focus", False, ("state",)),'),
    Mutation("an audio event needs no user label", "T5-05", "device/bridge.py",
             '"audio.connected": SignalKind("signals.devices", "signals.devices", True, ()),',
             '"audio.connected": SignalKind("signals.devices", "signals.devices", False, ()),'),
    Mutation("setup forgets the devices family", "T5-05", "device/bridge.py",
             "SIGNAL_GRANTS = sorted({spec.family for spec in SIGNAL_KINDS.values()})",
             'SIGNAL_GRANTS = sorted({spec.family for spec in SIGNAL_KINDS.values() if spec.family != "signals.devices"})'),
    Mutation("phone context forgets the focus mode", "T5-06", "device/bridge.py",
             "        focus = next(reversed(active_focus)) if active_focus else None",
             "        focus = None"),
    Mutation("an off focus does not clear its mode", "T5-06", "device/bridge.py",
             "                else:\n                    active_focus.pop(label, None)",
             "                else:\n                    pass"),
    Mutation("the focus label is the first turned on, not the latest", "T5-06", "device/bridge.py",
             "        focus = next(reversed(active_focus)) if active_focus else None",
             "        focus = next(iter(active_focus)) if active_focus else None"),
    Mutation("phone context forgets the audio device", "T5-06", "device/bridge.py",
             "        audio = next(reversed(active_audio)) if active_audio else None",
             "        audio = None"),
    Mutation("a disconnect does not clear the audio device", "T5-06", "device/bridge.py",
             '            elif kind == "audio.disconnected":\n                active_audio.pop(row["label"], None)',
             '            elif kind == "audio.disconnected":\n                pass'),
    Mutation("the audio device is the first connected, not the latest", "T5-06", "device/bridge.py",
             "        audio = next(reversed(active_audio)) if active_audio else None",
             "        audio = next(iter(active_audio)) if active_audio else None"),
    Mutation("a journey's minutes may be four", "T6-05", "device/bridge.py",
             'if kind == "journey.ended" and not _whole_number(data["minutes"], 5, 1440):',
             'if kind == "journey.ended" and not _whole_number(data["minutes"], 4, 1440):'),
    Mutation("airplane mode accepts a state nobody defined", "T6-05", "device/bridge.py",
             'if kind == "airplane.changed" and data["state"] not in SIGNAL_STATES:',
             'if kind == "airplane.changed" and False:'),
    Mutation("the watched place limit goes back to ten kilometres", "T6-05", "device/bridge.py",
             "GEOFENCE_MIN_RADIUS, GEOFENCE_MAX_RADIUS = 100, 50000",
             "GEOFENCE_MIN_RADIUS, GEOFENCE_MAX_RADIUS = 100, 10000"),
    Mutation("phone context forgets travelling", "T6-06", "device/bridge.py",
             "if travelling_since is not None and now - travelling_since < SIGNAL_TRAVEL_SECONDS:",
             "if travelling_since is not None and False:"),
    Mutation("a journey in progress is forgotten after a day instead of twelve hours", "T6-06",
             "device/bridge.py",
             "SIGNAL_TRAVEL_SECONDS = 12 * 3600", "SIGNAL_TRAVEL_SECONDS = 24 * 3600"),
    Mutation("a journey that ended is still travelling", "T6-06", "device/bridge.py",
             '            elif kind == "journey.ended":\n'
             "                travelling_since = None\n"
             "                travelling_at = None",
             '            elif kind == "journey.ended":\n'
             "                pass"),
    Mutation("phone context forgets airplane mode", "T6-06", "device/bridge.py",
             'airplane = data.get("state") == "on"', "airplane = False"),
    Mutation("the focus reordering keeps the first mode, not the latest", "T6-06", "device/bridge.py",
             '                if data.get("state") == "on":\n'
             "                    active_focus.pop(label, None)\n"
             "                    active_focus[label] = True",
             '                if data.get("state") == "on":\n'
             "                    active_focus[label] = True"),
)


def run_tests(scratch):
    environment = dict(os.environ)
    environment["TMPDIR"] = str(scratch)
    finished = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_phone_signals.py", "-q", "-p", "no:cacheprovider",
         # The opt-in test needs a Hermes clone of its own; it is run on its own, not under every mutation.
         "-k", "not t2_07"],
        cwd=PLUGIN, capture_output=True, text=True, timeout=RUN_TIMEOUT, env=environment, check=False)
    return finished.returncode, finished.stdout + finished.stderr


def main(argv):
    parser = argparse.ArgumentParser(description="Break one rule at a time and see which test notices.")
    parser.add_argument("--list", action="store_true", help="print the mutations and stop")
    parser.add_argument("--only", help="run only the mutation with this exact name")
    options = parser.parse_args(argv[1:])
    if options.list:
        for mutation in MUTATIONS:
            print(f"{mutation.expected}  {mutation.name}")
        return 0
    chosen = [m for m in MUTATIONS if options.only is None or m.name == options.only]
    if not chosen:
        print(f"no mutation named {options.only!r}; --list shows them")
        return 2

    base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    base.mkdir(parents=True, exist_ok=True)
    scratch_root = Path(tempfile.mkdtemp(prefix="phone-signals-mutations-", dir=base))
    print(f"scratch: {scratch_root}")
    missed = 0
    for mutation in chosen:
        path = PLUGIN / mutation.path
        original = path.read_text(encoding="utf-8")
        if mutation.old not in original:
            print(f"\n{mutation.expected}  {mutation.name}\n  MISSED  the code this mutation targets has moved")
            missed += 1
            continue
        scratch = Path(tempfile.mkdtemp(prefix="run-", dir=scratch_root))
        try:
            path.write_text(original.replace(mutation.old, mutation.new, 1), encoding="utf-8")
            code, output = run_tests(scratch)
        finally:
            path.write_text(original, encoding="utf-8")
        failures = sorted(set(FAILURE.findall(output)))
        wanted = mutation.expected.replace("-", "_").lower()  # T2-01 -> t2_01, as the test is named
        caught = code != 0 and any(name.lower().endswith(wanted) for name in failures)
        if not caught:
            missed += 1
        detail = ", ".join(failures).upper() if failures else ("tests passed with the rule broken" if code == 0
                                                               else "no phone-signal test failed")
        print(f"\n{mutation.expected}  {mutation.name}\n  {'PASS' if caught else 'MISSED'}  {detail}")
    print(f"\n{len(chosen)} rule(s) broken: {len(chosen) - missed} caught by the test that should, {missed} missed")
    return 0 if missed == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
