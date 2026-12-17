"""Handing a phone's event to the profile's Awareness queue, when this Hermes has one.

The queue is ``awareness.queue`` from Hermes' watching work: one row per changed item, which its triage
reads in batches. A phone event is one more change among the mail and the calendar, with the app
``hermes-mobile`` and the event's own id, so a retry of the same event is a re-read the queue ignores.

A Hermes without that module loses nothing: the event is still accepted here, and this does nothing.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("hermes-mobile-device-access")

APP = "hermes-mobile"


def account(device) -> str:
    """The queue's account for one paired phone: stable, and the same on every event it reports."""
    return f"{APP}:{device}"


def summary(signal) -> dict:
    """What the queue keeps of the event: the user's own name, if the event has one, and its values.

    Never the phone's report itself: no coordinates, no network names, no text the user did not type.
    """
    values = {}
    if signal.get("label"):
        values["label"] = str(signal["label"])
    for key, value in (signal.get("data") or {}).items():
        values[str(key)] = str(value)
    return values


def available() -> bool:
    """Whether this Hermes can take a phone event into its queue."""
    try:
        from awareness.queue import Change, ChangeSource, commit_tick  # noqa: F401
    except Exception:  # noqa: BLE001 - any failure here means this Hermes has no such queue
        return False
    return True


def hand_off(device, signal, home=None) -> bool:
    """One change in the profile's awareness queue. True when it was written.

    *home* is the profile the event belongs to: the write is made with that home bound, so an event for one
    profile never lands in another's queue while the process is serving a different one.
    """
    try:
        from awareness.queue import Change, ChangeSource, commit_tick
    except Exception:  # noqa: BLE001 - any failure here means this Hermes has no such queue
        return False
    token = None
    if home is not None:
        try:
            from hermes_constants import set_hermes_home_override

            token = set_hermes_home_override(home)
        except ImportError:  # outside Hermes there is no home to bind
            token = None
    try:
        # No cursor: a phone has no position in a feed to remember.
        commit_tick(account(device),
                    [Change(app=APP, item_id=signal["event_id"], kind=signal["kind"], summary=summary(signal))],
                    None, source=ChangeSource.push)
    except Exception:
        logger.exception("Could not hand a phone event to awareness; the event is stored either way")
        return False
    finally:
        if token is not None:
            try:
                from hermes_constants import reset_hermes_home_override

                reset_hermes_home_override(token)
            except Exception:  # noqa: BLE001 - the scope has gone; the request is ending either way
                logger.debug("Could not reset the profile scope after a hand-off")
    return True
