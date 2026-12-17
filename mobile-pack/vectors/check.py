#!/usr/bin/env python3
"""Check the shared vectors against the contract in ../APP-CONTRACT-SIGNALS.md.

Run it on the vectors as they are, or on a copy:

    python3 mobile-pack/vectors/check.py            # the directory this file is in
    python3 mobile-pack/vectors/check.py <dir>      # a copy, for the T1-07 test

It exits 0 when every vector agrees with the document, and 1 with a line naming the case that does not.
It is a second implementation of the rules on purpose: the Kotlin and Swift cores are two more, and the
vectors only mean something while all three agree.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------------------------------
# The contract's own tables (APP-CONTRACT-SIGNALS.md sections 2 and 4)
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Kind:
    wire: str
    family: str
    feature: str
    label_required: bool
    data_keys: tuple[str, ...]


KINDS: dict[str, Kind] = {
    "power.connected": Kind("power.connected", "signals.power", "signals.power", False, ()),
    "power.disconnected": Kind("power.disconnected", "signals.power", "signals.power", False, ()),
    "day.started": Kind("day.started", "signals.rhythm", "signals.rhythm", False, ("source",)),
    "sleep.ended": Kind("sleep.ended", "signals.health", "signals.health", False, ("minutes",)),
    "workout.ended": Kind(
        "workout.ended", "signals.health", "signals.health", False, ("activity", "minutes")
    ),
    "meal.logged": Kind("meal.logged", "signals.food", "signals.food", False, ("meal", "kcal_today")),
    "network.joined": Kind("network.joined", "signals.network", "signals.network", True, ()),
    "network.lost": Kind("network.lost", "signals.network", "signals.network", True, ()),
    "focus.changed": Kind("focus.changed", "signals.focus", "signals.focus", True, ("state",)),
    "audio.connected": Kind("audio.connected", "signals.devices", "signals.devices", True, ()),
    "audio.disconnected": Kind("audio.disconnected", "signals.devices", "signals.devices", True, ()),
    "journey.started": Kind("journey.started", "signals.travel", "signals.travel", False, ()),
    "journey.ended": Kind("journey.ended", "signals.travel", "signals.travel", False, ("minutes",)),
    "airplane.changed": Kind("airplane.changed", "signals.travel", "signals.travel", False, ("state",)),
    "drive.started": Kind("drive.started", "signals.driving", "signals.driving", False, ()),
    "drive.ended": Kind("drive.ended", "signals.driving", "signals.driving", False, ()),
    "checkin.tapped": Kind("checkin.tapped", "signals.taps", "signals.taps", True, ()),
    "tag.tapped": Kind("tag.tapped", "signals.taps", "signals.taps", True, ()),
    "place.arrived": Kind("place.arrived", "location.geofence", "geofences", True, ()),
    "place.left": Kind("place.left", "location.geofence", "geofences", True, ()),
}

ACTIVITIES = ("run", "walk", "cycle", "swim", "strength", "hiit", "yoga", "other")
SOURCES = ("unlock", "alarm")
MEALS = ("breakfast", "lunch", "dinner", "snack", "unknown")
STATES = ("on", "off")

BODY_KEYS = ("kind", "event_id", "occurred_at", "label", "data")

# Per kind, per hour. APP-CONTRACT-SIGNALS.md section 7.
RATE_LIMITS = {
    "power.connected": 30,
    "power.disconnected": 30,
    "drive.started": 20,
    "drive.ended": 20,
    "network.joined": 20,
    "network.lost": 20,
    "focus.changed": 20,
    "audio.connected": 20,
    "audio.disconnected": 20,
    "journey.started": 20,
    "journey.ended": 20,
    "airplane.changed": 20,
    "checkin.tapped": 60,
    "tag.tapped": 60,
    "day.started": 10,
    "sleep.ended": 10,
    "workout.ended": 10,
    "meal.logged": 10,
    "place.arrived": 10,
    "place.left": 10,
}

OUTBOX_LIMIT = 500
OLD_EVENT_MS = 7 * 86400 * 1000
RATE_WINDOW_MS = 3600 * 1000
BASE_SECONDS = (30, 60, 120, 300, 900, 1800, 3600)
PUMP_LIMIT = 1000

COUNTERS = (
    "accepted",
    "duplicate",
    "rejected",
    "grantDropped",
    "rateLimited",
    "droppedOld",
    "droppedFull",
    "pairingRefused",
    "failed",
    "held",
    "notRecordedNoGrant",
    "recorded",
)

# --------------------------------------------------------------------------------------------------
# Time, without a date library (the cores do the same arithmetic)
# --------------------------------------------------------------------------------------------------


def days_from_civil(year: int, month: int, day: int) -> int:
    """Days since 1970-01-01, proleptic Gregorian. Howard Hinnant's algorithm, as both cores have it."""
    year -= month <= 2
    era = (year if year >= 0 else year - 399) // 400
    yoe = year - era * 400
    doy = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def days_in_month(year: int, month: int) -> int:
    if month == 2:
        leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
        return 29 if leap else 28
    return 30 if month in (4, 6, 9, 11) else 31


def parse_rfc3339(text: str) -> int | None:
    """Epoch milliseconds for an RFC 3339 timestamp with an offset and no fraction, or None."""
    if not isinstance(text, str) or len(text) < 20:
        return None
    if text[4] != "-" or text[7] != "-" or text[10] not in "Tt" or text[13] != ":" or text[16] != ":":
        return None
    digits = (text[0:4], text[5:7], text[8:10], text[11:13], text[14:16], text[17:19])
    if not all(part.isdigit() and part.isascii() for part in digits):
        return None
    year, month, day, hour, minute, second = (int(part) for part in digits)
    if not 1 <= month <= 12 or not 1 <= day <= days_in_month(year, month):
        return None
    if hour > 23 or minute > 59 or second > 59:
        return None
    rest = text[19:]
    if rest in ("Z", "z"):
        offset = 0
    elif len(rest) == 6 and rest[0] in "+-" and rest[3] == ":":
        if not (rest[1:3].isdigit() and rest[4:6].isdigit()):
            return None
        off_hour, off_minute = int(rest[1:3]), int(rest[4:6])
        if off_hour > 23 or off_minute > 59:
            return None
        offset = (off_hour * 60 + off_minute) * 60
        if rest[0] == "-":
            offset = -offset
    else:
        return None
    seconds = days_from_civil(year, month, day) * 86400 + hour * 3600 + minute * 60 + second - offset
    return seconds * 1000


