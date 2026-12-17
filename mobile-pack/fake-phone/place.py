#!/usr/bin/env python3
"""The fake phone's set-up of the user's "home area": one watched place, thirty kilometres round home.

    python3 place.py <connector-dir> <hermes-home> <device> <device-token> <label> <radius-m> <lat> <lng>

The host's own store decides what a place may be. This asks it for the place the way the plugin's
`geofences.set` tool does, confirms it as the phone would, and prints what the host now holds. The radius is
the whole point: the limit used to be 10 km and is 50 km now, so a "home area" place can cover leaving town.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str]) -> int:
    connector, home, device, token, label, radius, latitude, longitude = argv[1:9]
    bridge = load(Path(connector) / "device" / "bridge.py", "host_bridge")
    databases = sorted(Path(home).glob("**/bridge.db")) or sorted(
        (Path(connector) / "plugin-data" / "hermes-mobile-device-access").glob("*.db")
    )
    if not databases:
        print(json.dumps({"error": "no host database yet"}))
        return 1
    store = bridge.Store(databases[0], home=Path(home))
    arguments = {
        "label": label,
        "note": "out of town and home again",
        "latitude": float(latitude),
        "longitude": float(longitude),
        "radius_m": int(radius),
    }
    request = store.request("geofences.set", arguments, idempotency_key=f"week-{label}")
    claimed = store.claim(device, token)[0]
    store.complete(
        device, token, request["id"], claimed["lease"], {"status": "succeeded", "data": {"id": request["id"]}}
    )
    places = [place for place in store.geofences() if place["label"] == label]
    print(json.dumps({"label": label, "radius_m": places[0]["radius_m"] if places else None}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
