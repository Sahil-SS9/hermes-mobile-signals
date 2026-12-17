"""Phone signals: the events a phone reports on its own, and what the host does with them.

The bodies in ``fixtures/signals-events.json`` are copied unchanged from the mobile pack's shared vectors (see
``fixtures/README.md``), so the phone's two cores and this host are held to one list.
"""
import hashlib
import json
import os
import sys
import time
import types
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from push_plugin import load_dashboard_api, load_device_module, load_device_package

plugin = load_device_package("hermes_mobile_signals_plugin")
bridge = sys.modules["hermes_mobile_signals_plugin.bridge"]

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
TOKEN = "c" * 32
OTHER_TOKEN = "d" * 32
EXISTING_GRANTS = ["alarms.manage", "calendar.read", "calendar.write", "contacts.read", "device.read",
                   "health.read", "health.write", "location.geofence", "location.read", "notifications.read",
                   "reminders.read", "reminders.write"]
EXISTING_FEATURES = ["device.status", "geofences", "notifications.recent", "reminders.query", "reminders.update"]
FAMILIES = ["signals.power", "signals.rhythm", "signals.health", "signals.food", "signals.network",
            "signals.focus", "signals.devices", "signals.travel", "signals.driving", "signals.taps"]
GRANTS = [*EXISTING_GRANTS, *FAMILIES]
FEATURES = [*EXISTING_FEATURES, *FAMILIES]
APPS = {"notification_apps": [{"id": "com.example.mail", "title": "Mail"}]}
# Everything shared, so a registration keeps every grant it names.
FULL_SCOPE = {"calendar_ids": ["cal-1"], "calendars": [{"id": "cal-1", "title": "Calendar", "writable": True}],
              "health_metrics": ["steps"], "health_write_metrics": ["water"], "contact_fields": ["phone"],
              "notification_apps": [{"id": "com.example.mail", "title": "Mail"}]}
SHOP = {"label": "Corner shop", "note": "Remind me to buy milk", "latitude": 10.0, "longitude": 10.0}
START = 1_800_000_000.0
KINDS = ["airplane.changed", "audio.connected", "audio.disconnected", "checkin.tapped", "day.started", "drive.ended",
         "drive.started", "focus.changed", "journey.ended", "journey.started", "meal.logged", "network.joined",
         "network.lost", "place.arrived", "place.left", "power.connected", "power.disconnected", "sleep.ended",
         "tag.tapped", "workout.ended"]

VECTORS = json.loads((FIXTURES / "signals-events.json").read_text(encoding="utf-8"))


class Clock:
    def __init__(self, now=START):
        self.now = now

    def __call__(self):
        return self.now

    def at(self, offset=0.0):
        return datetime.fromtimestamp(self.now + offset, UTC).isoformat()


def body(kind, event_id="b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1", label=None, data=None, occurred_at=None):
    return {"kind": kind, "event_id": event_id, "occurred_at": occurred_at or "2026-12-14T07:42:10+00:00",
            "label": label, "data": {} if data is None else data}


def paired(tmp_path, clock=None, grants=GRANTS, features=FEATURES, **registration):
    store = bridge.Store(tmp_path / "bridge.db", clock=clock or Clock(), home=tmp_path)
    store.register("phone", "Phone", list(grants), TOKEN, APPS, features=features, **registration)
    return store