def format_rfc3339(milliseconds: int) -> str:
    """RFC 3339 in UTC, seconds precision, for the times the vectors show."""
    seconds = milliseconds // 1000
    days, rest = divmod(seconds, 86400)
    # civil_from_days
    z = days + 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    year = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + (3 if mp < 10 else -9)
    year += month <= 2
    hour, rest = divmod(rest, 3600)
    minute, second = divmod(rest, 60)
    return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}+00:00"


# --------------------------------------------------------------------------------------------------
# The event body (APP-CONTRACT-SIGNALS.md section 4)
# --------------------------------------------------------------------------------------------------


def valid_uuid4(text: Any) -> bool:
    if not isinstance(text, str) or len(text) != 36:
        return False
    if text[8] != "-" or text[13] != "-" or text[18] != "-" or text[23] != "-":
        return False
    for index, character in enumerate(text):
        if index in (8, 13, 18, 23):
            continue
        if character not in "0123456789abcdef":
            return False
    return text[14] == "4" and text[19] in "89ab"


def valid_label(text: Any) -> bool:
    if not isinstance(text, str) or not 1 <= len(text) <= 32:
        return False
    if not (text[0].isascii() and (text[0].isdigit() or "a" <= text[0] <= "z")):
        return False
    return all(
        (character.isascii() and character.isdigit()) or ("a" <= character <= "z") or character == "-"
        for character in text
    )


def canonical_json(event: dict[str, Any]) -> str:
    """The exact bytes both cores send: compact, keys in the contract's order."""
    kind = KINDS[event["kind"]]
    parts = [
        '"kind":' + json.dumps(event["kind"]),
        '"event_id":' + json.dumps(event["event_id"]),
        '"occurred_at":' + json.dumps(event["occurred_at"]),
        '"label":' + json.dumps(event["label"]),
    ]
    data = event["data"]
    keys = [key for key in kind.data_keys]
    data_parts = [json.dumps(key) + ":" + json.dumps(data[key]) for key in keys]
    parts.append('"data":{' + ",".join(data_parts) + "}")
    return "{" + ",".join(parts) + "}"


def is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def build_event(body: Any) -> tuple[dict[str, Any] | None, str | None]:
    """The event, or the name of the field to blame. APP-CONTRACT-SIGNALS.md section 8.2."""
    if not isinstance(body, dict):
        return None, "body"
    for key in BODY_KEYS:
        if key not in body:
            return None, key
    kind = body["kind"]
    if not isinstance(kind, str) or kind not in KINDS:
        return None, "kind"
    for key in sorted(body):
        if key not in BODY_KEYS:
            return None, key
    event_id = body["event_id"]
    if not valid_uuid4(event_id):
        return None, "event_id"
    occurred_at = body["occurred_at"]
    if parse_rfc3339(occurred_at) is None:
        return None, "occurred_at"
    definition = KINDS[kind]
    label = body["label"]
    if definition.label_required:
        if not valid_label(label):
            return None, "label"
    elif label is not None:
        return None, "label"
    data = body["data"]
    if not isinstance(data, dict):
        return None, "data"
    for key in sorted(data):
        if key not in definition.data_keys:
            return None, "data." + key
    for key in definition.data_keys:
        if key not in data:
            return None, "data." + key
    refusal = validate_data(kind, data)
    if refusal is not None:
        return None, refusal
    return {
        "kind": kind,
        "event_id": event_id,
        "occurred_at": occurred_at,
        "label": label,
        "data": data,
    }, None


def validate_data(kind: str, data: dict[str, Any]) -> str | None:
    if kind == "day.started":
        if data["source"] not in SOURCES:
            return "data.source"
    elif kind == "sleep.ended":
        minutes = data["minutes"]
        if not is_integer(minutes) or not 0 <= minutes <= 1440:
            return "data.minutes"
    elif kind == "workout.ended":
        if data["activity"] not in ACTIVITIES:
            return "data.activity"
        minutes = data["minutes"]
        if not is_integer(minutes) or not 1 <= minutes <= 600:
            return "data.minutes"
    elif kind == "meal.logged":
        if data["meal"] not in MEALS:
            return "data.meal"
        kcal = data["kcal_today"]
        if kcal is not None and (not is_integer(kcal) or not 0 <= kcal <= 20000):
            return "data.kcal_today"
    elif kind == "focus.changed":
        if data["state"] not in STATES:
            return "data.state"
    elif kind == "journey.ended":
        minutes = data["minutes"]
        if not is_integer(minutes) or not 5 <= minutes <= 1440:
            return "data.minutes"
    elif kind == "airplane.changed":
        if data["state"] not in STATES:
            return "data.state"
    return None


# --------------------------------------------------------------------------------------------------
# The backoff (APP-CONTRACT-SIGNALS.md section 8.3)
# --------------------------------------------------------------------------------------------------

MASK64 = (1 << 64) - 1


class SplitMix64:
    def __init__(self, seed: int) -> None:
        self.state = seed & MASK64

    def next(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)


def base_seconds(failures: int) -> int:
    return BASE_SECONDS[min(max(failures, 1), len(BASE_SECONDS)) - 1]


def jittered_delay_ms(generator: SplitMix64, failures: int) -> int:
    base_ms = base_seconds(failures) * 1000
    permille = (200 * (generator.next() >> 11)) >> 53
    return base_ms + (base_ms * permille) // 1000


def delay_for_failure(seed: int, failures: int) -> int:
    """The wait before failure number `failures`, from a sender started with this seed."""
    generator = SplitMix64(seed)
    delay = 0
    for step in range(1, failures + 1):
        delay = jittered_delay_ms(generator, step)
    return delay


# --------------------------------------------------------------------------------------------------
# The outbox and the sender (APP-CONTRACT-SIGNALS.md sections 5 to 7)
# --------------------------------------------------------------------------------------------------

DELETE = "delete"
DELETE_DUPLICATE = "delete_duplicate"
DELETE_REJECTED = "delete_rejected"
DELETE_FAMILY = "delete_family"
STOP_PAIRING = "stop_pairing"
HOLD = "hold"
RETRY_AFTER = "retry_after"
RETRY_BACKOFF = "retry_backoff"


