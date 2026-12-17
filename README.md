# Hermes Mobile Signals

Give Hermes a way to respond to events on your phone without waiting for you to type a prompt.

Imagine you’ve just landed. Switching off airplane mode could prompt a workflow to pull up your hotel booking. The phone only needs to report the change. The workflow, with access to your booking, decides what to do next.

This independent reference implementation covers the **signal** part: Kotlin and Swift cores, platform hooks and a modified Hermes Mobile connector. It is not an official mobile app or a bundled travel assistant.

## What happens when the network fails?

A phone sends a completed workout. Hermes saves it, but the reply never arrives. When the phone retries, the connector recognises the same event and stores it only once. A separate gym check-in can trigger a configured job. The [simulated week](mobile-pack/fake-phone/week.json) exercises both cases against a real Hermes dashboard.

| Component | What to inspect |
| --- | --- |
| [Event contract](mobile-pack/APP-CONTRACT-SIGNALS.md) | Opt-in event families, payload limits and retry behaviour |
| [Kotlin](mobile-pack/core-kotlin/) and [Swift](mobile-pack/core-swift/) | Two implementations using the same [test vectors](mobile-pack/vectors/) |
| [Platform hooks](mobile-pack/platform/) | Android examples compiled against stubs and iOS examples checked by the Swift parser. Device integration and permissions belong to the host app. |
| [Connector](hermes-mobile-app-connector/device/bridge.py) | Accept or reject events, handle retries and pass signals to configured jobs or compatible Awareness builds |

Sharing is opt-in. The simulated week checks, for example, that driving events stay on the phone when permission is withheld. A journey signal does not identify the vehicle. A missing meal log is not proof that somebody skipped lunch.

## Run the checks

From the repository root with Python 3, a JDK, `kotlinc` and Swift on your PATH:

```sh
python3 mobile-pack/vectors/check.py
(cd mobile-pack/core-kotlin && ./test.sh)
(cd mobile-pack/core-swift && swift test)
python3 mobile-pack/platform/android/check_stubs.py
python3 mobile-pack/platform/ios/check_citations.py
python3 mobile-pack/fake-phone/test_checks.py
```

For the end-to-end run, use Linux with user and network namespaces enabled and a disposable Hermes Agent checkout with its Python virtual environment (`.venv`), dashboard dependencies and prebuilt web UI. Set `HERMES_REPO` to that checkout’s absolute path. The script runs simulated phones, not your personal phone.

```sh
work=$(mktemp -d)
bash mobile-pack/fake-phone/run-week.sh "$work" "$HERMES_REPO" "$PWD/hermes-mobile-app-connector" "$work/run.log"
```

The reference run passed 97 checks against the Hermes [backend snapshot](https://github.com/NousResearch/hermes-agent/commit/92e64d35744ceffeb228e0d65848ff5297c2030a), using existing dashboard assets. These are simulated events, not field tests on physical devices. See the [review guide](mobile-pack/REVIEW-GUIDE.md) for a walkthrough.

## Licence and upstream

[MIT](LICENSE). The bundled connector adapts [Nous Research’s Hermes Mobile App Connector](https://github.com/NousResearch/hermes-official-plugins/tree/4ddf7c2c7ed6d4664e7c17b24f17c20e94225116/hermes-mobile-app-connector) with device, notification, watched-place and phone signal support. Its [upstream MIT notice](hermes-mobile-app-connector/LICENSE) is retained.
