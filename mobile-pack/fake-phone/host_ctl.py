#!/usr/bin/env python3
"""Talk to the fake phone's Hermes dashboard: wait for it, and pair the phone with it.

    python3 host_ctl.py forward  <port> <dashboard-base-url> <session-token>
    python3 host_ctl.py wait     <base-url> <session-token>
    python3 host_ctl.py register <base-url> <session-token> <device-id> <device-token> \
        <grants-csv> <features-csv>

The dashboard on this Hermes gates every `/api/plugins/...` request behind its own session token, so the fake
phone's transport presents one; the phone's own credential is the device token, which is what the connector
checks. Neither is written anywhere.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request


def call(method: str, url: str, session: str, body: dict | None = None) -> tuple[int, str]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)  # noqa: S310 - loopback, operator-chosen
    request.add_header("X-Hermes-Session-Token", session)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:  # noqa: S310 - loopback
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as failure:
        return failure.code, failure.read().decode()


def forward(port: int, target: str, session: str) -> int:
    """Stand in for the gateway the real app talks to: the phone sends its device token, and this adds the
    dashboard's own session header to the request before it reaches the plugin.

    The dashboard gates every `/api/plugins/...` request behind a session token a phone cannot have, and the
    gateway a real phone pairs with does not. Keeping the substitution here, in a loopback-only stand-in,
    is what lets every event POST carry the device token and nothing else.
    """
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def relay(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            headers = {
                name: value
                for name, value in self.headers.items()
                if name.lower() in ("x-hermes-mobile-device-token", "content-type")
            }
            headers["X-Hermes-Session-Token"] = session
            request = urllib.request.Request(  # noqa: S310 - loopback
                f"{target}{self.path}", data=body, method=self.command
            )
            for name, value in headers.items():
                request.add_header(name, value)
            try:
                with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310 - loopback
                    status, payload = answer.status, answer.read()
            except urllib.error.HTTPError as failure:
                status, payload = failure.code, failure.read()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = relay
        do_PUT = relay
        do_POST = relay

        def log_message(self, *args) -> None:  # keep the week's log clean
            return

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"FORWARD 127.0.0.1:{port} -> {target} (adds the dashboard's session header)", flush=True)
    server.serve_forever()
    return 0


def wait(base: str, session: str) -> int:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            status, text = call("GET", f"{base}/setup", session)
        except Exception:  # the socket is not up yet
            time.sleep(1)
            continue
        if status == 200:
            print(f"SETUP {status} {text[:120]}")
            return 0
        time.sleep(1)
    print("SETUP never answered")
    return 1


def register(base: str, session: str, device: str, token: str, grants: str, features: str) -> int:
    body = {
        "name": "Fake phone",
        "grants": [item for item in grants.split(",") if item],
        "token": token,
        "scope": {"notification_apps": []},
        "features": [item for item in features.split(",") if item],
    }
    status, text = call("PUT", f"{base}/devices/{device}", session, body)
    print(f"REGISTER {device} {status} {text[:200]}")
    return 0 if status == 200 else 1


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    if argv[1] == "forward":
        return forward(int(argv[2]), argv[3], argv[4])
    if argv[1] == "wait":
        return wait(argv[2], argv[3])
    if argv[1] == "register":
        return register(argv[2], argv[3], argv[4], argv[5], argv[6], argv[7])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