@pytest.fixture
def http(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    api = load_dashboard_api("phone_signals_api")
    clock = Clock()
    # The route's own copy of the store module, so its exceptions are the ones the route catches.
    store = api.device_api._bridge.Store(tmp_path / "bridge.db", clock=clock, home=tmp_path)
    monkeypatch.setattr(api.device_api, "store", lambda profile=None: store)
    monkeypatch.setattr(api.device_api, "profile_names", lambda: ["default"])
    monkeypatch.setattr(api.device_api._replies, "reconcile", lambda value: None)
    monkeypatch.setattr(api.device_api._replies, "cron_api_available", lambda: True)
    # No trigger the user wrote: the tests that want one write it themselves.
    triggers = getattr(api.device_api, "_triggers", None)
    if triggers is not None:
        monkeypatch.setattr(triggers, "configured", lambda home: [])
    app = FastAPI()
    app.include_router(api.router, prefix="/api/plugins/hermes-mobile-app-connector")
    return types.SimpleNamespace(client=TestClient(app), base="/api/plugins/hermes-mobile-app-connector",
                                 store=store, clock=clock, api=api,
                                 headers={"X-Hermes-Mobile-Device-Token": TOKEN})


def post(http, payload, headers=None):
    return http.client.post(http.base + "/devices/phone/events", json=payload,
                            headers=http.headers if headers is None else headers)


def refusal_field(answer):
    """The field a 422 blames, written as the phone's cores write it: 'kind', 'data.minutes', 'note', …"""
    detail = answer["detail"]
    assert isinstance(detail, list) and detail, answer
    location = list(detail[0]["loc"])
    assert location and location[0] == "body", answer
    return ".".join(location[1:]) or "body"  # a body that is not an object at all


# --- registration and what the app is told ---------------------------------------------------


def test_t2_01_a_registration_may_name_twenty_two_grants_and_not_thirty_three(http):
    registration = {"name": "Pixel", "grants": GRANTS, "token": TOKEN, "scope": FULL_SCOPE, "features": FEATURES}
    assert len(GRANTS) == 22
    assert http.client.put(http.base + "/devices/phone", json=registration).status_code == 200
    assert http.store.devices()[0]["grants"] == sorted(GRANTS)
    # The limit is on the list the app sends: thirty-three names is more than a phone may offer.
    too_many = {"name": "Pixel", "grants": ["calendar.read"] * 33, "token": TOKEN, "scope": APPS}
    assert http.client.put(http.base + "/devices/phone", json=too_many).status_code == 422
    # Refused before anything is written: the phone from before is untouched.
    assert http.store.devices()[0]["grants"] == sorted(GRANTS)


def test_t2_02_setup_lists_the_ten_families_and_the_twenty_kinds(http):
    capabilities = http.client.get(http.base + "/setup").json()["capabilities"]
    assert set(capabilities["grants"]) == set(GRANTS)
    assert set(capabilities["features"]) == set(FEATURES)
    assert sorted(capabilities["events"]) == sorted(["geofence", *KINDS])


# --- the events route ------------------------------------------------------------------------


def test_t2_03_every_shared_vector_case_is_accepted_or_refused_with_the_same_field(http):
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    assert VECTORS["kinds"] == {kind: bridge.SIGNAL_DATA_KEYS[kind] for kind in KINDS}
    for case in VECTORS["cases"]:
        # The cases reuse ids, so each one starts with nothing remembered.
        with http.store.db() as db:
            db.execute("DELETE FROM signal_ids")
            db.execute("DELETE FROM signals")
        response = post(http, case["body"])
        if case["expect"]["build"]:
            assert response.status_code == 200, (case["id"], response.text)
            assert response.json()["status"] == "accepted" and response.json()["duplicate"] is False
        else:
            assert response.status_code == 422, (case["id"], response.text)
            assert refusal_field(response.json()) == case["expect"]["refuse"], (case["id"], response.text)


def test_t2_04_a_signal_needs_the_feature_and_the_grant_and_a_place_is_unchanged(http):
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    assert post(http, body("power.connected")).status_code == 200
    # No feature: this app version cannot report it at all.
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=EXISTING_FEATURES)
    assert post(http, body("power.connected", event_id="7c9e6679-7425-40de-944b-e07fc1f90ae7")).status_code == 403
    # Feature but no grant: the user turned that family off.
    http.store.register("phone", "Phone", EXISTING_GRANTS, TOKEN, APPS, features=FEATURES)
    assert post(http, body("power.connected", event_id="11111111-1111-4111-8111-111111111111")).status_code == 403
    # A crossing is a different body on the same route, and behaves exactly as before.
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    assert post(http, {"type": "notification"}).status_code == 422
    assert post(http, {"type": "geofence", "geofence_id": "place-1", "transition": "dwell",
                       "occurred_at": http.clock.at(), "event_id": "crossing-0001"}).status_code == 422
    both = post(http, {"kind": "power.connected", "type": "geofence", "event_id": "crossing-0001",
                       "occurred_at": http.clock.at(), "label": None, "data": {}})
    assert both.status_code == 422
    assert refusal_field(both.json()) == "kind", "a body with both keys is refused as both, and kind is named"
    # The pairing token still comes first: nothing is answered to an unpaired caller.
    assert post(http, body("power.connected"), headers={}).status_code == 401
    assert post(http, body("power.connected"), headers={"X-Hermes-Mobile-Device-Token": OTHER_TOKEN}).status_code == 403


def test_t2_05_a_repeated_event_id_is_a_duplicate_for_seven_days_and_new_after(http):
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    first = post(http, body("workout.ended", data={"activity": "run", "minutes": 31}))
    assert first.json() == {"status": "accepted", "duplicate": False}
    again = post(http, body("workout.ended", data={"activity": "run", "minutes": 31}))
    assert again.json() == {"status": "accepted", "duplicate": True}
    assert len(http.store.signals()) == 1
    # A week on, the id is not remembered any more: the same event is news again.
    http.clock.now += 7 * 86400 + 1
    later = post(http, body("workout.ended", data={"activity": "run", "minutes": 31},
                            occurred_at=http.clock.at()))
    assert later.json() == {"status": "accepted", "duplicate": False}
    assert [row["event_id"] for row in http.store.signals()] == ["b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1"]


# --- handing the event on ---------------------------------------------------------------------


def _fake_awareness(monkeypatch):
    """A stand-in for awareness.queue that records what it is given."""
    recorded = []

    class Change:
        def __init__(self, app, item_id, kind, summary):
            self.app, self.item_id, self.kind, self.summary = app, item_id, kind, summary

    def commit_tick(account, changes, cursor, *, source):
        recorded.append((account, [(c.app, c.item_id, c.kind, dict(c.summary)) for c in changes], cursor, source))

    queue = types.ModuleType("awareness.queue")
    queue.Change = Change
    queue.ChangeSource = types.SimpleNamespace(push="push")
    queue.commit_tick = commit_tick
    package = types.ModuleType("awareness")
    package.queue = queue
    monkeypatch.setitem(sys.modules, "awareness", package)
    monkeypatch.setitem(sys.modules, "awareness.queue", queue)
    return recorded


def test_t2_06_an_accepted_signal_is_one_change_and_a_duplicate_is_none(http, monkeypatch):
    recorded = _fake_awareness(monkeypatch)
    # Count the hand-offs themselves, not only the rows: a duplicate must not be handed on at all.
    handed = []
    real = http.api.device_api._awareness.hand_off
    monkeypatch.setattr(http.api.device_api._awareness, "hand_off",
                        lambda device, signal, home=None: handed.append(signal["event_id"]) or real(
                            device, signal, home))
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    payload = body("workout.ended", data={"activity": "run", "minutes": 31})
    assert post(http, payload).status_code == 200
    assert recorded == [("hermes-mobile:phone",
                         [("hermes-mobile", "b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1", "workout.ended",
                           {"activity": "run", "minutes": "31"})], None, "push")]
    assert post(http, payload).json()["duplicate"] is True
    assert len(recorded) == 1  # a duplicate is not a change
    assert handed == ["b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1"], "a duplicate was handed on"
    # A place the user named carries the label, and only what the event has.
    del recorded[:]
    assert post(http, body("checkin.tapped", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f",
                           label="gym")).status_code == 200
    assert recorded[0][1][0][3] == {"label": "gym"}
    # With no awareness module at all, the phone's event is still accepted and nothing fails.
    monkeypatch.setitem(sys.modules, "awareness", None)
    monkeypatch.setitem(sys.modules, "awareness.queue", None)
    assert post(http, body("power.connected", event_id="7c9e6679-7425-40de-944b-e07fc1f90ae7")).status_code == 200