@dataclass
class Answer:
    status: int
    body: Any = None
    retry_after: int | None = None


def answer_for_duplicate(body: Any) -> bool:
    """A host may say accepted twice, or duplicate as a status of its own."""
    if not isinstance(body, dict):
        return False
    return body.get("status") == "duplicate" or body.get("duplicate") is True


def answer_for_place_hold(body: Any) -> bool:
    return isinstance(body, dict) and body.get("reason") == "not_confirmed"


def decide(status: int, body: Any, kind: str, retry_after: int | None = None) -> str:
    """The outbox action for one answer, before counters and timing."""
    if status == 200:
        if not isinstance(body, dict):
            return RETRY_BACKOFF
        if body.get("status") == "accepted":
            return DELETE_DUPLICATE if answer_for_duplicate(body) else DELETE
        if body.get("status") == "duplicate":
            return DELETE_DUPLICATE
        return RETRY_BACKOFF
    if status == 422:
        return DELETE_REJECTED
    if status == 403:
        return DELETE_FAMILY
    if status == 401:
        return STOP_PAIRING
    if status == 409:
        return HOLD if kind.startswith("place.") and answer_for_place_hold(body) else RETRY_BACKOFF
    if status == 429:
        return RETRY_AFTER if retry_after is not None else RETRY_BACKOFF
    return RETRY_BACKOFF


@dataclass
class Held:
    event: dict[str, Any]
    occurred_ms: int
    held: bool = False


@dataclass
class Consent:
    granted: set[str] = field(default_factory=set)
    features: set[str] = field(default_factory=set)

    def allows(self, kind: str) -> bool:
        definition = KINDS[kind]
        return definition.family in self.granted and definition.feature in self.features

    def revoke(self, family: str) -> None:
        self.granted.discard(family)
        self.features.discard(family)


@dataclass
class SenderConfig:
    outbox_limit: int = OUTBOX_LIMIT
    rate_limits: dict[str, int] = field(default_factory=lambda: dict(RATE_LIMITS))


@dataclass
class Simulator:
    seed: int
    consent: Consent
    config: SenderConfig = field(default_factory=SenderConfig)
    now_ms: int = 0
    online: bool = True
    paused: bool = False
    sending: bool = False
    failures: int = 0
    next_attempt_ms: int = 0
    events: list[Held] = field(default_factory=list)
    recorded_by_kind: dict[str, list[int]] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=lambda: dict.fromkeys(COUNTERS, 0))
    answers: list[Answer] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    generator: SplitMix64 = field(init=False)

    def __post_init__(self) -> None:
        self.generator = SplitMix64(self.seed)

    # -- recording -----------------------------------------------------------------------------

    def record(self, event: dict[str, Any]) -> None:
        kind = event["kind"]
        if not self.consent.allows(kind):
            self.counters["notRecordedNoGrant"] += 1
            return
        self.sweep()
        occurred_ms = parse_rfc3339(event["occurred_at"])
        assert occurred_ms is not None
        if occurred_ms < self.now_ms - OLD_EVENT_MS:
            self.counters["droppedOld"] += 1
            return
        seen = self.recorded_by_kind.setdefault(kind, [])
        cutoff = self.now_ms - RATE_WINDOW_MS
        seen[:] = [time for time in seen if time > cutoff]
        if len(seen) >= self.config.rate_limits.get(kind, 10):
            self.counters["rateLimited"] += 1
            return
        if len(self.events) >= self.config.outbox_limit:
            self.drop_noisiest()
        self.events.append(Held(event, occurred_ms))
        self.events.sort(key=lambda held: (held.occurred_ms, held.event["event_id"]))
        seen.append(self.now_ms)
        self.counters["recorded"] += 1
        if not self.paused:
            self.next_attempt_ms = self.now_ms

    def drop_noisiest(self) -> None:
        counts: dict[str, int] = {}
        oldest: dict[str, int] = {}
        for held in self.events:
            kind = held.event["kind"]
            counts[kind] = counts.get(kind, 0) + 1
            oldest.setdefault(kind, held.occurred_ms)
        kind = sorted(counts, key=lambda name: (-counts[name], oldest[name], name))[0]
        for index, held in enumerate(self.events):
            if held.event["kind"] == kind:
                del self.events[index]
                self.counters["droppedFull"] += 1
                return

    def sweep(self) -> None:
        keep = []
        for held in self.events:
            if held.occurred_ms < self.now_ms - OLD_EVENT_MS:
                self.counters["droppedOld"] += 1
            else:
                keep.append(held)
        self.events = keep

    # -- sending -------------------------------------------------------------------------------

    def next_sendable(self) -> Held | None:
        for held in self.events:
            if not held.held:
                return held
        return None

    def pump(self) -> None:
        if self.paused or not self.online or self.sending:
            return
        self.sending = True
        try:
            for _ in range(PUMP_LIMIT):
                self.sweep()
                if self.now_ms < self.next_attempt_ms:
                    return
                head = self.next_sendable()
                if head is None:
                    return
                answer = self.answers.pop(0) if self.answers else Answer(200, {"status": "accepted"})
                action = self.apply(head, answer)
                self.requests.append(
                    {
                        "event_id": head.event["event_id"],
                        "at": format_rfc3339(self.now_ms),
                        "status": answer.status,
                        "action": action,
                    }
                )
                if self.paused or self.now_ms < self.next_attempt_ms:
                    return
            raise AssertionError("a pump did not settle in 1000 sends")
        finally:
            self.sending = False

    def apply(self, head: Held, answer: Answer) -> str:
        action = decide(answer.status, answer.body, head.event["kind"], answer.retry_after)
        if action == DELETE:
            self.remove(head)
            self.counters["accepted"] += 1
            self.succeed()
        elif action == DELETE_DUPLICATE:
            self.remove(head)
            self.counters["duplicate"] += 1
            self.succeed()
        elif action == DELETE_REJECTED:
            self.remove(head)
            self.counters["rejected"] += 1
            self.succeed()
        elif action == DELETE_FAMILY:
            family = KINDS[head.event["kind"]].family
            kept = [held for held in self.events if KINDS[held.event["kind"]].family != family]
            self.counters["grantDropped"] += len(self.events) - len(kept)
            self.events = kept
            self.consent.revoke(family)
            self.succeed()
        elif action == STOP_PAIRING:
            self.paused = True
            self.counters["pairingRefused"] += 1
        elif action == HOLD:
            head.held = True
            self.counters["held"] += 1
            self.next_attempt_ms = self.now_ms
        elif action == RETRY_AFTER:
            self.failures += 1
            if answer.retry_after is None:
                self.next_attempt_ms = self.now_ms + jittered_delay_ms(self.generator, self.failures)
            else:
                self.next_attempt_ms = self.now_ms + answer.retry_after * 1000
        else:
            self.failures += 1
            self.next_attempt_ms = self.now_ms + jittered_delay_ms(self.generator, self.failures)
            self.counters["failed"] += 1
        return action

    def remove(self, head: Held) -> None:
        self.events = [held for held in self.events if held is not head]

    def succeed(self) -> None:
        self.failures = 0
        self.next_attempt_ms = self.now_ms

    # -- notifications the platform sends the core ---------------------------------------------

    def set_online(self, online: bool) -> None:
        self.online = online
        if online and not self.paused:
            self.next_attempt_ms = self.now_ms

    def foreground(self) -> None:
        if not self.paused:
            self.next_attempt_ms = self.now_ms

    def place_confirmed(self) -> None:
        for held in self.events:
            held.held = False
        if not self.paused:
            self.next_attempt_ms = self.now_ms

    def resume_after_pairing(self) -> None:
        self.paused = False
        self.failures = 0
        self.next_attempt_ms = self.now_ms


