#!/usr/bin/env python3
"""The week's own checks must fail when the week is wrong.

`check_week.py` is code that decides whether the week passed, so it gets the same treatment as the code it
judges: here are fixtures — an empty store, bodies from one phone only, a good week, a commute checkpoint that
does not read as travelling, and a family the user never shared that got through — and what each must produce.

    python3 mobile-pack/fake-phone/test_checks.py

Exit 0 when every check behaves as its fixture demands, 1 otherwise. `run-week.sh --self-test` covers the
fourth: a phone that exits non-zero must stop the week at once.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECK = HERE / "check_week.py"

GOOD_COMMUTE_CONTEXT = {
    "day_started_at": "2026-12-15T07:10:00+00:00",
    "last_event_at": "2026-12-15T07:50:00+00:00",
    "driving": False,
    "asleep": False,
    "focus": None,
    "audio": None,
    "travelling": {"since": "2026-12-15T07:50:00+00:00"},
    "airplane": False,
}
GOOD_COMMUTE_JOURNEYS = [
    {
        "event_id": "journey-1",
        "kind": "journey.started",
        "occurred_at": "2026-12-15T07:50:00+00:00",
        "data": {},
    },
]
GOOD_CONTEXTS = [
    {
        "day_started_at": "2026-12-15T07:10:00+00:00",
        "driving": False,
        "asleep": False,
        "last_meal": {"meal": "lunch", "at": "2026-12-15T12:15:00+00:00", "kcal_today": 800},
        "network": None,
        "focus": "work",
        "audio": None,
        "travelling": None,
        "airplane": False,
    },
    {
        "last_event_at": "2026-12-16T17:00:00+00:00",
        "driving": False,
        "asleep": False,
        "last_meal": {"meal": "lunch", "at": "2026-12-16T12:30:00+00:00", "kcal_today": 850},
        "network": None,
        "focus": None,
        "audio": None,
        "travelling": None,
        "airplane": False,
    },
    {
        "day_started_at": "2026-12-17T07:00:00+00:00",
        "last_event_at": "2026-12-18T12:30:00+00:00",
        "last_meal": {"meal": "lunch", "at": "2026-12-18T12:30:00+00:00", "kcal_today": 800},
        "network": None,
        "focus": None,
        "audio": None,
        "travelling": None,
        "airplane": False,
    },
    {
        "day_started_at": "2026-12-17T07:00:00+00:00",
        "last_event_at": "2026-12-20T21:30:00+00:00",
        "asleep": True,
        "last_meal": {"meal": "dinner", "at": "2026-12-20T19:00:00+00:00", "kcal_today": 1400},
        "network": "home",
        "focus": None,
        "audio": "gym-headphones",
        "travelling": None,
        "airplane": False,
    },
]
BY_KIND = {
    "airplane.changed": 2,
    "audio.connected": 3,
    "audio.disconnected": 2,
    "checkin.tapped": 6,
    "day.started": 3,
    "focus.changed": 6,
    "journey.ended": 1,
    "journey.started": 1,
    "meal.logged": 18,
    "network.joined": 3,
    "network.lost": 2,
    "place.arrived": 1,
    "place.left": 1,
    "power.connected": 3,
    "power.disconnected": 2,
    "tag.tapped": 1,
    "workout.ended": 2,
}
STORED_IDS = [f"id-{number:02d}" for number in range(1, 58)]
GOOD_MEALS = [
    {
        "event_id": f"meal-{index:02d}",
        "occurred_at": f"{day}T12:00:00+00:00",
        "data": {"meal": "lunch", "kcal_today": 100},
    }
    for index, day in enumerate(
        ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-20"]
    )
]
# Fill the rest of the 18 meal events without adding another lunch day.
for index, day in enumerate(
    [
        "2026-12-14T07:00:00+00:00",
        "2026-12-15T07:00:00+00:00",
        "2026-12-16T07:00:00+00:00",
        "2026-12-17T07:00:00+00:00",
        "2026-12-18T07:00:00+00:00",
        "2026-12-20T07:00:00+00:00",
        "2026-12-14T19:00:00+00:00",
        "2026-12-15T19:00:00+00:00",
        "2026-12-16T19:00:00+00:00",
        "2026-12-17T19:00:00+00:00",
        "2026-12-18T19:00:00+00:00",
        "2026-12-20T19:00:00+00:00",
    ],
    start=6,
):
    GOOD_MEALS.append(
        {
            "event_id": f"meal-{index:02d}",
            "occurred_at": f"{day}",
            "data": {"meal": "dinner", "kcal_today": 100},
        }
    )
GOOD_NETWORKS = [
    {
        "event_id": "net-1",
        "kind": "network.joined",
        "label": "home",
        "occurred_at": "2026-12-14T07:00:00+00:00",
    },
    {
        "event_id": "net-2",
        "kind": "network.lost",
        "label": "home",
        "occurred_at": "2026-12-14T09:00:00+00:00",
    },
    {
        "event_id": "net-3",
        "kind": "network.joined",
        "label": "office",
        "occurred_at": "2026-12-14T09:01:00+00:00",
    },
    {
        "event_id": "net-4",
        "kind": "network.lost",
        "label": "office",
        "occurred_at": "2026-12-15T12:00:00+00:00",
    },
    {
        "event_id": "net-5",
        "kind": "network.joined",
        "label": "home",
        "occurred_at": "2026-12-20T18:00:00+00:00",
    },
]
GOOD_FOCUS = [
    {
        "event_id": f"focus-{index}",
        "kind": "focus.changed",
        "label": label,
        "occurred_at": occurred_at,
        "data": {"state": state},
    }
    for index, (label, state, occurred_at) in enumerate(
        [
            ("work", "on", "2026-12-14T09:10:00+00:00"),
            ("work", "off", "2026-12-14T17:00:00+00:00"),
            ("work", "on", "2026-12-15T09:10:00+00:00"),
            ("work", "off", "2026-12-16T08:00:00+00:00"),
            ("sleep", "on", "2026-12-17T23:00:00+00:00"),
            ("sleep", "off", "2026-12-18T06:30:00+00:00"),
        ],
        start=1,
    )
]
GOOD_AUDIO = [
    {
        "event_id": f"audio-{index}",
        "kind": kind,
        "label": "gym-headphones",
        "occurred_at": occurred_at,
        "data": {},
    }
    for index, (kind, occurred_at) in enumerate(
        [
            ("audio.connected", "2026-12-15T14:55:00+00:00"),
            ("audio.disconnected", "2026-12-15T16:30:00+00:00"),
            ("audio.connected", "2026-12-17T18:55:00+00:00"),
            ("audio.disconnected", "2026-12-17T20:30:00+00:00"),
            ("audio.connected", "2026-12-20T10:55:00+00:00"),
        ],
        start=1,
    )
]
GOOD_JOURNEYS = [
    {
        "event_id": "journey-1",
        "kind": "journey.started",
        "occurred_at": "2026-12-15T07:50:00+00:00",
        "data": {},
    },
    {
        "event_id": "journey-2",
        "kind": "journey.ended",
        "occurred_at": "2026-12-15T08:20:00+00:00",
        "data": {"minutes": 30},
    },
]
GOOD_AIRPLANE = [
    {
        "event_id": "airplane-1",
        "kind": "airplane.changed",
        "occurred_at": "2026-12-17T05:30:00+00:00",
        "data": {"state": "on"},
    },
    {
        "event_id": "airplane-2",
        "kind": "airplane.changed",
        "occurred_at": "2026-12-17T08:00:00+00:00",
        "data": {"state": "off"},
    },
]
GOOD_PLACES = [
    {
        "event_id": "place-1",
        "kind": "place.left",
        "label": "home-area",
        "occurred_at": "2026-12-18T06:00:00+00:00",
    },
    {
        "event_id": "place-2",
        "kind": "place.arrived",
        "label": "home-area",
        "occurred_at": "2026-12-20T17:00:00+00:00",
    },
]
GOOD_PLACE_LIST = [{"label": "home-area", "radius_m": 30000.0, "on": "enter"}]
BODY = (
    '{"kind":"power.connected","event_id":"id-01","occurred_at":"2026-12-14T21:30:00+00:00",'
    '"label":null,"data":{}}'
)


def good_phone_output(phone: str) -> dict[str, str]:
    """What one phone printed, phase by phase: the two driving callbacks the user never shared are dropped."""
    dropped = {
        "monday-to-tuesday": [
            "DROPPED e02 drive.started: the user has not shared signals.driving",
            "DROPPED e03 drive.ended: the user has not shared signals.driving",
        ],
        "thursday-to-friday": [
            "DROPPED e16 drive.started: the user has not shared signals.driving",
            "DROPPED e17 drive.ended: the user has not shared signals.driving",
        ],
    }
    files = {}
    phases = ("monday-to-tuesday", "wednesday-outage", "thursday-to-friday", "saturday", "burst", "sunday")
    for phase in phases:
        lines = [f"PHASE {phase} (host up) as {phone}", *dropped.get(phase, [])]
        count = len(dropped.get(phase, []))
        lines.append(f"COUNTERS recorded=9 dropped_no_grant={count} accepted=9 duplicate=0 family_refused=0")
        files[f"phase-{phone}-{phase}.txt"] = "\n".join(lines) + "\n"
    return files


def build(
    root: Path,
    *,
    stored: int,
    by_kind: dict,
    event_ids: list,
    kotlin: list,
    swift: list,
    joined: bool = True,
    focus: list | None = None,
    audio: list | None = None,
    journeys: list | None = None,
    airplane: list | None = None,
    places_events: list | None = None,
    places: list | None = None,
    commute_context: dict | None = None,
    commute_journeys: list | None = None,
    commute_by_kind: dict | None = None,
    phone_output: dict[str, dict[str, str]] | None = None,
) -> list:
    """A scratch directory shaped like a finished week, and the arguments check_week.py takes."""
    checkpoints = []
    commute = {
        "checkpoint": "checkpoint-commute",
        "events_stored": 20,
        "by_kind": {"journey.started": 1} if commute_by_kind is None else commute_by_kind,
        "event_ids": [],
        "journey_events": GOOD_COMMUTE_JOURNEYS if commute_journeys is None else commute_journeys,
        "context": GOOD_COMMUTE_CONTEXT if commute_context is None else commute_context,
    }
    path = root / "checkpoint-commute.json"
    path.write_text(json.dumps(commute), encoding="utf-8")
    checkpoints.append(path)
    for number, context in enumerate(GOOD_CONTEXTS, start=1):
        last = number == 4
        report = {
            "checkpoint": f"checkpoint-{number}",
            "events_stored": stored if last else 0,
            "by_kind": by_kind if last else {},
            "event_ids": event_ids if last else [],
            "meal_events": GOOD_MEALS if last and stored else [],
            "network_events": GOOD_NETWORKS if last and stored else [],
            "focus_events": (GOOD_FOCUS if focus is None else focus) if last and stored else [],
            "audio_events": (GOOD_AUDIO if audio is None else audio) if last and stored else [],
            "journey_events": (GOOD_JOURNEYS if journeys is None else journeys) if last and stored else [],
            "airplane_events": (GOOD_AIRPLANE if airplane is None else airplane) if last and stored else [],
            "place_events": (GOOD_PLACES if places_events is None else places_events)
            if last and stored
            else [],
            "places": (GOOD_PLACE_LIST if places is None else places) if last and stored else [],
            "context": context,
        }
        path = root / f"checkpoint-{number}.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        checkpoints.append(path)
    outputs = phone_output or {}
    for phone in ("kotlin", "swift"):
        for name, text in (outputs.get(phone) or good_phone_output(phone)).items():
            (root / name).write_text(text, encoding="utf-8")
    (root / "job-runs.log").write_text("\n".join(f"t job-ran {n}" for n in range(5)) + "\n")
    joined_line = (
        "A trigger's job was already running; this event joined the run in progress\n"
        if joined
        else "A trigger ran with no join in progress\n"
    )
    (root / "host.log").write_text(joined_line)
    (root / "bodies-kotlin.txt").write_text("\n".join(kotlin) + ("\n" if kotlin else ""))
    (root / "bodies-swift.txt").write_text("\n".join(swift) + ("\n" if swift else ""))
    return [
        str(root),
        *[str(path) for path in checkpoints],
        "--job-log",
        str(root / "job-runs.log"),
        "--host-log",
        str(root / "host.log"),
        "--bodies-kotlin",
        str(root / "bodies-kotlin.txt"),
        "--bodies-swift",
        str(root / "bodies-swift.txt"),
    ]


def run(arguments: list) -> tuple[int, str]:
    finished = subprocess.run(  # noqa: S603 - this repository's own script, fixed path
        [sys.executable, str(CHECK), *arguments], capture_output=True, text=True, timeout=300, check=False
    )
    return finished.returncode, finished.stdout + finished.stderr


def main() -> int:
    failures = 0

    def claim(ok: bool, text: str) -> None:
        nonlocal failures
        print(f"{'PASS' if ok else 'FAIL'}  {text}")
        failures += 0 if ok else 1

    base = Path(tempfile.mkdtemp(prefix="week-checks-", dir=os.environ.get("TMPDIR") or None))

    # A good week passes every check.
    good = base / "good"
    good.mkdir()
    code, output = run(
        build(good, stored=57, by_kind=BY_KIND, event_ids=STORED_IDS, kotlin=[BODY], swift=[BODY])
    )
    claim(code == 0 and "all checks passed" in output, "a good week passes every check")

    # An empty store fails, and the never-stored checks do not pass on nothing.
    empty = base / "empty"
    empty.mkdir()
    code, output = run(build(empty, stored=0, by_kind={}, event_ids=[], kotlin=[BODY], swift=[BODY]))
    claim(code != 0, "an empty store fails the week")
    claim("FAIL  the store holds events at all (0)" in output, "an empty store says so")
    claim(
        "FAIL  never stored: a focus mode the user never shared" in output,
        "the never-stored checks do not pass on nothing",
    )
    claim("FAIL  never stored: the workout" in output, "the second never-stored check does not pass either")

    # Bodies from one phone only fails.
    onesided = base / "onesided"
    onesided.mkdir()
    code, output = run(
        build(onesided, stored=21, by_kind=BY_KIND, event_ids=STORED_IDS, kotlin=[BODY], swift=[])
    )
    claim(code != 0, "bodies from one phone only fails the week")
    claim("FAIL  the swift phone sent bodies (0)" in output, "the empty side is named")
    claim(
        "FAIL  both cores sent the same bodies" in output, "the comparison does not pass with one side empty"
    )

    # And a difference between the two fails.
    differing = base / "differing"
    differing.mkdir()
    code, output = run(
        build(
            differing,
            stored=21,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY.replace("power.connected", "power.disconnected")],
        )
    )
    claim(code != 0 and "FAIL  both cores sent the same bodies" in output, "differing bodies fail the week")

    # A host log with no joined line fails that claim.
    nojoined = base / "nojoined"
    nojoined.mkdir()
    code, output = run(
        build(
            nojoined,
            stored=21,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY],
            joined=False,
        )
    )
    claim(
        code != 0 and "FAIL  the host log records one event joining a run in progress" in output,
        "a host log with no joined line fails the week",
    )

    # A focus label that is a system mode name fails the week; so does an identifier as an audio label.
    leaky = base / "leaky"
    leaky.mkdir()
    leaky_focus = [dict(item) for item in GOOD_FOCUS]
    leaky_focus[0] = {**leaky_focus[0], "label": "mode-deep-work"}
    leaky_audio = [dict(item) for item in GOOD_AUDIO]
    leaky_audio[0] = {**leaky_audio[0], "label": "bt-gym"}
    code, output = run(
        build(
            leaky,
            stored=57,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY],
            focus=leaky_focus,
            audio=leaky_audio,
        )
    )
    claim(
        code != 0 and "FAIL  no system mode name reached the host" in output,
        "a focus label that is a system mode name fails the week",
    )
    claim(
        code != 0 and "FAIL  no device identifier reached the host" in output,
        "an audio label that is an identifier fails the week",
    )

    # A focus or audio event carrying a key the contract does not have fails the week.
    extra = base / "extra"
    extra.mkdir()
    extra_focus = [dict(item) for item in GOOD_FOCUS]
    extra_focus[0] = {**extra_focus[0], "data": {"state": "on", "mode": "deep-work"}}
    extra_audio = [dict(item) for item in GOOD_AUDIO]
    extra_audio[0] = {**extra_audio[0], "data": {"address": "bt-gym"}}
    code, output = run(
        build(
            extra,
            stored=57,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY],
            focus=extra_focus,
            audio=extra_audio,
        )
    )
    claim(
        code != 0 and "FAIL  no focus event carries any key but state" in output,
        "a focus event with a key beyond state fails the week",
    )
    claim(
        code != 0 and "FAIL  no audio event carries any key in its data" in output,
        "an audio event with data fails the week",
    )

    # A journey whose minutes are wrong fails the week, and so does a smaller home area.
    travel = base / "travel"
    travel.mkdir()
    wrong_journey = [dict(item) for item in GOOD_JOURNEYS]
    wrong_journey[1] = {**wrong_journey[1], "data": {"minutes": 45}}
    small_area = [{"label": "home-area", "radius_m": 10000.0, "on": "enter"}]
    code, output = run(
        build(
            travel,
            stored=57,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY],
            journeys=wrong_journey,
            places=small_area,
        )
    )
    claim(
        code != 0 and "FAIL  the bus journey" in output,
        "a journey whose minutes are wrong fails the week",
    )
    claim(
        code != 0 and "FAIL  the host watches the 30 km home area" in output,
        "a home area that is not 30 km fails the week",
    )

    # A body that names a vehicle kind fails the week.
    vehicle = base / "vehicle"
    vehicle.mkdir()
    leaky_body = BODY.replace('"data":{}', '"data":{"vehicle":"bus"}')
    code, output = run(
        build(vehicle, stored=57, by_kind=BY_KIND, event_ids=STORED_IDS, kotlin=[leaky_body], swift=[BODY])
    )
    claim(
        code != 0 and "FAIL  no kotlin body names a vehicle kind" in output,
        "a body that names a vehicle kind fails the week",
    )

    # A commute checkpoint that does not read as travelling fails, as does one taken after the journey ended.
    commute = base / "commute"
    commute.mkdir()
    code, output = run(
        build(
            commute,
            stored=57,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY],
            commute_context={**GOOD_COMMUTE_CONTEXT, "travelling": None},
            commute_by_kind={"journey.started": 1, "journey.ended": 1},
        )
    )
    claim(
        code != 0 and "FAIL  checkpoint commute: travelling is None" in output,
        "a commute checkpoint that does not read as travelling fails the week",
    )
    claim(
        code != 0
        and "FAIL  checkpoint commute: the host held the journey's start and not yet its end" in output,
        "a commute checkpoint taken after the journey ended fails the week",
    )

    # A family the user never shared must stay on the phone: stored, sent, or uncounted all fail.
    leaked_drive = base / "leaked-drive"
    leaked_drive.mkdir()
    drive_body = BODY.replace("power.connected", "drive.started")
    code, output = run(
        build(
            leaked_drive,
            stored=58,
            by_kind={**BY_KIND, "drive.started": 1},
            event_ids=[*STORED_IDS, "1a2b3c4d-5e6f-4a7b-8c9d-1e2f3a4b5c6d"],
            kotlin=[BODY, drive_body],
            swift=[BODY, drive_body],
        )
    )
    claim(
        code != 0 and "FAIL  never stored: a drive the user never shared" in output,
        "a drive stored by the host fails the week",
    )
    claim(
        code != 0 and "FAIL  no kotlin body is a drive event" in output,
        "a drive body that left the phone fails the week",
    )
    uncounted = base / "uncounted"
    uncounted.mkdir()
    silent = {
        name: text.replace("dropped_no_grant=2", "dropped_no_grant=0")
        for name, text in good_phone_output("kotlin").items()
    }
    code, output = run(
        build(
            uncounted,
            stored=57,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY],
            phone_output={"kotlin": silent},
        )
    )
    claim(
        code != 0
        and "FAIL  the kotlin phone's counter says 4 callbacks were not recorded for want of a grant"
        in output,
        "a phone whose counter does not say it dropped the driving callbacks fails the week",
    )
    wrong_family = base / "wrong-family"
    wrong_family.mkdir()
    other = {
        name: text.replace("signals.driving", "signals.food")
        for name, text in good_phone_output("swift").items()
    }
    code, output = run(
        build(
            wrong_family,
            stored=57,
            by_kind=BY_KIND,
            event_ids=STORED_IDS,
            kotlin=[BODY],
            swift=[BODY],
            phone_output={"swift": other},
        )
    )
    claim(
        code != 0
        and "FAIL  the swift phone's consent gate dropped the 4 driving callbacks and nothing else" in output,
        "a phone that dropped some other family fails the week",
    )

    print("all checks passed" if failures == 0 else f"{failures} check(s) failed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