def test_t2_07_the_real_awareness_queue_takes_the_change(tmp_path, monkeypatch):
    """Opt in with PHONE_SIGNALS_AWARENESS_REPO set to a hermes-agent clone at fda452fc78."""
    repository = os.environ.get("PHONE_SIGNALS_AWARENESS_REPO", "")
    if not repository or not (Path(repository) / "awareness" / "queue.py").is_file():
        pytest.skip("set PHONE_SIGNALS_AWARENESS_REPO to a hermes-agent clone at fda452fc78")
    home = tmp_path / "hermes-home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.syspath_prepend(repository)
    for name in [n for n in sys.modules if n == "awareness" or n.startswith("awareness.")]:
        monkeypatch.delitem(sys.modules, name, raising=False)
    from awareness import queue

    store = paired(tmp_path)
    accepted = store.signal("phone", TOKEN, body("workout.ended", label=None,
                                                data={"activity": "run", "minutes": 31}))
    assert accepted["status"] == "accepted" and accepted["duplicate"] is False
    hand_off = load_device_module("phone_signals_awareness", "awareness.py").hand_off
    assert hand_off("phone", accepted["event"]) is True
    rows = queue.list_changes()
    assert [(row.account, row.app, row.item_id, row.kind) for row in rows] == [
        ("hermes-mobile:phone", "hermes-mobile", "b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1", "workout.ended")]
    assert dict(rows[0].summary) == {"activity": "run", "minutes": "31"}
    assert rows[0].source.value == "push"
    # The same event twice is one row: commit_tick is idempotent on (account, item_id).
    assert hand_off("phone", accepted["event"]) is True
    assert len(queue.list_changes()) == 1


# --- what the agent can see -------------------------------------------------------------------


def test_t2_08_phone_context_reads_driving_asleep_and_the_day_started(http):
    store, clock = http.store, http.clock
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    assert store.signal_context() == {"driving": False, "asleep": False, "day_started_at": None,
                                      "last_event_at": None, "last_meal": None, "network": None,
                                      "focus": None, "audio": None, "travelling": None, "airplane": False}

    def record(kind, **payload):
        answer = store.signal("phone", TOKEN, body(kind, event_id=str(uuid.uuid4()), occurred_at=clock.at(),
                                                  **payload))
        assert answer["status"] == "accepted", answer

    # A charge in the afternoon is not a night.
    clock.now = datetime(2026, 12, 14, 14, 0, tzinfo=UTC).timestamp()
    record("power.connected")
    assert store.signal_context()["asleep"] is False
    # Plugged in at half past nine at night: asleep.
    clock.now = datetime(2026, 12, 14, 21, 30, tzinfo=UTC).timestamp()
    record("power.connected")
    assert store.signal_context()["asleep"] is True
    # The alarm at seven ends the night.
    clock.now = datetime(2026, 12, 15, 7, 0, tzinfo=UTC).timestamp()
    record("day.started", data={"source": "alarm"})
    context = store.signal_context()
    assert context["asleep"] is False and context["day_started_at"] == clock.at()
    assert context["last_event_at"] == clock.at()
    # Driving from getting in to getting out.
    clock.now += 60
    record("drive.started")
    assert store.signal_context()["driving"] is True
    clock.now += 2400
    record("drive.ended")
    assert store.signal_context()["driving"] is False
    # A drive with no end is over after four hours.
    clock.now += 600
    record("drive.started")
    assert store.signal_context()["driving"] is True
    clock.now += 4 * 3600 - 1
    assert store.signal_context()["driving"] is True
    clock.now += 2
    assert store.signal_context()["driving"] is False
    # Nothing older than two days is kept, so nothing older than that is read.
    clock.now += 49 * 3600
    assert store.signal_context() == {"driving": False, "asleep": False, "day_started_at": None,
                                      "last_event_at": None, "last_meal": None, "network": None,
                                      "focus": None, "audio": None, "travelling": None, "airplane": False}
    assert store.signals() == []


def test_t2_09_a_trigger_runs_its_job_once_per_event_and_a_missing_job_is_reported_once(http, monkeypatch):
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    calls, reported = [], []
    triggers = getattr(http.api.device_api, "_triggers", None)
    assert triggers is not None, "the route does not fire triggers yet"
    monkeypatch.setattr(triggers, "configured", lambda home: [
        {"kind": "power.connected", "cron_job": "Evening check"},
        {"kind": "checkin.tapped", "label": "gym", "cron_job": "Gym book"},
        {"kind": "drive.started", "cron_job": "Missing job"},
    ])

    def execute(job, prompt):
        if job == "Missing job":
            return {"claimed": False, "success": False, "error": "Cron job 'Missing job' not found."}
        calls.append((job, prompt))
        return {"claimed": True, "success": True, "error": None}

    monkeypatch.setattr(triggers, "execute", execute)
    monkeypatch.setattr(triggers, "report_missing", lambda store, job, error: reported.append(job))

    def settled():
        """The run is on a worker thread now: join it rather than hope it finished first."""
        assert triggers.wait(timeout=20) is True, "the trigger run never finished"
        assert triggers.running() == []

    assert post(http, body("power.connected")).status_code == 200
    settled()
    assert [call[0] for call in calls] == ["Evening check"]
    assert "power.connected" in calls[0][1]
    # The same event again is a duplicate: no second run.
    assert post(http, body("power.connected")).json()["duplicate"] is True
    settled()
    assert len(calls) == 1
    # A trigger that names a label matches only that label.
    assert post(http, body("checkin.tapped", event_id="7c9e6679-7425-40de-944b-e07fc1f90ae7",
                           label="home")).status_code == 200
    settled()
    assert len(calls) == 1
    assert post(http, body("checkin.tapped", event_id="11111111-1111-4111-8111-111111111111",
                           label="gym")).status_code == 200
    settled()
    assert [call[0] for call in calls] == ["Evening check", "Gym book"]
    # A job that no longer exists is reported once, not on every event.
    for event in ("0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f", "2f8c1a44-90b1-4e35-b7d2-6c0a91d4f5e7"):
        assert post(http, body("drive.started", event_id=event)).status_code == 200
        settled()
    assert reported == ["Missing job"]
    # No trigger the user wrote, no run.
    monkeypatch.setattr(triggers, "configured", lambda home: [])
    assert post(http, body("power.disconnected", event_id="9a1b7c3d-2e4f-4a5b-8c6d-7e8f90a1b2c3")).status_code == 200
    settled()
    assert len(calls) == 2