# --------------------------------------------------------------------------------------------------
# The four checks
# --------------------------------------------------------------------------------------------------


class Failures:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def fail(self, where: str, detail: str) -> None:
        self.lines.append(f"{where}: {detail}")

    def __bool__(self) -> bool:
        return bool(self.lines)


def load(path: Path, problems: Failures) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.fail(path.name, "missing")
    except json.JSONDecodeError as error:
        problems.fail(path.name, f"not JSON: {error}")
    return None


def check_events(document: Any, problems: Failures) -> None:
    if not isinstance(document, dict):
        problems.fail("events.json", "not an object")
        return
    kinds = document.get("kinds")
    expected = {name: list(definition.data_keys) for name, definition in KINDS.items()}
    if kinds != expected:
        problems.fail("events.json", f"kinds table differs from the contract: {kinds!r} against {expected!r}")
    cases = document.get("cases")
    if not isinstance(cases, list) or not cases:
        problems.fail("events.json", "no cases")
        return
    for case in cases:
        where = f"events.json {case.get('id', '<no id>')}"
        expected_result = case.get("expect", {})
        event, refusal = build_event(case.get("body"))
        if expected_result.get("build") is True:
            if event is None:
                problems.fail(where, f"refused with {refusal!r}, expected to build")
                continue
            sent = canonical_json(event)
            if sent != expected_result.get("json"):
                problems.fail(where, f"built {sent} but the vector says {expected_result.get('json')}")
        elif expected_result.get("build") is False:
            if event is not None:
                problems.fail(where, "built, expected refusal")
            elif refusal != expected_result.get("refuse"):
                problems.fail(where, f"refused {refusal!r}, expected {expected_result.get('refuse')!r}")
        else:
            problems.fail(where, "expect.build must be true or false")


def check_responses(document: Any, problems: Failures) -> None:
    if not isinstance(document, dict):
        problems.fail("responses.json", "not an object")
        return
    cases = document.get("cases")
    if not isinstance(cases, list) or not cases:
        problems.fail("responses.json", "no cases")
        return
    for case in cases:
        where = f"responses.json {case.get('id', '<no id>')}"
        kind = case.get("kind", "power.connected")
        if kind not in KINDS:
            problems.fail(where, f"unknown kind {kind!r}")
            continue
        status = case.get("status")
        expected_result = case.get("expect", {})
        action = decide(status, case.get("body"), kind, case.get("retry_after"))
        if action != expected_result.get("action"):
            problems.fail(where, f"action {action!r}, expected {expected_result.get('action')!r}")
            continue
        if action == RETRY_BACKOFF:
            failures = expected_result.get("failure")
            if not is_integer(failures) or failures < 1:
                problems.fail(where, "retry_backoff needs the failure number it is")
                continue
            base = base_seconds(failures) * 1000
            delay = delay_for_failure(int(case.get("seed", document.get("seed", 0))), failures)
            if not base <= delay < base + base // 5 + 1:
                problems.fail(where, f"backoff {delay} ms is not within a fifth of {base} ms")
        if action == RETRY_AFTER and not is_integer(expected_result.get("wait_seconds")):
            problems.fail(where, "retry_after needs wait_seconds")


def check_backoff(document: Any, problems: Failures) -> None:
    if not isinstance(document, dict):
        problems.fail("backoff.json", "not an object")
        return
    cases = document.get("cases")
    if not isinstance(cases, list) or not cases:
        problems.fail("backoff.json", "no cases")
        return
    default_seed = document.get("seed")
    for case in cases:
        where = f"backoff.json {case.get('id', '<no id>')}"
        failures = case.get("failures")
        if not is_integer(failures) or failures < 1:
            problems.fail(where, "failures must be a positive integer")
            continue
        if case.get("base_seconds") != base_seconds(failures):
            problems.fail(where, f"base {case.get('base_seconds')!r}, expected {base_seconds(failures)}")
        seed = case.get("seed", default_seed)
        if not is_integer(seed):
            problems.fail(where, "no seed")
            continue
        delay = delay_for_failure(int(seed), failures)
        if delay != case.get("delay_ms"):
            problems.fail(where, f"delay {delay} ms, vector says {case.get('delay_ms')}")
        base = base_seconds(failures) * 1000
        if not base <= delay < base + base // 5 + 1:
            problems.fail(where, f"{delay} ms is not within a fifth of {base} ms")
    ladder = document.get("ladder_seconds")
    if ladder != list(BASE_SECONDS):
        problems.fail("backoff.json", f"ladder {ladder!r}, expected {list(BASE_SECONDS)!r}")


