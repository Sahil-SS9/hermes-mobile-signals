#!/usr/bin/env python3
"""Check the week's own claims, from the host's data and the host's log, and exit non-zero if any fails.

`run-week.sh` calls this at the end, so the week is one command that either proves its own story or
fails loudly.

    python3 check_week.py <scratch> <checkpoint.json>… --job-log <path> --host-log <path> \
        --bodies-kotlin <path> --bodies-swift <path>

Every claim here is one the report makes, so a reviewer can read this file instead of trusting prose:

1. Five checkpoints were recorded, and their phone contexts are the five the week implies. The first is taken
   while the bus is still on its journey: the host has the start and not the end, and reads `travelling` as
   set.
2. The store holds events at all: an empty store passes nothing that follows.
3. Every event the week accepts is stored exactly once, by kind.
4. The driving callbacks — a family the user never shared — were dropped by the phone's own consent gate:
   both phones say so in their own output and counters, no body for them ever left a phone, and the host
   never stored one.
5. The workout whose family was revoked was refused, and never stored.
6. The trigger ran once for each of the four spread-out check-ins and once for the pair a second apart:
   five runs.
7. The host's log never says a trigger's job "does not have", and does say one event joined a run in progress.
8. Both cores sent bodies, and the bodies match byte for byte apart from the event id.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# What the week should leave behind, by kind, if it behaves.
EXPECTED_BY_KIND = {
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
EXPECTED_TOTAL = sum(EXPECTED_BY_KIND.values())  # 57
EXPECTED_JOB_RUNS = 5
NEVER_STORED = {
    "1a2b3c4d-5e6f-4a7b-8c9d-1e2f3a4b5c6d": "a drive the user never shared: the phone dropped it (e02)",
    "2a3b4c5d-6f70-4a8b-8c9d-2e3f4a5b6c7d": "a drive the user never shared: the phone dropped it (e03)",
    "f0617283-3c4d-4f50-8b6c-5d6e7f8091a3": "a drive the user never shared: the phone dropped it (e16)",
    "01728394-4d5e-4061-9c7d-6e7f8091a2b4": "a drive the user never shared: the phone dropped it (e17)",
    "de4f5061-1a2b-4d3e-8f4a-3b4c5d6e7f81": "the workout whose family was revoked on Thursday",
    "56a55643-7c97-4f60-b52e-d6aecb7c139f": "a second breakfast record: grouped into the one meal event",
    "234f414d-088a-4d25-be9e-3a40f3dc0def": "the loss in a network flap: cancelled by the rejoin",
    "7fe88eeb-7ebb-452f-94d1-0414eec05ba1": "the rejoin in a network flap: cancels the held loss",
    "04c34c2c-b5e9-4e41-b7e5-33645a11903f": "a focus mode the user never shared",
    "ceea176f-80bf-4e76-91ad-5575218f08ff": "an audio device the user never listed",
    "618d8882-588a-4e53-95da-f0b6739cad87": "the disconnect in an audio flap: cancelled by the reconnect",
    "ba724c12-76b3-456b-8b2b-638d1376059a": "the reconnect in an audio flap: cancels the held disconnect",
}
EXPECTED_CONTEXTS = {
    "commute": {
        "day_started_at": "2026-12-15T07:10:00+00:00",
        "last_event_at": "2026-12-15T07:50:00+00:00",
        "driving": False,
        "asleep": False,
        "focus": None,
        "audio": None,
        "travelling": {"since": "2026-12-15T07:50:00+00:00"},
        "airplane": False,
    },
    "1": {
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
    "2": {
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
    "3": {
        "day_started_at": "2026-12-17T07:00:00+00:00",
        "last_event_at": "2026-12-18T12:30:00+00:00",
        "last_meal": {"meal": "lunch", "at": "2026-12-18T12:30:00+00:00", "kcal_today": 800},
        "network": None,
        "focus": None,
        "audio": None,
        "travelling": None,
        "airplane": False,
    },
    "4": {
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
}


def main(argv: list[str]) -> int:
    checkpoints: list[Path] = []
    job_log: Path | None = None
    host_log: Path | None = None
    bodies: dict[str, Path | None] = {"kotlin": None, "swift": None}
    index = 2
    while index < len(argv):
        flag = argv[index]
        if flag in ("--job-log", "--host-log", "--bodies-kotlin", "--bodies-swift"):
            value = Path(argv[index + 1])
            if flag == "--job-log":
                job_log = value
            elif flag == "--host-log":
                host_log = value
            elif flag == "--bodies-kotlin":
                bodies["kotlin"] = value
            else:
                bodies["swift"] = value
            index += 2
        else:
            checkpoints.append(Path(flag))
            index += 1

    failures = 0

    def claim(ok: bool, text: str) -> None:
        nonlocal failures
        print(f"{'PASS' if ok else 'FAIL'}  {text}")
        failures += 0 if ok else 1

    scratch = Path(argv[1])

    # 1. five checkpoints, and the contexts the week implies: the first is taken mid-journey
    claim(len(checkpoints) == 5, f"five checkpoints recorded ({len(checkpoints)})")
    reports = []
    for path in checkpoints:
        if path.is_file():
            reports.append(json.loads(path.read_text(encoding="utf-8")))
        else:
            claim(False, f"checkpoint {path.name} exists")
            reports.append({})
    for path, report in zip(checkpoints, reports, strict=False):
        label = path.stem.removeprefix("checkpoint-")
        context = report.get("context") or {}
        for key, value in EXPECTED_CONTEXTS.get(label, {}).items():
            claim(
                context.get(key) == value,
                f"checkpoint {label}: {key} is {context.get(key)!r}, expected {value!r}",
            )
        if label == "commute":
            journey_kinds = sorted(
                item.get("kind") for item in report.get("journey_events") or [] if item.get("kind")
            )
            by_kind = report.get("by_kind") or {}
            claim(
                journey_kinds == ["journey.started"]
                and by_kind.get("journey.started") == 1
                and not by_kind.get("journey.ended"),
                "checkpoint commute: the host held the journey's start and not yet its end "
                f"({journey_kinds})",
            )

    # 2. an empty store passes nothing that follows
    final = reports[-1] if reports else {}
    stored = final.get("events_stored") or 0
    claim(stored > 0, f"the store holds events at all ({stored})")

    # 3-5. the store, by kind, and what must never be there
    claim(
        final.get("by_kind") == EXPECTED_BY_KIND,
        f"the store holds {stored} events, by kind {final.get('by_kind')}",
    )
    claim(stored == EXPECTED_TOTAL, f"exactly {EXPECTED_TOTAL} events stored")
    stored_ids = set(final.get("event_ids") or [])
    for event_id, why in NEVER_STORED.items():
        claim(stored > 0 and event_id not in stored_ids, f"never stored: {why}")

    # 3b. meals and known networks, read from the host's own rows
    meal_events = final.get("meal_events") or []
    claim(
        len(meal_events) == 18, f"the host stored {len(meal_events)} meal events, expected 18 (one per meal)"
    )
    claim(
        bool(meal_events)
        and all(set((item.get("data") or {}).keys()) == {"meal", "kcal_today"} for item in meal_events),
        "no meal event carries any key but meal and kcal_today",
    )
    lunch_days = sorted(
        item["occurred_at"][:10] for item in meal_events if (item.get("data") or {}).get("meal") == "lunch"
    )
    claim(
        len(lunch_days) == 6 and "2026-12-19" not in lunch_days,
        f"lunch was logged on {len(lunch_days)} days, with Saturday skipped ({lunch_days})",
    )
    network_events = final.get("network_events") or []
    expected_networks = sorted(
        [
            ("network.joined", "home"),
            ("network.lost", "home"),
            ("network.joined", "office"),
            ("network.lost", "office"),
            ("network.joined", "home"),
        ]
    )
    observed_networks = sorted((item.get("kind"), item.get("label")) for item in network_events)
    claim(
        observed_networks == expected_networks,
        f"the host stored the home and office network changes, flap excluded ({observed_networks})",
    )
    claim(
        all(item.get("label") in ("home", "office") for item in network_events),
        "no network identifier reached the host: every label is the user's name",
    )

    # 3c. focus modes and audio devices, read from the host's own rows
    focus_events = final.get("focus_events") or []
    expected_focus = sorted(
        [
            ("focus.changed", "work", "on", "2026-12-14T09:10:00+00:00"),
            ("focus.changed", "work", "off", "2026-12-14T17:00:00+00:00"),
            ("focus.changed", "work", "on", "2026-12-15T09:10:00+00:00"),
            ("focus.changed", "work", "off", "2026-12-16T08:00:00+00:00"),
            ("focus.changed", "sleep", "on", "2026-12-17T23:00:00+00:00"),
            ("focus.changed", "sleep", "off", "2026-12-18T06:30:00+00:00"),
        ]
    )
    observed_focus = sorted(
        (
            item.get("kind"),
            item.get("label"),
            (item.get("data") or {}).get("state"),
            item.get("occurred_at"),
        )
        for item in focus_events
    )
    claim(len(focus_events) == 6, f"the host stored {len(focus_events)} focus changes, expected 6")
    claim(
        observed_focus == expected_focus,
        f"the host stored the work and sleep focus changes ({observed_focus})",
    )
    claim(
        bool(focus_events)
        and all(set((item.get("data") or {}).keys()) == {"state"} for item in focus_events),
        "no focus event carries any key but state",
    )
    claim(
        all(item.get("label") in ("work", "sleep") for item in focus_events),
        "no system mode name reached the host: every label is the user's name",
    )
    audio_events = final.get("audio_events") or []
    expected_audio = sorted(
        [
            ("audio.connected", "gym-headphones", "2026-12-15T14:55:00+00:00"),
            ("audio.disconnected", "gym-headphones", "2026-12-15T16:30:00+00:00"),
            ("audio.connected", "gym-headphones", "2026-12-17T18:55:00+00:00"),
            ("audio.disconnected", "gym-headphones", "2026-12-17T20:30:00+00:00"),
            ("audio.connected", "gym-headphones", "2026-12-20T10:55:00+00:00"),
        ]
    )
    observed_audio = sorted(
        (item.get("kind"), item.get("label"), item.get("occurred_at")) for item in audio_events
    )
    claim(len(audio_events) == 5, f"the host stored {len(audio_events)} audio device changes, expected 5")
    claim(
        observed_audio == expected_audio,
        f"the host stored the gym-headphones changes, flap excluded ({observed_audio})",
    )
    claim(
        bool(audio_events) and all((item.get("data") or {}) == {} for item in audio_events),
        "no audio event carries any key in its data",
    )
    claim(
        all(item.get("label") == "gym-headphones" for item in audio_events),
        "no device identifier reached the host: every label is the user's name",
    )

    # 3d. travel, and the 30 km home area, read from the host's own rows
    journey_events = final.get("journey_events") or []
    observed_journeys = sorted(
        (item.get("kind"), item.get("occurred_at"), (item.get("data") or {}).get("minutes"))
        for item in journey_events
    )
    expected_journeys = sorted(
        [
            ("journey.started", "2026-12-15T07:50:00+00:00", None),
            ("journey.ended", "2026-12-15T08:20:00+00:00", 30),
        ]
    )
    claim(len(journey_events) == 2, f"the host stored {len(journey_events)} journey events, expected 2")
    claim(
        observed_journeys == expected_journeys,
        f"the bus journey, with the station stop joined and the car hop dropped ({observed_journeys})",
    )
    aircraft_events = final.get("airplane_events") or []
    observed_airplane = sorted(
        (item.get("kind"), (item.get("data") or {}).get("state"), item.get("occurred_at"))
        for item in aircraft_events
    )
    expected_airplane = sorted(
        [
            ("airplane.changed", "on", "2026-12-17T05:30:00+00:00"),
            ("airplane.changed", "off", "2026-12-17T08:00:00+00:00"),
        ]
    )
    claim(
        len(aircraft_events) == 2,
        f"the host stored {len(aircraft_events)} airplane mode changes, expected 2",
    )
    claim(
        observed_airplane == expected_airplane,
        f"the flight day's airplane mode, and the quick toggle dropped ({observed_airplane})",
    )
    place_events = final.get("place_events") or []
    observed_places = sorted(
        (item.get("kind"), item.get("label"), item.get("occurred_at")) for item in place_events
    )
    expected_places = sorted(
        [
            ("place.left", "home-area", "2026-12-18T06:00:00+00:00"),
            ("place.arrived", "home-area", "2026-12-20T17:00:00+00:00"),
        ]
    )
    claim(len(place_events) == 2, f"the host stored {len(place_events)} place events, expected 2")
    claim(
        observed_places == expected_places,
        f"the home area left and re-entered ({observed_places})",
    )
    places = final.get("places") or []
    claim(
        any(place.get("label") == "home-area" and place.get("radius_m") == 30000 for place in places),
        f"the host watches the 30 km home area ({places})",
    )

    # 3e. a family the user never shared stays on the phone: both phones' own output and counters say so
    for phone in ("kotlin", "swift"):
        outputs = sorted(scratch.glob(f"phase-{phone}-*.txt"))
        texts = [path.read_text(encoding="utf-8", errors="replace") for path in outputs]
        dropped_lines = [line for text in texts for line in text.splitlines() if line.startswith("DROPPED ")]
        counted = sum(int(found) for text in texts for found in re.findall(r"dropped_no_grant=(\d+)", text))
        claim(bool(outputs), f"the {phone} phone's output was kept ({len(outputs)} phases)")
        claim(
            len(dropped_lines) == 4
            and all("drive." in line and "signals.driving" in line for line in dropped_lines),
            f"the {phone} phone's consent gate dropped the 4 driving callbacks and nothing else "
            f"({len(dropped_lines)} DROPPED lines)",
        )
        claim(
            counted == 4,
            f"the {phone} phone's counter says 4 callbacks were not recorded for want of a grant "
            f"(dropped_no_grant {counted})",
        )

    # 6. the trigger's runs
    runs = 0
    if job_log and job_log.is_file():
        runs = sum(1 for line in job_log.read_text(encoding="utf-8").splitlines() if "job-ran" in line)
    claim(runs == EXPECTED_JOB_RUNS, f"the trigger ran {runs} times, expected {EXPECTED_JOB_RUNS}")

    # 7. what the host said about the trigger
    host_text = ""
    if host_log and host_log.is_file():
        host_text = host_log.read_text(encoding="utf-8", errors="replace")
    claim("does not have" not in host_text, "the host log never says a trigger's job does not exist")
    claim(
        "joined the run in progress" in host_text, "the host log records one event joining a run in progress"
    )

    # 8. both cores sent bodies, and the bodies match
    lines = {}
    for name, path in bodies.items():
        text = path.read_text(encoding="utf-8") if path and path.is_file() else ""
        lines[name] = [line for line in text.splitlines() if line.strip()]
        claim(bool(lines[name]), f"the {name} phone sent bodies ({len(lines[name])})")
    claim(
        bool(lines["kotlin"]) and lines["kotlin"] == lines["swift"],
        f"both cores sent the same bodies byte for byte ({len(lines['kotlin'])} lines)",
    )

    # 8b. the driving callbacks never left either phone
    for name in ("kotlin", "swift"):
        drives = [line for line in lines[name] if '"kind":"drive.' in line]
        claim(
            not drives,
            f"no {name} body is a drive event: the family the user never shared stayed on the phone "
            f"({len(drives)})",
        )

    # 9. nothing in any body says what kind of vehicle the journey was (T6-08)
    vehicle_words = ("automotive", "in_vehicle", "vehicle", "bicycle", "bus", "train", "tram", "car")
    for name in ("kotlin", "swift"):
        leaked = [word for word in vehicle_words if any(word in line for line in lines[name])]
        claim(not leaked, f"no {name} body names a vehicle kind or a platform activity ({leaked})")
    leaked_host = [
        word for word in vehicle_words if re.search(rf"\b{word}\b", host_text, re.IGNORECASE) is not None
    ]
    claim(not leaked_host, f"the host's own log names no vehicle kind or platform activity ({leaked_host})")

    print("all checks passed" if failures == 0 else f"{failures} check(s) failed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