# --- the suite's own baseline ------------------------------------------------------------------


def test_t2_10_the_four_known_failures_are_the_ones_this_branch_holds():
    """The baseline is a whole-run claim; this pins the four names it is made of to real tests."""
    known = {
        ("tests/test_hermes_profiles.py", "test_a_second_profile_keeps_its_devices_and_store_permissions"),
        ("tests/test_hermes_profiles.py", "test_a_second_profile_keeps_its_devices_and_replies"),
        ("tests/test_hermes_turn_hooks.py",
         "test_a_cron_run_delivered_to_a_bot_chat_notifies_through_that_chat_only"),
        ("tests/test_push_silent_sessions_profiles.py", "test_an_unbound_request_for_another_profile_reads_that_profile"),
    }
    for path, function in known:
        assert f"def {function}(" in (ROOT / path).read_text(encoding="utf-8"), (path, function)


def test_the_shared_vectors_are_the_ones_the_phone_was_tested_against():
    recorded = (FIXTURES / "README.md").read_text(encoding="utf-8")
    digest = hashlib.sha256((FIXTURES / "signals-events.json").read_bytes()).hexdigest()
    assert digest in recorded


def test_t4_06_the_new_kinds_are_accepted_refused_and_403_like_the_others(http):
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    capabilities = http.client.get(http.base + "/setup").json()["capabilities"]
    assert {"signals.food", "signals.network"} <= set(capabilities["grants"])
    assert {"signals.food", "signals.network"} <= set(capabilities["features"])
    assert {"meal.logged", "network.joined", "network.lost"} <= set(capabilities["events"])
    ok_meal = post(http, body("meal.logged", data={"meal": "lunch", "kcal_today": 640}))
    assert ok_meal.status_code == 200 and ok_meal.json() == {"status": "accepted", "duplicate": False}
    bad_meal = post(http, body("meal.logged", event_id="7c9e6679-7425-40de-944b-e07fc1f90ae7",
                               data={"meal": "brunch", "kcal_today": 640}))
    assert bad_meal.status_code == 422 and refusal_field(bad_meal.json()) == "data.meal"
    null_meal = post(http, body("meal.logged", event_id="22222222-2222-4222-9222-222222222222",
                                data={"meal": "unknown", "kcal_today": None}))
    assert null_meal.status_code == 200
    bad_kcal = post(http, body("meal.logged", event_id="33333333-3333-4333-8333-333333333333",
                               data={"meal": "lunch", "kcal_today": 20001}))
    assert bad_kcal.status_code == 422 and refusal_field(bad_kcal.json()) == "data.kcal_today"
    ok_network = post(http, body("network.joined", event_id="11111111-1111-4111-8111-111111111111",
                                 label="home"))
    assert ok_network.status_code == 200
    assert [row for row in http.store.signals() if row["kind"] == "network.joined"][0]["label"] == "home"
    bad_network = post(http, body("network.joined", event_id="44444444-4444-4444-8444-444444444444",
                                  label=None))
    assert bad_network.status_code == 422 and refusal_field(bad_network.json()) == "label"
    # A family that is not shared is 403, whichever new family it is.
    http.store.register("phone", "Phone", EXISTING_GRANTS + ["signals.network"], TOKEN, APPS, features=FEATURES)
    assert post(http, body("meal.logged", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f",
                           data={"meal": "lunch", "kcal_today": 1})).status_code == 403
    http.store.register("phone", "Phone", EXISTING_GRANTS + ["signals.food"], TOKEN, APPS, features=FEATURES)
    assert post(http, body("network.joined", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f", label="home")).status_code == 403
    # The feature has to be registered too.
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS,
                        features=[f for f in FEATURES if f != "signals.food"])
    assert post(http, body("meal.logged", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f",
                           data={"meal": "lunch", "kcal_today": 1})).status_code == 403


def test_t4_07_phone_context_reads_last_meal_and_network_at_their_edges(http):
    store, clock = http.store, http.clock
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    assert store.signal_context()["last_meal"] is None and store.signal_context()["network"] is None

    def record(kind, **payload):
        answer = store.signal("phone", TOKEN, body(kind, event_id=str(uuid.uuid4()), occurred_at=clock.at(),
                                                  **payload))
        assert answer["status"] == "accepted", answer

    clock.now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC).timestamp()
    record("meal.logged", data={"meal": "lunch", "kcal_today": 640})
    assert store.signal_context()["last_meal"] == {"meal": "lunch", "at": clock.at(), "kcal_today": 640}
    clock.now += 3600
    record("meal.logged", data={"meal": "dinner", "kcal_today": None})
    assert store.signal_context()["last_meal"] == {"meal": "dinner", "at": clock.at(), "kcal_today": None}

    # Joined, switched label, and lost: the context follows the labels still joined.
    clock.now += 60
    record("network.joined", label="home")
    assert store.signal_context()["network"] == "home"
    clock.now += 60
    record("network.joined", label="office")
    assert store.signal_context()["network"] == "office"
    clock.now += 60
    record("network.lost", label="home")
    assert store.signal_context()["network"] == "office"
    clock.now += 60
    record("network.lost", label="office")
    assert store.signal_context()["network"] is None

    # Two days on, neither the meal nor the network is in the window.
    clock.now += 49 * 3600
    context = store.signal_context()
    assert context["last_meal"] is None and context["network"] is None