def check_mappers(document: Any, problems: Failures) -> None:
    """The meal and network mapper cases: their shapes against the contract (T4-02 and T4-03)."""
    if not isinstance(document, dict):
        problems.fail("mappers.json", "not an object")
        return
    seen_ids: set[str] = set()
    meal_cases = document.get("meal_cases")
    network_cases = document.get("network_cases")
    if not isinstance(meal_cases, list) or not meal_cases:
        problems.fail("mappers.json", "no meal cases")
        meal_cases = []
    if not isinstance(network_cases, list) or not network_cases:
        problems.fail("mappers.json", "no network cases")
        network_cases = []

    def case_id(case: Any, where: str) -> str | None:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
            problems.fail(where, "no id")
            return None
        if case["id"] in seen_ids:
            problems.fail(where, f"duplicate id {case['id']!r}")
        seen_ids.add(case["id"])
        return case["id"]

    def check_event(event: Any, where: str, kind_ok: tuple[str, ...], label_ok: bool) -> None:
        if not isinstance(event, dict):
            problems.fail(where, "event is not an object")
            return
        if set(event) != {"kind", "label", "occurred_at", "data"}:
            problems.fail(where, f"event keys {sorted(event)!r}")
            return
        if event["kind"] not in kind_ok:
            problems.fail(where, f"kind {event['kind']!r}")
        if parse_rfc3339(event.get("occurred_at")) is None:
            problems.fail(where, "event has no valid occurred_at")
        if label_ok:
            if not valid_label(event.get("label")):
                problems.fail(where, f"label {event.get('label')!r}")
        elif event.get("label") is not None:
            problems.fail(where, "a meal event must carry no label")

    meal_has_rounding = False
    meal_has_cap = False
    for case in meal_cases:
        key = case_id(case, "mappers.json meal case")
        where = f"mappers.json meal {key or '<no id>'}"
        if key is None:
            continue
        steps = case.get("steps")
        expect = case.get("expect")
        if not isinstance(steps, list) or not steps or not isinstance(expect, list):
            problems.fail(where, "steps and expect must be lists")
            continue
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                problems.fail(where, f"step {index} is not an object")
                continue
            operation = step.get("op")
            if operation == "flush":
                continue
            if operation != "record":
                problems.fail(where, f"step {index} has unknown op {operation!r}")
                continue
            if step.get("meal") not in MEALS:
                problems.fail(where, f"step {index} meal {step.get('meal')!r}")
            if parse_rfc3339(step.get("occurred_at")) is None:
                problems.fail(where, f"step {index} has no valid occurred_at")
            kcal = step.get("kilocalories")
            if kcal is not None and (isinstance(kcal, bool) or not isinstance(kcal, (int, float))):
                problems.fail(where, f"step {index} kilocalories {kcal!r}")
            if "food_name" in step and not isinstance(step["food_name"], str):
                problems.fail(where, f"step {index} food_name is not text")
        for index, event in enumerate(expect):
            check_event(event, f"{where} expect[{index}]", ("meal.logged",), False)
            if not isinstance(event, dict):
                continue
            data = event.get("data")
            if not isinstance(data, dict) or set(data) != {"meal", "kcal_today"}:
                problems.fail(where, f"expect[{index}] data keys {data!r}")
                continue
            if data.get("meal") not in MEALS:
                problems.fail(where, f"expect[{index}] meal {data.get('meal')!r}")
            kcal = data.get("kcal_today")
            if kcal is not None and (not is_integer(kcal) or not 0 <= kcal <= 20000):
                problems.fail(where, f"expect[{index}] kcal_today {kcal!r}")
            if kcal == 799:
                meal_has_rounding = True
            if kcal == 20000:
                meal_has_cap = True
        for step in steps:
            if isinstance(step, dict) and step.get("kilocalories") == 799.9:
                meal_has_rounding = True

    network_has_late_rejoin = False
    for case in network_cases:
        key = case_id(case, "mappers.json network case")
        where = f"mappers.json network {key or '<no id>'}"
        if key is None:
            continue
        known = case.get("known")
        steps = case.get("steps")
        expect = case.get("expect")
        if not isinstance(known, dict) or not all(
            isinstance(key, str) and isinstance(value, str) and valid_label(value)
            for key, value in known.items()
        ):
            problems.fail(where, "known must map identifiers to valid user labels")
            known = {}
        if not isinstance(steps, list) or not steps or not isinstance(expect, list):
            problems.fail(where, "steps and expect must be lists")
            continue
        saw_lost_without_flush = False
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                problems.fail(where, f"step {index} is not an object")
                continue
            operation = step.get("op")
            if operation == "flush":
                saw_lost_without_flush = False
            elif operation in ("joined", "lost"):
                if parse_rfc3339(step.get("at")) is None:
                    problems.fail(where, f"step {index} has no valid at")
                if not isinstance(step.get("identifier"), str):
                    problems.fail(where, f"step {index} has no identifier")
                if operation == "lost":
                    saw_lost_without_flush = True
                elif saw_lost_without_flush:
                    saw_lost_without_flush = False
                    network_has_late_rejoin = True
            else:
                problems.fail(where, f"step {index} has unknown op {operation!r}")
        for index, event in enumerate(expect):
            check_event(event, f"{where} expect[{index}]", ("network.joined", "network.lost"), True)
            if not isinstance(event, dict) or not isinstance(event.get("data"), dict) or event["data"] != {}:
                problems.fail(where, f"expect[{index}] data must be empty")
            if event.get("label") not in known.values():
                problems.fail(where, f"expect[{index}] label {event.get('label')!r} is not a known label")
            if event.get("label") in known:
                problems.fail(where, f"expect[{index}] carries a network identifier as its label")
        if [event.get("kind") for event in expect if isinstance(event, dict)] == [
            "network.lost",
            "network.joined",
        ]:
            network_has_late_rejoin = True

    if not meal_has_rounding:
        problems.fail("mappers.json", "no 799.9 -> 799 rounding case")
    if not meal_has_cap:
        problems.fail("mappers.json", "no 20000 cap case")
    if not network_has_late_rejoin:
        problems.fail("mappers.json", "no lost-then-joined-without-flush case")
    check_flap_mappers(document, problems, seen_ids)
    check_travel_mappers(document, problems, seen_ids)


