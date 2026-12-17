# Review guide

The material in the order to read it. Start with the first three items for an overview.

1. **[The simulated week](fake-phone/week.json)**: follow the events through a lost reply, an outage and recovery.
2. **[The contract](APP-CONTRACT-SIGNALS.md)**: what the phone may say, what it never says, and how it behaves when the host is away; about 10 minutes.
3. **[The shared test cases](vectors/)**: the one list both cores must pass, so Android and iPhone cannot drift apart; start with `vectors/events.json`; about 10 minutes.
4. **[One core](core-kotlin/src/hooks/Hooks.kt)**: the mappers that decide what is worth sending (the Swift core matches it case for case); about 10 minutes.
5. **[The connector](../hermes-mobile-app-connector/device/bridge.py)**: what the host accepts, refuses and remembers; about 15 minutes.
6. **[The next events](NEXT-EVENTS.md)**: what the same pattern could carry next, if this is the right direction; about 5 minutes.