def test_t5_05_the_focus_and_audio_kinds_are_accepted_refused_and_403_like_the_others(http):
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    capabilities = http.client.get(http.base + "/setup").json()["capabilities"]
    assert {"signals.focus", "signals.devices"} <= set(capabilities["grants"])
    assert {"signals.focus", "signals.devices"} <= set(capabilities["features"])
    assert {"focus.changed", "audio.connected", "audio.disconnected"} <= set(capabilities["events"])
    ok_focus = post(http, body("focus.changed", label="work", data={"state": "on"}))
    assert ok_focus.status_code == 200 and ok_focus.json() == {"status": "accepted", "duplicate": False}
    stored = [row for row in http.store.signals() if row["kind"] == "focus.changed"][0]
    assert stored["label"] == "work" and stored["data"] == {"state": "on"}
    off_focus = post(http, body("focus.changed", event_id="7c9e6679-7425-40de-944b-e07fc1f90ae7", label="work",
                                data={"state": "off"}))
    assert off_focus.status_code == 200
    bad_state = post(http, body("focus.changed", event_id="22222222-2222-4222-9222-222222222222", label="work",
                                data={"state": "paused"}))
    assert bad_state.status_code == 422 and refusal_field(bad_state.json()) == "data.state"
    no_label = post(http, body("focus.changed", event_id="33333333-3333-4333-8333-333333333333", label=None,
                               data={"state": "on"}))
    assert no_label.status_code == 422 and refusal_field(no_label.json()) == "label"
    ok_audio = post(http, body("audio.connected", event_id="11111111-1111-4111-8111-111111111111",
                               label="gym-headphones"))
    assert ok_audio.status_code == 200
    assert [row for row in http.store.signals() if row["kind"] == "audio.connected"][0]["label"] == "gym-headphones"
    gone_audio = post(http, body("audio.disconnected", event_id="44444444-4444-4444-8444-444444444444", label="car"))
    assert gone_audio.status_code == 200
    bad_audio = post(http, body("audio.connected", event_id="55555555-5555-4555-8555-555555555555", label=None))
    assert bad_audio.status_code == 422 and refusal_field(bad_audio.json()) == "label"
    # A family that is not shared is 403, whichever new family it is.
    http.store.register("phone", "Phone", EXISTING_GRANTS + ["signals.focus"], TOKEN, APPS, features=FEATURES)
    assert post(http, body("audio.connected", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f",
                           label="gym-headphones")).status_code == 403
    http.store.register("phone", "Phone", EXISTING_GRANTS + ["signals.devices"], TOKEN, APPS, features=FEATURES)
    assert post(http, body("focus.changed", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f", label="work",
                           data={"state": "on"})).status_code == 403
    # The feature has to be registered too.
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS,
                        features=[f for f in FEATURES if f != "signals.devices"])
    assert post(http, body("audio.disconnected", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f",
                           label="car")).status_code == 403


def test_t5_06_phone_context_reads_focus_and_audio_at_their_edges(http):
    store, clock = http.store, http.clock
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    assert store.signal_context()["focus"] is None and store.signal_context()["audio"] is None

    def record(kind, **payload):
        answer = store.signal("phone", TOKEN, body(kind, event_id=str(uuid.uuid4()), occurred_at=clock.at(),
                                                  **payload))
        assert answer["status"] == "accepted", answer

    clock.now = datetime(2026, 12, 14, 9, 10, tzinfo=UTC).timestamp()
    record("focus.changed", label="work", data={"state": "on"})
    assert store.signal_context()["focus"] == "work"
    clock.now += 60
    record("focus.changed", label="sleep", data={"state": "on"})
    assert store.signal_context()["focus"] == "sleep"
    clock.now += 60
    record("focus.changed", label="sleep", data={"state": "off"})
    assert store.signal_context()["focus"] == "work"
    clock.now += 60
    record("focus.changed", label="work", data={"state": "off"})
    assert store.signal_context()["focus"] is None
    # An off for a label that was never on changes nothing, and an on again after it is the last one.
    clock.now += 60
    record("focus.changed", label="personal", data={"state": "off"})
    assert store.signal_context()["focus"] is None
    clock.now += 60
    record("focus.changed", label="work", data={"state": "on"})
    assert store.signal_context()["focus"] == "work"

    clock.now += 60
    record("audio.connected", label="gym-headphones")
    assert store.signal_context()["audio"] == "gym-headphones"
    clock.now += 60
    record("audio.connected", label="car")
    assert store.signal_context()["audio"] == "car"
    clock.now += 60
    record("audio.disconnected", label="gym-headphones")
    assert store.signal_context()["audio"] == "car"
    clock.now += 60
    record("audio.disconnected", label="car")
    assert store.signal_context()["audio"] is None

    # Two days on, neither the focus nor the audio device is in the window.
    clock.now += 49 * 3600
    context = store.signal_context()
    assert context["focus"] is None and context["audio"] is None