def check_flap_mappers(document: Any, problems: Failures, seen_ids: set[str]) -> None:
    """The focus and audio mapper cases (T5-02): their shapes against the contract.

    Both hold a flap for 60 seconds the way the network mapper does, so the shapes are the same with different
    names: focus.changed carries a state from the contract, an audio event carries empty data, and every event
    carries the user's label and never the mode's system name or the device's identifier.
    """

    def validate(
        cases: list[Any], name: str, kinds: tuple[str, ...], held_kind: str, return_kind: str, state_key: str
    ) -> tuple[bool, bool, bool, bool]:
        has_unknown = has_cancel = has_flush = has_late_return = False
        for case in cases:
            if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
                problems.fail("mappers.json", f"{name} case has no id")
                continue
            case_id = case["id"]
            where = f"mappers.json {name} {case_id}"
            if case_id in seen_ids:
                problems.fail(where, "duplicate id")
            seen_ids.add(case_id)
            known = case.get("known")
            if not isinstance(known, dict) or not all(
                isinstance(key, str) and isinstance(value, str) and valid_label(value)
                for key, value in known.items()
            ):
                problems.fail(where, "known must map identifiers to valid user labels")
                known = {}
            steps = case.get("steps")
            expect = case.get("expect")
            if not isinstance(steps, list) or not steps or not isinstance(expect, list):
                problems.fail(where, "steps and expect must be lists")
                continue
            unknown_target = False
            for index, step in enumerate(steps):
                if not isinstance(step, dict):
                    problems.fail(where, f"step {index} is not an object")
                    continue
                operation = step.get("op")
                if parse_rfc3339(step.get("at")) is None:
                    problems.fail(where, f"step {index} has no valid at")
                if operation == "flush":
                    continue
                if operation not in ("changed", "connected", "disconnected"):
                    problems.fail(where, f"step {index} has unknown op {operation!r}")
                    continue
                if not isinstance(step.get("identifier"), str):
                    problems.fail(where, f"step {index} has no identifier")
                elif step["identifier"] not in known:
                    unknown_target = True
            for index, event in enumerate(expect):
                spot = f"{where} expect[{index}]"
                if not isinstance(event, dict):
                    problems.fail(spot, "event is not an object")
                    continue
                if set(event) != {"kind", "label", "occurred_at", "data"}:
                    problems.fail(spot, f"event keys {sorted(event)!r}")
                    continue
                if event["kind"] not in kinds:
                    problems.fail(spot, f"kind {event['kind']!r}")
                if parse_rfc3339(event.get("occurred_at")) is None:
                    problems.fail(spot, "event has no valid occurred_at")
                label = event.get("label")
                if not valid_label(label):
                    problems.fail(spot, f"label {label!r}")
                elif label not in known.values():
                    problems.fail(spot, f"label {label!r} is not one of the user's labels")
                if label in known:
                    problems.fail(spot, "carries an identifier as its label")
                data = event.get("data")
                if not isinstance(data, dict):
                    problems.fail(spot, "data is not an object")
                elif state_key == "state":
                    if set(data) != {"state"}:
                        problems.fail(spot, f"data keys {sorted(data)!r}")
                    elif data["state"] not in STATES:
                        problems.fail(spot, f"data.state {data['state']!r}")
                elif data != {}:
                    problems.fail(spot, "data must be empty")
            operations = [step.get("op") for step in steps if isinstance(step, dict)]
            calls = [operation for operation in operations if operation != "flush"]
            kinds_expected = [event.get("kind") for event in expect if isinstance(event, dict)]
            if not expect and unknown_target:
                has_unknown = True
            if not expect and len(calls) == 2 and "flush" not in operations:
                has_cancel = True
            if "flush" in operations and expect:
                has_flush = True
            if "flush" not in operations and kinds_expected == [held_kind, return_kind]:
                has_late_return = True
        return has_unknown, has_cancel, has_flush, has_late_return

    for name, key, kinds, held_kind, return_kind, state_key in (
        ("focus", "focus_cases", ("focus.changed",), "focus.changed", "focus.changed", "state"),
        (
            "audio",
            "audio_cases",
            ("audio.connected", "audio.disconnected"),
            "audio.disconnected",
            "audio.connected",
            "",
        ),
    ):
        cases = document.get(key)
        if not isinstance(cases, list) or not cases:
            problems.fail("mappers.json", f"no {name} cases")
            continue
        has_unknown, has_cancel, has_flush, has_late_return = validate(
            cases, name, kinds, held_kind, return_kind, state_key
        )
        if not has_unknown:
            problems.fail(
                "mappers.json", f"no {name} case where a mode or device not on the list sends nothing"
            )
        if not has_cancel:
            problems.fail("mappers.json", f"no {name} flap that cancels both events")
        if not has_flush:
            problems.fail("mappers.json", f"no {name} hold that is sent after sixty seconds")
        if not has_late_return:
            problems.fail("mappers.json", f"no {name} late return that sends both events in order")


