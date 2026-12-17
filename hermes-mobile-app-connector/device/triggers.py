"""Jobs the user asked to run when the phone reports something.

In the profile's ``config.yaml``:

```yaml
signals:
  triggers:
    - kind: checkin.tapped
      label: gym            # optional: only this name
      cron_job: Gym book    # an existing cron job, by id or by name
```

A trigger runs an existing Hermes cron job through Hermes' own event path for cron jobs
(``tools.cronjob_tools.execute_job_for_event``, the one its webhook routes use), so a run's claiming,
in-flight dedupe and delivery stay Hermes'. It runs once per event id: a retried report runs nothing.

Nothing runs without a trigger written here, and a job that is no longer there is reported once and
skipped, not on every event that would have run it.
"""
from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger("hermes-mobile-device-access")

# A trigger's job reference is a cron job's id or name; both are short in Hermes.
JOB_MAX = 120
KIND_MAX = 64
# Hermes's own words, from tools/cronjob_tools.py (`_claim_for_manual_run`) and cron/jobs.py (`resolve_job_ref`).
IN_FLIGHT = "already being fired"
MISSING = ("not found", "ambiguous", "no longer exists")
THREAD_NAME = "phone-signal-trigger"

_running = set()
_lock = threading.Lock()


def configured(home) -> list:
    """``signals.triggers`` from the profile's config.yaml: the jobs the user asked to run, in order.

    Read through Hermes' own config loader with the profile's home bound, so it reads this profile's
    file and no other. A value that is not a trigger is skipped rather than failing the phone's event.
    """
    if home is None:
        return []
    try:
        from hermes_cli.config import load_config_readonly
        from hermes_constants import (
            reset_hermes_home_override,
            set_hermes_home_override,
        )
    except Exception:  # noqa: BLE001 - outside Hermes there is no config to read
        return []
    try:
        token = set_hermes_home_override(home)
        try:
            config = load_config_readonly()
        finally:
            reset_hermes_home_override(token)
        signals = config.get("signals")
        triggers = signals.get("triggers") if isinstance(signals, dict) else None
    except Exception:
        logger.exception("Could not read signals.triggers; no trigger will run")
        return []
    found = []
    for item in triggers if isinstance(triggers, list) else []:
        if not isinstance(item, dict):
            continue
        kind, job, label = item.get("kind"), item.get("cron_job"), item.get("label")
        if not isinstance(kind, str) or not kind.strip() or not isinstance(job, str) or not job.strip():
            continue
        if label is not None and not isinstance(label, str):
            continue
        found.append({"kind": kind.strip()[:KIND_MAX], "label": label, "cron_job": job.strip()[:JOB_MAX]})
    return found


def prompt(signal) -> str:
    """What the job is told: what happened, when the phone saw it, and the values it carries."""
    parts = [f"The phone reported {signal['kind']} at {signal['occurred_at']}."]
    if signal.get("label"):
        parts.append(f"Its name is {signal['label']}.")
    for key, value in (signal.get("data") or {}).items():
        parts.append(f"{key}: {value}.")
    return " ".join(parts)


def execute(job, extra_prompt):
    """Fire one existing cron job, the way Hermes' webhook routes do."""
    from tools.cronjob_tools import execute_job_for_event
    return execute_job_for_event(job, extra_prompt)


def classify(error) -> str:
    """What one of Hermes's answers means for the user's trigger.

    Three readings, because Hermes's claim refuses a second run of the same job while one is in flight, and that
    is not a job that has gone missing: it is the same job, already running, and this event joins it.
    """
    text = str(error or "").lower()
    if IN_FLIGHT in text:
        return "joined"
    if any(marker in text for marker in MISSING):
        return "missing"
    return "failed"


def report_joined(job):
    """Say that this event joined a run that was already going: one run covers the burst."""
    logger.info("A trigger's job was already running; this event joined the run in progress: %s", job)


def report_missing(store, job, error):
    """Say once that a trigger names a job that is not there."""
    logger.warning("A trigger names a cron job this Hermes does not have: %s (%s)", job, error)


def fire(store, signal) -> list:
    """Run every trigger the user wrote for this event, on this thread. Returns the jobs that ran."""
    ran = []
    for trigger in configured(store.home):
        if trigger["kind"] != signal["kind"]:
            continue
        wanted = trigger.get("label")
        if wanted is not None and wanted != signal.get("label"):
            continue
        try:
            answer = execute(trigger["cron_job"], prompt(signal))
        except Exception as error:  # noqa: BLE001 - a missing tool or a broken job: the report still stands
            answer = {"claimed": False, "success": False, "error": str(error)}
        error = answer.get("error")
        if error:
            reading = classify(error)
            if reading == "joined":
                report_joined(trigger["cron_job"])
            elif reading == "missing":
                if store.trigger_first_report(trigger["cron_job"]):
                    report_missing(store, trigger["cron_job"], error)
            else:
                logger.warning("A trigger's job did not start: %s (%s)", trigger["cron_job"], error)
            continue
        ran.append(trigger["cron_job"])
    return ran


def fire_in_background(store, signal) -> threading.Thread:
    """The same run, on a worker thread, with the profile's home bound for the whole of it.

    A cron job is a full agent run and takes minutes; the phone's report is answered before this starts,
    so its one-at-a-time sender never stalls behind a job it does not need. The thread is a daemon: when
    the dashboard stops, a job that is still running stops with it (see the README), and the event it
    came from is already accepted, so the phone's retry is a duplicate that runs nothing.
    """
    home = store.home
    thread = threading.Thread(target=_bound_run, args=(store, signal, home), name=THREAD_NAME, daemon=True)
    with _lock:
        _running.add(thread)
    thread.start()
    return thread


def _bound_run(store, signal, home):
    """One trigger run, in the profile the config came from: the binding travels with the thread."""
    token = None
    try:
        try:
            from hermes_constants import set_hermes_home_override

            if home is not None:
                token = set_hermes_home_override(home)
        except ImportError:  # outside Hermes there is no home to bind
            token = None
        fire(store, signal)
    except Exception:
        logger.exception("A trigger run failed")
    finally:
        if token is not None:
            try:
                from hermes_constants import reset_hermes_home_override

                reset_hermes_home_override(token)
            except Exception:  # noqa: BLE001 - the scope has gone; the thread is ending either way
                logger.debug("Could not reset the profile scope after a trigger run")
        with _lock:
            _running.discard(threading.current_thread())


def running() -> list:
    """The trigger runs still going, for a caller that has to wait for them."""
    with _lock:
        return [thread for thread in _running if thread.is_alive()]


def wait(timeout=None) -> bool:
    """Join the trigger runs started here. True when none is left; False when *timeout* came first."""
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        with _lock:
            threads = list(_running)
        if not threads:
            return True
        for thread in threads:
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            thread.join(remaining)
        with _lock:
            left = [thread for thread in _running if thread.is_alive()]
        if not left:
            return True
        if deadline is not None and time.monotonic() >= deadline:
            return False