def test_t6_05_the_travel_kinds_are_accepted_refused_and_403_like_the_others(http):
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    capabilities = http.client.get(http.base + "/setup").json()["capabilities"]
    assert "signals.travel" in capabilities["grants"] and "signals.travel" in capabilities["features"]
    assert {"journey.started", "journey.ended", "airplane.changed"} <= set(capabilities["events"])
    started = post(http, body("journey.started", event_id="a6000001-0000-4000-8000-000000000001",
                              occurred_at="2026-12-14T09:00:00+00:00"))
    assert started.status_code == 200 and started.json() == {"status": "accepted", "duplicate": False}
    stored = [row for row in http.store.signals() if row["kind"] == "journey.started"][0]
    assert stored["label"] is None and stored["data"] == {}
    ended = post(http, body("journey.ended", event_id="a6000001-0000-4000-8000-000000000002",
                            data={"minutes": 30}, occurred_at="2026-12-14T09:30:00+00:00"))
    assert ended.status_code == 200
    # The length's edges: five minutes and 1440 are the contract's ends; one either side is refused.
    shortest = post(http, body("journey.ended", event_id="a6000001-0000-4000-8000-000000000003",
                               data={"minutes": 5}))
    longest = post(http, body("journey.ended", event_id="a6000001-0000-4000-8000-000000000004",
                              data={"minutes": 1440}))
    assert shortest.status_code == 200 and longest.status_code == 200
    for event_id, minutes in (("a6000001-0000-4000-8000-000000000005", 4),
                              ("a6000001-0000-4000-8000-000000000006", 1441)):
        refused = post(http, body("journey.ended", event_id=event_id, data={"minutes": minutes}))
        assert refused.status_code == 422 and refusal_field(refused.json()) == "data.minutes"
    # Nothing on a travel event says what kind of vehicle it was.
    vehicle = post(http, body("journey.ended", event_id="a6000001-0000-4000-8000-000000000007",
                              data={"minutes": 30, "vehicle": "bus"}))
    assert vehicle.status_code == 422 and refusal_field(vehicle.json()) == "data.vehicle"
    # Airplane mode goes through the same state rule as a focus mode.
    on = post(http, body("airplane.changed", event_id="a6000001-0000-4000-8000-000000000008",
                         data={"state": "on"}))
    off = post(http, body("airplane.changed", event_id="a6000001-0000-4000-8000-000000000009",
                          data={"state": "off"}))
    assert on.status_code == 200 and off.status_code == 200
    bad_airplane = post(http, body("airplane.changed", event_id="a6000001-0000-4000-8000-00000000000a",
                                   data={"state": "paused"}))
    assert bad_airplane.status_code == 422 and refusal_field(bad_airplane.json()) == "data.state"
    labelled = post(http, body("airplane.changed", event_id="a6000001-0000-4000-8000-00000000000b",
                               label="home", data={"state": "on"}))
    assert labelled.status_code == 422 and refusal_field(labelled.json()) == "label"
    # The watched-place radius rises to 50 km: the top edge is accepted and one metre more is refused.
    assert (bridge.GEOFENCE_MIN_RADIUS, bridge.GEOFENCE_MAX_RADIUS) == (100, 50000)
    edge = http.store.request("geofences.set", {**SHOP, "radius_m": 50000}, idempotency_key="travel-edge")
    claimed = http.store.claim("phone", TOKEN)[0]
    assert claimed["arguments"]["radius_m"] == 50000
    http.store.complete("phone", TOKEN, edge["id"], claimed["lease"], {"status": "succeeded", "data": {}})
    assert http.store.geofences()[0]["radius_m"] == 50000
    # Ten kilometres is no longer the limit: the old edge is an ordinary place now.
    assert http.store.request("geofences.set", {**SHOP, "radius_m": 10000}, idempotency_key="travel-ten-km")
    with pytest.raises(http.api.device_api._bridge.BridgeError, match="radius_m"):
        http.store.request("geofences.set", {**SHOP, "radius_m": 50001}, idempotency_key="travel-too-big")
    # A family that is not shared is 403, and the feature has to be registered too.
    http.store.register("phone", "Phone", EXISTING_GRANTS + ["signals.devices"], TOKEN, APPS, features=FEATURES)
    assert post(http, body("journey.started", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f")).status_code == 403
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS,
                        features=[f for f in FEATURES if f != "signals.travel"])
    assert post(http, body("airplane.changed", event_id="0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f",
                           data={"state": "on"})).status_code == 403


def test_t6_06_phone_context_reads_travelling_and_airplane_at_their_edges(http):
    store, clock = http.store, http.clock
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    assert store.signal_context()["travelling"] is None and store.signal_context()["airplane"] is False

    def record(kind, **payload):
        answer = store.signal("phone", TOKEN, body(kind, event_id=str(uuid.uuid4()), occurred_at=clock.at(),
                                                  **payload))
        assert answer["status"] == "accepted", answer

    clock.now = datetime(2026, 12, 14, 9, 0, tzinfo=UTC).timestamp()
    record("journey.started")
    assert store.signal_context()["travelling"] == {"since": clock.at()}
    clock.now += 30 * 60
    record("journey.ended", data={"minutes": 30})
    assert store.signal_context()["travelling"] is None
    # An end with no start changes nothing.
    clock.now += 60
    record("journey.ended", data={"minutes": 5})
    assert store.signal_context()["travelling"] is None
    # A journey whose end never arrived is travelling for twelve hours and not a second more.
    clock.now += 60
    record("journey.started")
    since = clock.at()
    assert store.signal_context()["travelling"] == {"since": since}
    clock.now += 12 * 3600 - 1
    assert store.signal_context()["travelling"] == {"since": since}
    clock.now += 2
    assert store.signal_context()["travelling"] is None
    # A second journey started after that is travelling again.
    record("journey.started")
    assert store.signal_context()["travelling"] == {"since": clock.at()}
    clock.now += 60
    record("journey.ended", data={"minutes": 5})
    assert store.signal_context()["travelling"] is None

    # Airplane mode is on or off: the last change is what counts, and nothing is off by default.
    record("airplane.changed", data={"state": "on"})
    assert store.signal_context()["airplane"] is True
    clock.now += 60
    record("airplane.changed", data={"state": "off"})
    assert store.signal_context()["airplane"] is False
    clock.now += 60
    record("airplane.changed", data={"state": "on"})
    assert store.signal_context()["airplane"] is True
    # Two days on, nothing in the window is read: the phone is not still in airplane mode from a week ago.
    clock.now += 49 * 3600
    context = store.signal_context()
    assert context["airplane"] is False and context["travelling"] is None


def test_t6_06_the_focus_reordering_left_over_from_the_earlier_tests_leaves_the_last_mode_current(http):
    store, clock = http.store, http.clock
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)

    def record(kind, **payload):
        answer = store.signal("phone", TOKEN, body(kind, event_id=str(uuid.uuid4()), occurred_at=clock.at(),
                                                  **payload))
        assert answer["status"] == "accepted", answer

    clock.now = datetime(2026, 12, 14, 9, 0, tzinfo=UTC).timestamp()
    record("focus.changed", label="work", data={"state": "on"})
    assert store.signal_context()["focus"] == "work"
    clock.now += 60
    record("focus.changed", label="sleep", data={"state": "on"})
    assert store.signal_context()["focus"] == "sleep"
    # On A, on B, on A: the mode turned on last is the current one, not the one that was on first.
    clock.now += 60
    record("focus.changed", label="work", data={"state": "on"})
    assert store.signal_context()["focus"] == "work"
    clock.now += 60
    record("focus.changed", label="work", data={"state": "off"})
    assert store.signal_context()["focus"] == "sleep"