def check_travel_mappers(document: Any, problems: Failures, seen_ids: set[str]) -> None:
    """The journey and airplane mapper cases (T6-02, T6-03): their shapes against the contract.

    A journey carries no label and never says what kind of vehicle it was: the activity names the platform
    reports are inputs only. The airplane hold is the flap rule with five minutes, and it holds the `on`.
    """

    def travel_event(event: Any, where: str) -> dict[str, Any] | None:
        if not isinstance(event, dict):
            problems.fail(where, "event is not an object")
            return None
        if set(event) != {"kind", "label", "occurred_at", "data"}:
            problems.fail(where, f"event keys {sorted(event)!r}")
            return None
        if event.get("label") is not None:
            problems.fail(where, "a travel event carries no label")
        if parse_rfc3339(event.get("occurred_at")) is None:
            problems.fail(where, "event has no valid occurred_at")
        data = event.get("data")
        if not isinstance(data, dict):
            problems.fail(where, "data is not an object")
            return None
        kind = event.get("kind")
        if kind == "journey.started":
            if data != {}:
                problems.fail(where, "journey.started carries no data")
        elif kind == "journey.ended":
            if set(data) != {"minutes"}:
                problems.fail(where, f"data keys {sorted(data)!r}")
            else:
                minutes = data["minutes"]
                if not is_integer(minutes) or not 5 <= minutes <= 1440:
                    problems.fail(where, f"minutes {minutes!r}")
        elif kind == "airplane.changed":
            if set(data) != {"state"} or data["state"] not in STATES:
                problems.fail(where, f"data {data!r}")
        else:
            problems.fail(where, f"kind {kind!r}")
        return event

    journey_cases = document.get("journey_cases")
    if not isinstance(journey_cases, list) or not journey_cases:
        problems.fail("mappers.json", "no journey cases")
        journey_cases = []
    has_short = has_true_start = has_join = has_split = has_sample = has_late = False
    has_five = has_longest = has_unsure = has_part_minute = False
    for case in journey_cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
            problems.fail("mappers.json", "journey case has no id")
            continue
        case_id = case["id"]
        where = f"mappers.json journey {case_id}"
        if case_id in seen_ids:
            problems.fail(where, "duplicate id")
        seen_ids.add(case_id)
        steps = case.get("steps")
        expect = case.get("expect")
        if not isinstance(steps, list) or not steps or not isinstance(expect, list):
            problems.fail(where, "steps and expect must be lists")
            continue
        moves: list[tuple[str, int]] = []
        flushes: list[int] = []
        unsure = False
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                problems.fail(where, f"step {index} is not an object")
                continue
            operation = step.get("op")
            at = parse_rfc3339(step.get("at"))
            if at is None:
                problems.fail(where, f"step {index} has no valid at")
                continue
            if operation == "flush":
                flushes.append(at)
                continue
            if operation in ("entered", "exited"):
                if "activity" in step and not isinstance(step["activity"], str):
                    problems.fail(where, f"step {index} activity is not text")
                moves.append((str(operation), at))
                continue
            if operation == "sample":
                if not isinstance(step.get("activity"), str):
                    problems.fail(where, f"step {index} has no activity")
                if step.get("confidence") not in ("low", "medium", "high"):
                    problems.fail(where, f"step {index} confidence {step.get('confidence')!r}")
                moves.append(("sample", at))
                if step.get("confidence") == "low" or step.get("activity") == "unknown":
                    unsure = True
                has_sample = True
                continue
            problems.fail(where, f"step {index} has unknown op {operation!r}")
        move_times = {at for _, at in moves}
        events = []
        for index, event in enumerate(expect):
            checked = travel_event(event, f"{where} expect[{index}]")
            if checked is None:
                continue
            events.append(checked)
            if parse_rfc3339(checked["occurred_at"]) not in move_times:
                problems.fail(where, f"expect[{index}] occurred_at is not a time the platform reported")
            if checked["kind"] == "journey.ended":
                if checked["data"]["minutes"] == 5:
                    has_five = True
                if checked["data"]["minutes"] == 1440:
                    has_longest = True
        # the length is the journey's span rounded down: 30 minutes 59 seconds is 30, never 31
        started_at: int | None = None
        for event in events:
            at_ms = parse_rfc3339(event["occurred_at"])
            if event["kind"] == "journey.started":
                started_at = at_ms
            elif event["kind"] == "journey.ended" and started_at is not None and at_ms is not None:
                span = at_ms - started_at
                minutes = event["data"].get("minutes")
                if is_integer(minutes) and minutes != min(1440, max(5, span // 60_000)):
                    problems.fail(
                        where, f"minutes {minutes!r} is not the span rounded down ({span // 60_000})"
                    )
                if span % 60_000 != 0 and minutes == span // 60_000:
                    has_part_minute = True
        kinds = [event["kind"] for event in events]
        if not events and unsure:
            has_unsure = True
        # a short segment: one exit less than five minutes after its enter, no events at all
        if (
            not expect
            and len(moves) == 2
            and [name for name, _ in moves] == ["entered", "exited"]
            and moves[1][1] - moves[0][1] < 300_000
        ):
            has_short = True
        if events and events[0]["kind"] == "journey.started" and moves:
            if parse_rfc3339(events[0]["occurred_at"]) == moves[0][1]:
                has_true_start = True
        # a stop: an exit followed by an enter within, or at least, three minutes
        for (first, at_one), (second, at_two) in zip(moves, moves[1:], strict=False):
            if first != "exited" or second != "entered":
                continue
            gap = at_two - at_one
            if gap < 180_000 and kinds.count("journey.started") == 1:
                if any(
                    event["data"].get("minutes") is not None
                    and parse_rfc3339(event["occurred_at"]) == moves[-1][1]
                    for event in events
                ):
                    has_join = True
            if gap >= 180_000 and kinds.count("journey.started") == 2 and kinds.count("journey.ended") == 2:
                has_split = True
        if (
            flushes
            and events
            and all((parse_rfc3339(event["occurred_at"]) or 0) < max(flushes) for event in events)
        ):
            if max(flushes) - max(move_times) >= 3_600_000:
                has_late = True
    for flag, text in (
        (has_short, "no journey case where a segment under five minutes sends nothing"),
        (has_true_start, "no journey case whose started carries the segment's true start"),
        (has_join, "no journey case where a stop under three minutes joins one journey"),
        (has_split, "no journey case where a stop of three minutes splits two journeys"),
        (has_sample, "no journey case that feeds the platform's activity samples"),
        (has_late, "no journey case learnt at least an hour late"),
        (has_unsure, "no journey case where the platform's own activity is unsure or unknown"),
        (has_five, "no journey case at the five-minute edge"),
        (has_longest, "no journey case at the 1440-minute cap"),
        (has_part_minute, "no journey case where a part minute is rounded down"),
    ):
        if not flag:
            problems.fail("mappers.json", text)

    airplane_cases = document.get("airplane_cases")
    if not isinstance(airplane_cases, list) or not airplane_cases:
        problems.fail("mappers.json", "no airplane cases")
        airplane_cases = []
    has_quick = has_boundary = has_held = has_alone = has_late_off = False
    for case in airplane_cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"]:
            problems.fail("mappers.json", "airplane case has no id")
            continue
        case_id = case["id"]
        where = f"mappers.json airplane {case_id}"
        if case_id in seen_ids:
            problems.fail(where, "duplicate id")
        seen_ids.add(case_id)
        steps = case.get("steps")
        expect = case.get("expect")
        if not isinstance(steps, list) or not steps or not isinstance(expect, list):
            problems.fail(where, "steps and expect must be lists")
            continue
        states: list[tuple[str, int]] = []
        flushed = False
        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                problems.fail(where, f"step {index} is not an object")
                continue
            at = parse_rfc3339(step.get("at"))
            if at is None:
                problems.fail(where, f"step {index} has no valid at")
                continue
            operation = step.get("op")
            if operation == "flush":
                flushed = True
            elif operation == "changed":
                if not isinstance(step.get("state"), str):
                    problems.fail(where, f"step {index} has no state")
                    continue
                states.append((step["state"], at))
            else:
                problems.fail(where, f"step {index} has unknown op {operation!r}")
        step_times = {at for _, at in states}
        events = []
        for index, event in enumerate(expect):
            checked = travel_event(event, f"{where} expect[{index}]")
            if checked is None:
                continue
            if checked.get("kind") != "airplane.changed":
                problems.fail(where, f"expect[{index}] kind {checked.get('kind')!r}")
                continue
            events.append(checked)
            if parse_rfc3339(checked["occurred_at"]) not in step_times:
                problems.fail(where, f"expect[{index}] occurred_at is not a time the platform reported")
        seen_states = [state for state, _ in states]
        observed = [event["data"]["state"] for event in events]
        on_off = [state for state in seen_states if state in ("on", "off")]
        if on_off == ["on", "off"] and not flushed:
            gap = states[1][1] - states[0][1] if len(states) >= 2 else 0
            if gap <= 300_000 and not expect:
                has_quick = True
            if gap == 301_000 and observed == ["on", "off"]:
                has_boundary = True
            if gap > 300_000 and observed == ["on", "off"]:
                has_late_off = True
        if flushed and observed == ["on"]:
            has_held = True
        if on_off == ["off"] and observed == ["off"]:
            has_alone = True
    for flag, text in (
        (has_quick, "no airplane case where a quick toggle sends nothing"),
        (has_boundary, "no airplane case at the five-minute-and-one-second edge"),
        (has_held, "no airplane case where a held on is sent by a flush"),
        (has_alone, "no airplane case where an off with nothing held is sent straight away"),
        (has_late_off, "no airplane case where a late off sends both in order"),
    ):
        if not flag:
            problems.fail("mappers.json", text)


def check_scenarios(document: Any, problems: Failures) -> None:
    if not isinstance(document, dict):
        problems.fail("scenarios.json", "not an object")
        return
    scenarios = document.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        problems.fail("scenarios.json", "no scenarios")
        return
    for scenario in scenarios:
        name = scenario.get("name", "<unnamed>")
        where = f"scenarios.json {name}"
        failure = run_scenario(scenario)
        if isinstance(failure, str):
            problems.fail(where, failure)


def run_scenario(scenario: dict[str, Any]) -> str | None:
    consent = Consent(set(scenario.get("granted", [])), set(scenario.get("features", [])))
    seed = scenario.get("seed")
    if not isinstance(seed, int) or isinstance(seed, bool):
        return "no seed"
    start = parse_rfc3339(scenario.get("start", ""))
    if start is None:
        return "no start time"
    config = SenderConfig()
    if "config" in scenario:
        given = scenario["config"]
        config = SenderConfig(
            outbox_limit=given.get("outbox_limit", OUTBOX_LIMIT),
            rate_limits={**RATE_LIMITS, **given.get("rate_limits", {})},
        )
    simulator = Simulator(int(seed), consent, config=config, now_ms=start, next_attempt_ms=start)
    for index, step in enumerate(scenario.get("steps", [])):
        at = parse_rfc3339(step.get("at", ""))
        if at is None:
            return f"step {index} has no time"
        simulator.now_ms = at
        doing = step.get("do")
        if doing == "record":
            event, refusal = build_event(step.get("event"))
            if event is None:
                return f"step {index} records a body the contract refuses ({refusal})"
            simulator.record(event)
        elif doing == "online":
            simulator.set_online(True)
        elif doing == "offline":
            simulator.set_online(False)
        elif doing == "foreground":
            simulator.foreground()
        elif doing == "place_confirmed":
            simulator.place_confirmed()
        elif doing == "resume_after_pairing":
            simulator.resume_after_pairing()
        elif doing == "answer":
            retry_after = step.get("retry_after")
            if retry_after is not None and not is_integer(retry_after):
                return f"step {index} has a retry_after that is not a whole number of seconds"
            simulator.answers.append(Answer(step.get("status", 200), step.get("body"), retry_after))
        elif doing == "pump":
            simulator.pump()
        else:
            return f"step {index} does something unknown: {doing!r}"
    expected = scenario.get("expect", {})
    if simulator.requests != expected.get("requests"):
        return f"requests differ\n  got      {simulator.requests}\n  expected {expected.get('requests')}"
    outbox = [held.event["event_id"] for held in simulator.events]
    if outbox != expected.get("outbox"):
        return f"outbox {outbox}, expected {expected.get('outbox')}"
    counters = {key: simulator.counters[key] for key in COUNTERS}
    if counters != expected.get("counters"):
        return f"counters {counters}, expected {expected.get('counters')}"
    if simulator.next_attempt_ms != expected.get("next_attempt_at_ms"):
        return f"next attempt {simulator.next_attempt_ms}, expected {expected.get('next_attempt_at_ms')}"
    if simulator.paused != bool(expected.get("paused", False)):
        return f"paused {simulator.paused}, expected {expected.get('paused')}"
    return None


def check_contract_text(path: Path, problems: Failures) -> None:
    """The one rule that lives in prose as well as in the vectors: how a part minute is counted."""
    text = " ".join(path.read_text(encoding="utf-8").split())
    marker = "`journey.ended` follows"
    start = text.find(marker)
    if start < 0:
        problems.fail(path.name, "the journey.ended paragraph has moved")
        return
    if "rounded down" not in text[start : start + 400]:
        problems.fail(path.name, "journey.ended: the contract does not say a part minute is rounded down")


def main(argv: list[str]) -> int:
    directory = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent
    problems = Failures()
    for name, check in (
        ("events.json", check_events),
        ("responses.json", check_responses),
        ("backoff.json", check_backoff),
        ("scenarios.json", check_scenarios),
        ("mappers.json", check_mappers),
    ):
        document = load(directory / name, problems)
        if document is not None:
            check(document, problems)
    # A copy of the vectors, as the T1-07 test makes, has no contract beside it.
    contract = directory.parent / "APP-CONTRACT-SIGNALS.md"
    if contract.is_file():
        check_contract_text(contract, problems)
    if problems:
        for line in problems.lines:
            print(f"FAIL {line}")
        print(f"{len(problems.lines)} problem(s) in {directory}")
        return 1
    print(f"ok: the vectors in {directory} agree with the contract")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