# --- the phone's answer does not wait for a job, and never leaves its profile ------------------


def test_t2_11_the_phone_is_answered_before_its_trigger_runs(http, monkeypatch):
    """A cron job is a full agent run. The phone must not hold its one-at-a-time sender behind one."""
    store, triggers = http.store, http.api.device_api._triggers
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    ran = []
    monkeypatch.setattr(triggers, "configured",
                        lambda home: [{"kind": "power.connected", "cron_job": "Slow job"}])

    def slow_execute(job, prompt_text):
        time.sleep(3)  # the shape of a real job; the assertion below is about the phone, not the sleep
        ran.append(job)
        return {"claimed": True, "success": True, "error": None}

    monkeypatch.setattr(triggers, "execute", slow_execute)
    started = time.monotonic()
    response = post(http, body("power.connected"))
    answered = time.monotonic() - started
    assert response.status_code == 200, response.text
    assert answered < 1.0, f"the phone waited {answered:.2f}s for a job it does not need"
    # Wait for the run to finish — a join, never a sleep.
    assert triggers.wait(timeout=20) is True, "the trigger's job never finished"
    assert ran == ["Slow job"]
    # A retried report runs nothing: the job happens once per event id.
    assert post(http, body("power.connected")).json()["duplicate"] is True
    assert triggers.wait(timeout=5) is True
    assert ran == ["Slow job"]
    assert triggers.running() == []


def test_t2_12_an_event_uses_the_home_of_the_profile_it_belongs_to(tmp_path, monkeypatch):
    """configured() reads one profile; the queue write and the job must run in that same one."""
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from hermes_constants import (
        get_hermes_home,
        get_hermes_home_override,
        reset_hermes_home_override,
        set_hermes_home_override,
    )

    api = load_dashboard_api("phone_signals_homes_api")
    home_a, home_b = tmp_path / "profile-a", tmp_path / "profile-b"
    for home, job in ((home_a, "A job"), (home_b, "B job")):
        home.mkdir()
        (home / "config.yaml").write_text(
            f"signals:\n  triggers:\n    - kind: power.connected\n      cron_job: {job}\n", encoding="utf-8")
    clock = Clock()
    store_b = api.device_api._bridge.Store(tmp_path / "b.db", clock=clock, home=home_b)
    store_b.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    monkeypatch.setattr(api.device_api, "store", lambda profile=None: store_b)
    monkeypatch.setattr(api.device_api, "profile_names", lambda: ["default"])
    monkeypatch.setattr(api.device_api._replies, "reconcile", lambda value: None)
    monkeypatch.setattr(api.device_api._replies, "cron_api_available", lambda: True)

    jobs, commits = [], []

    def execute(job, prompt_text):
        jobs.append((job, get_hermes_home_override()))
        return {"claimed": True, "success": True, "error": None}

    monkeypatch.setattr(api.device_api._triggers, "execute", execute)
    queue = types.ModuleType("awareness.queue")
    queue.Change = lambda **fields: fields
    queue.ChangeSource = types.SimpleNamespace(push="push")
    queue.commit_tick = lambda account, changes, cursor, *, source: commits.append(get_hermes_home_override())
    package = types.ModuleType("awareness")
    package.queue = queue
    monkeypatch.setitem(sys.modules, "awareness", package)
    monkeypatch.setitem(sys.modules, "awareness.queue", queue)

    app = FastAPI()
    app.include_router(api.router, prefix="/api/plugins/hermes-mobile-app-connector")
    client = TestClient(app)
    process_home = set_hermes_home_override(home_a)  # the dashboard is serving A throughout
    try:
        assert get_hermes_home() == home_a
        response = client.post("/api/plugins/hermes-mobile-app-connector/devices/phone/events",
                               json=body("power.connected"), headers={"X-Hermes-Mobile-Device-Token": TOKEN})
        assert response.status_code == 200, response.text
        assert api.device_api._triggers.wait(timeout=20) is True
    finally:
        reset_hermes_home_override(process_home)
    assert jobs == [("B job", str(home_b))], jobs
    assert commits == [str(home_b)], commits


# --- the edges of the context ------------------------------------------------------------------


def test_t2_13_asleep_starts_at_nine_in_the_evening_and_not_a_minute_before(http):
    store, clock = http.store, http.clock
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    clock.now = datetime(2026, 12, 14, 20, 59, tzinfo=UTC).timestamp()
    assert store.signal("phone", TOKEN, body("power.connected", event_id=str(uuid.uuid4()),
                                             occurred_at=clock.at()))["duplicate"] is False
    assert store.signal_context()["asleep"] is False, "a charge at 20:59 is not the night"
    clock.now = datetime(2026, 12, 14, 21, 0, tzinfo=UTC).timestamp()
    store.signal("phone", TOKEN, body("power.connected", event_id=str(uuid.uuid4()), occurred_at=clock.at()))
    assert store.signal_context()["asleep"] is True, "a charge at 21:00 is"


def test_t2_14_sleep_ended_ends_the_night(http):
    store, clock = http.store, http.clock
    store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    clock.now = datetime(2026, 12, 14, 23, 0, tzinfo=UTC).timestamp()
    store.signal("phone", TOKEN, body("power.connected", event_id=str(uuid.uuid4()), occurred_at=clock.at()))
    assert store.signal_context()["asleep"] is True
    clock.now = datetime(2026, 12, 15, 6, 30, tzinfo=UTC).timestamp()
    store.signal("phone", TOKEN, body("sleep.ended", event_id=str(uuid.uuid4()), occurred_at=clock.at(),
                                      data={"minutes": 420}))
    assert store.signal_context()["asleep"] is False, "a sleep session that ended ends the night"

def test_t2_09_a_a_run_in_progress_is_not_a_missing_job(http, monkeypatch):
    """Hermes claims one run per job at a time. "Already being fired" is that rule, not a missing job."""
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    triggers, reported, joined = http.api.device_api._triggers, [], []
    monkeypatch.setattr(triggers, "configured", lambda home: [{"kind": "power.connected", "cron_job": "Evening check"}])
    monkeypatch.setattr(triggers, "report_missing", lambda store, job, error: reported.append(job))
    monkeypatch.setattr(triggers, "report_joined", lambda job: joined.append(job))

    def answer(text):
        monkeypatch.setattr(triggers, "execute", lambda job, prompt_text, text=text: {
            "claimed": False, "success": False, "error": text})

    answer("Job is already being fired by the scheduler; not run again.")
    assert post(http, body("power.connected", event_id="3a4b5c6d-7081-4a9b-8c9d-3e4f5a6b7c8d")).status_code == 200
    assert triggers.wait(timeout=20) is True
    assert joined == ["Evening check"], "a run in progress was not recorded as a join"
    assert reported == [], "a run in progress was reported as a missing job"

    # The missing-job slot is untouched: a job that really is gone gets its one report, here on the first look.
    answer("Cron job 'Evening check' not found.")
    assert post(http, body("power.connected", event_id="4a5b6c7d-8192-4aab-8c9d-4e5f6a7b8c9d")).status_code == 200
    assert triggers.wait(timeout=20) is True
    assert reported == ["Evening check"], "a job that is gone was not reported once"
    # And a second event that finds it gone says nothing more.
    assert post(http, body("power.connected", event_id="5a6b7c8d-92a3-4abb-8c9d-5e6f7a8b9c0d")).status_code == 200
    assert triggers.wait(timeout=20) is True
    assert reported == ["Evening check"], "a missing job was reported more than once"


def test_t2_09_b_each_of_hermes_answers_is_read_for_what_it_says(http, monkeypatch):
    """Four answers from Hermes's own claim and resolver, and what each one means for the user's trigger."""
    http.store.register("phone", "Phone", GRANTS, TOKEN, APPS, features=FEATURES)
    triggers, reported, joined = http.api.device_api._triggers, [], []
    monkeypatch.setattr(triggers, "configured", lambda home: [{"kind": "power.connected", "cron_job": "Evening check"}])
    monkeypatch.setattr(triggers, "report_missing", lambda store, job, error: reported.append(job))
    monkeypatch.setattr(triggers, "report_joined", lambda job: joined.append(job))

    answers = [
        ("Job is already being fired by the scheduler; not run again.", "joined"),
        ("Already being fired by the scheduler; not run again.", "joined"),
        ("Cron job 'Evening check' not found.", "missing"),
        ("Job name 'Evening check' is ambiguous — matches 2 jobs: aaa, bbb. Try the id.", "missing"),
        ("Job no longer exists; nothing to run.", "missing"),
        ("Script path resolves outside the scripts directory", "failed"),
    ]
    for index, (text, expected) in enumerate(answers):
        monkeypatch.setattr(triggers, "execute", lambda job, prompt_text, text=text: {
            "claimed": False, "success": False, "error": text})
        assert triggers.classify(text) == expected, (text, triggers.classify(text))
        del reported[:], joined[:]
        # A fresh job name per answer, so the once-only report does not mask a second reading.
        job = f"Evening check {index}"
        monkeypatch.setattr(triggers, "configured",
                            lambda home, job=job: [{"kind": "power.connected", "cron_job": job}])
        assert post(http, body("power.connected", event_id=str(uuid.uuid4()))).status_code == 200
        assert triggers.wait(timeout=20) is True
        if expected == "joined":
            assert joined == [job] and reported == [], text
        elif expected == "missing":
            assert reported == [job] and joined == [], text
        else:
            assert reported == [] and joined == [], text
