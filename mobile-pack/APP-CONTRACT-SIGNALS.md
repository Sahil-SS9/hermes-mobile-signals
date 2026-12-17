# App-side contract: the phone reports what the system noticed

What the Hermes mobile app has to do for the phone to tell Hermes about ordinary things as they happen: the
charger, the start of the day, a workout, driving, a tap on a widget or a tag, crossing the edge of a watched
place. The host side is `hermes-mobile-app-connector`; the events route it already has is described in
`APP-CONTRACT.md` §5, and §5 below is that section with more bodies on it.

Nothing changes for an app that implements none of it. Each family is independent: an app can ship the charger
and nothing else, and its registrations are exactly what they are today.

The core that decides all of this is here, twice, so the app team can copy either one instead of reading prose:
`../core-kotlin/` and `../core-swift/`. The vectors in `../vectors/` are the same cases in a file, and
`../vectors/check.py` checks the vectors against this document.

## 1. Discovering what the host understands

`GET /setup` `capabilities` gains `events`, and its `grants` list gains the ten families below. An app that
finds no `events` entry sends no signals: an older plugin answers `422` to a body with a `kind` in it.

The `events` list holds kind names, the same strings §4 uses, not the single `geofence` type the route takes
today. Both are accepted on the same route, told apart by the body: a body with `type` is a place crossing as
`APP-CONTRACT.md` describes, a body with `kind` is one of these.

`PUT /devices/{device_id}` allows at most 32 grant names (it was 16 before the signal families). The connector
already defines twelve other grants, so a phone that turns all ten families on registers twenty-two names. An
app still registers only the grants it implements, rather than asking the user to choose between the charger and
their calendar.

## 2. Registering the families

`features` gains the same ten names; a family is offered to the user only when both its feature and its grant
are registered. `grants` gains them like any other grant.

| Family | Feature | Grant | Kinds |
|---|---|---|---|
| Charger | `signals.power` | `signals.power` | `power.connected`, `power.disconnected` |
| Rhythm | `signals.rhythm` | `signals.rhythm` | `day.started` |
| Health | `signals.health` | `signals.health` | `sleep.ended`, `workout.ended` |
| Food | `signals.food` | `signals.food` | `meal.logged` |
| Network | `signals.network` | `signals.network` | `network.joined`, `network.lost` |
| Focus | `signals.focus` | `signals.focus` | `focus.changed` |
| Devices | `signals.devices` | `signals.devices` | `audio.connected`, `audio.disconnected` |
| Travel | `signals.travel` | `signals.travel` | `journey.started`, `journey.ended`, `airplane.changed` |
| Driving | `signals.driving` | `signals.driving` | `drive.started`, `drive.ended` |
| Taps | `signals.taps` | `signals.taps` | `checkin.tapped`, `tag.tapped` |
| Places | `geofences` (already exists) | `location.geofence` (already exists) | `place.arrived`, `place.left` |

The feature and the grant are separate on purpose. The grant is the user's decision and lives behind the system's
own prompt (Health, background location, notification access); the feature is what this build can do at all,
which is how an iOS build says it has no notification reading and how a build without an NFC reader says it
cannot report tags.

Turning a family off registers at once, as `APP-CONTRACT.md` §6 says for its three switches. The app deletes
that family's queued events when it does: `403` from the host does the same thing from the other end.

## 3. What the user is shown

One switch per family, off by default, worded as what is sent and not as what is read:

| Family | Switch | Under it |
|---|---|---|
| Charger | "Charger" | Nothing further; the system raises no prompt. |
| Rhythm | "Day started" | Nothing further. Say it is the first unlock after the night or the morning alarm. |
| Health | "Sleep and workouts" | The system's Health prompt. Say that only how long, and which activity, is sent. |
| Food | "Meals" | The system's Health prompt. Say that only the meal type and today's total kilocalories are sent; no food names. |
| Network | "Known networks" | The user's own names for networks they list. Say the network's identifier stays on the phone. On Android this asks for location permission. |
| Focus | "Focus modes" | The user's own names for the modes they choose to share. Say the system's own name for the mode stays on the phone. |
| Devices | "Audio devices" | The user's own names for audio devices they list. Say the device's identifier stays on the phone. On Android this asks for the permission to see connected Bluetooth devices. |
| Travel | "Travel" | Say that time in a vehicle and airplane mode are sent, and that the phone cannot tell one kind of vehicle from another. On Android this asks for the physical activity permission; on iOS for Motion & Fitness. |
| Driving | "Driving" | Nothing further. Say it is CarPlay or Android Auto connecting. |
| Taps | "Taps and tags" | Nothing further. The user's own names are the only text that leaves. |

These ten are the whole product of the app side. The list of watched places, its own screen and its own switch,
are already described in `APP-CONTRACT.md` §3 and §6 and are unchanged.

## 4. The event body

```json
{"kind": "workout.ended", "event_id": "b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1",
 "occurred_at": "2026-12-14T07:42:10+00:00", "label": null,
 "data": {"activity": "run", "minutes": 31}}
```

Exactly those five keys, nothing else, in that order. `null` and `{}` are sent, not omitted (a body without
`label` is refused like any other missing key).

| Key | Value |
|---|---|
| `kind` | One of the twenty names in §2. |
| `event_id` | A UUID version 4, lower case, made once when the event is recorded and reused for every retry of it. |
| `occurred_at` | When the system reported it, from the phone's clock, as RFC 3339 with an explicit offset and no fraction of a second: `2026-12-14T07:42:10Z` or `2026-12-14T07:42:10+00:00`. |
| `label` | `null`, or the user's own name for the place or the tap: 1 to 32 characters, `a-z`, `0-9` and `-`, starting with a letter or a digit. |
| `data` | Exactly the keys its kind has, no others; `{}` for the kinds with none. |

| Kind | `label` | `data` |
|---|---|---|
| `power.connected`, `power.disconnected` | `null` | `{}` |
| `day.started` | `null` | `{"source": "unlock"}` or `{"source": "alarm"}` |
| `sleep.ended` | `null` | `{"minutes": 0}` to `{"minutes": 1440}` |
| `workout.ended` | `null` | `{"activity": "run"}`, `walk`, `cycle`, `swim`, `strength`, `hiit`, `yoga`, `other`; `{"minutes": 1}` to `{"minutes": 600}` |
| `meal.logged` | `null` | `{"meal": "breakfast" \| "lunch" \| "dinner" \| "snack" \| "unknown", "kcal_today": 0..20000 or null}` |
| `network.joined`, `network.lost` | the user's name for a known network | `{}` |
| `focus.changed` | the user's name for a mode they share | `{"state": "on"}` or `{"state": "off"}` |
| `audio.connected`, `audio.disconnected` | the user's name for a known audio device | `{}` |
| `journey.started` | `null` | `{}` |
| `journey.ended` | `null` | `{"minutes": 5}` to `{"minutes": 1440}` |
| `airplane.changed` | `null` | `{"state": "on"}` or `{"state": "off"}` |
| `drive.started`, `drive.ended` | `null` | `{}` |
| `checkin.tapped`, `tag.tapped` | the name the user gave the widget or the tag | `{}` |
| `place.arrived`, `place.left` | the place's label | `{}` |

`meal.logged` is "the user logged food". `meal` is the meal type the health store recorded, never guessed from
the time. `kcal_today` is the whole number of kilocalories logged so far on the phone's local day, rounded down, or
`null` when no record of the day carries energy. An app writes several records for one meal, so the phone sends at
most one `meal.logged` per (local date, `meal`) for the four named meals, and for `unknown` at most one per
60-minute window starting at the first record. `occurred_at` is the earliest record's start time in the group, and
`kcal_today` is computed when the event is recorded. **No food names, ever**: Android's `NutritionRecord.name` and
iOS's `HKMetadataKeyFoodType` are never read.

`network.*` carries the user's name for a known network, kept in the user's own list on the phone (its own
identifier for each, plus the label). The identifier never leaves the phone. A network that is not on the list
sends nothing. A `network.lost` is held for 60 seconds: if the same label rejoins within that time, neither event
is sent; a `network.joined` is sent straight away unless it cancels a held `network.lost`.

`focus.changed` is the phone turning one of the modes the user chose to share on or off. The phone keeps that
list of modes itself, each with a label; a mode that is not on the list sends nothing, and the system's own name
for the mode is never sent, only the user's label. `state` is `on` or `off`.

`audio.*` carries the user's name for a known audio device, kept in the user's own list on the phone (its own
identifier for each, plus the label). The identifier, such as a Bluetooth address, never leaves the phone. A
device that is not on the list sends nothing.

Both hold a flap for 60 seconds, the same rule as a network: an `off` or `disconnected` is held, and if the same
label returns within that time neither event is sent; a later return with no flush in between sends both, in
order, the held one at the moment it was reported and the return at its own.

`journey.*` is time in a vehicle. The phone cannot tell a car from a bus, a train or a tram, and never says which.
A vehicle segment counts only once it reaches **5 minutes**; a shorter segment sends nothing. `journey.started` is
sent when the journey reaches 5 minutes, with `occurred_at` at the moment the vehicle segment began, and
`journey.ended` follows when the journey ends, with its length in whole minutes, **rounded down** (a journey of 30
minutes 59 seconds reports `30`, never `31`), from `5` to `1440`; a longer journey reports `1440`. Stops of **under 3
minutes** inside a journey join one journey. A stop of 3 minutes or longer ends the journey where the vehicle
stopped, and the next segment is a new one. A journey learnt late keeps its true times: iOS may only learn of one
when the app next wakes.

`airplane.changed` is airplane mode turning `on` or `off`. An `on` is held for **5 minutes**: if it turns `off`
within that time neither event is sent. An `on` still held after 5 minutes is sent with its true time, and an `off`
with no flush in between sends both, in order: the `on` at the time it was turned on, and the `off` at its own. An
`off` with no `on` held is sent straight away.

The label rules are deliberately narrow: lower case, letters and digits, dashes. A name the user typed with a
capital or an apostrophe is folded locally into one that passes (`Ada's Gym` → `adas-gym`) or the tap is not
recorded; the app never sends the typed text.

Never sent, in any kind, and refused by the host if it appears: coordinates, network names or identifiers, food
names, the system's own name for a focus mode, audio device identifiers, the kind of vehicle (the phone cannot tell
one from another), tag serials, notification text, screen content, health values other than the two above, free
text the user did not type as a name.

## 5. The one request the phone starts (extends `APP-CONTRACT.md` §5)

Same route, same header, same pairing token:

```
POST /api/plugins/hermes-mobile-app-connector/devices/{device_id}/events?profile=…
X-Hermes-Mobile-Device-Token: <pairing token>
Content-Type: application/json
```

A body with `kind` in it is a signal; a body with `type` in it is a place crossing, exactly as
`APP-CONTRACT.md` §5 describes, and nothing about that case changes. A body with both, or with neither, is
refused.

`event_id` is reused for every retry of the same event, which makes a retry a no-op. The host remembers ids for
at least seven days, because the outbox in §7 may hold an event that long.

The answer:

| Answer | Body | What the phone does |
|---|---|---|
| `200` | `{"status": "accepted", "duplicate": false}` | Delete it from the outbox. |
| `200` | `{"status": "accepted", "duplicate": true}` or `{"status": "duplicate"}` | Already seen: delete it, count it separately. |
| `422` | `{"detail": …}` naming a field | Delete it, count it in a local "rejected" counter shown in settings, never retry. |
| `403` | any | Delete every queued event of that family, stop recording that family until a registration says the grant is on. |
| `401` | any | Keep everything, stop sending, show "pair again". |
| `409` | `{"reason": "not_confirmed"}` on a `place.*` event | Keep this one aside, send the others, and send this one again once the place is confirmed (`APP-CONTRACT.md` §3, `geofences.set`). |
| `429` | any, read `Retry-After` | Keep, retry after those seconds, or use the backoff in §7 when the header is absent. |
| `5xx`, a timeout, no network | — | Keep, retry with backoff. |
| anything else | — | Keep, retry with backoff, and count it: a host that answers something unexpected is a host worth noticing. |

`422` is a bug in this app, not in the user's data: it counts and it stops. The host validates the body it is
given, so a `422` means a body the core should have refused before it reached the outbox.

## 6. Recording is decided before anything is sent

- An event is written to the outbox, on disk, before any attempt to send it. A crash or a reboot loses nothing.
- A family whose grant is off is not recorded at all, not merely held back. If the app cannot tell whether its
  grant is still on (it has not heard from the host since the user may have changed it elsewhere), it records —
  and a `403` clears the family, which is the same outcome, one request later.
- An event whose `occurred_at` is more than seven days old is dropped unsent and counted. A phone that was off
  for a fortnight has nothing to say.

## 7. The outbox

- Sending is in `occurred_at` order, oldest first, one request at a time per host. Never two at once: a phone
  that overlaps its own requests is a phone that gets two answers for one event.
- Backoff after a failure: 30 s, 1 min, 2 min, 5 min, 15 min, 30 min, then hourly, each with up to 20% of its
  own length added at random. §8.3 gives the exact arithmetic, so both cores produce the same schedule from the
  same seed and the vectors can pin it.
- A network change, the app coming to the front, or a new event clears the wait and tries at once. It does not
  reset the ladder: the fifth retry is still a fifth retry, it is only early.
- At most 500 events are held. When full, the oldest event of the noisiest kind is dropped first and counted.
- Recording rate limits, per kind and per hour: `power.*` 30, `drive.*` 20, `network.*` 20, `focus.changed` 20,
  `audio.*` 20, `journey.*` 20, `airplane.changed` 20, taps 60, everything else 10. The point is a phone
  stuck in a loop, not a busy day.
- Everything dropped is counted and shown: rate limited, too old, outbox full, grant refused, rejected. A user
  whose signals stopped arriving should be able to see why without a log.

## 8. The reference core, in both languages

`../core-kotlin/` and `../core-swift/` are the same design in the two languages, with no platform imports: no
Android SDK, no Foundation, no HealthKit. Everything the platform owns is injected, so the whole thing is tested
on a desktop.

```kotlin
class Sender(
    private val outbox: Outbox, private val consent: Consent, private val http: HttpFunction,
    private val clock: Clock, private val seed: ULong, private val config: SenderConfig,
)

sender.pump()               // send what can be sent, one at a time, and come back
sender.setOnline(true)      // the phone has a network again (or false when it has none)
sender.onForeground()       // the user opened the app
sender.onNewEvent()         // something was recorded: try now, do not wait
sender.onPlaceConfirmed()   // a held place event may go now
sender.resumeAfterPairing() // the user paired again after a 401
```

The Swift core has the same names and the same behaviour; `Sender.pump()` there is `mutating`-free and
synchronous, driven by the same injected `Clock` and `HttpFunction`.

### 8.1 `pump()`

`pump()` sends until nothing more can be sent right now, and returns when it would otherwise have to wait. It
returns immediately when the sender is paused (`401`), when there is no network, or when a send is already in
flight — the last is what stops two sends overlapping when an event is recorded from inside an HTTP call.

One step of it: drop events older than seven days, take the oldest event that is not held, ask the injected HTTP
function, apply the answer from §5, and go round again if the answer clears the wait. Every answer that reaches
the host resets the failure ladder.

### 8.2 What the core refuses, and which field it names

`EventBuilder.build(json)` returns either the event or the name of the field to blame:

| Refusal | Field |
|---|---|
| Not an object, or a key that is not one of the five | `body`, or the offending key's name |
| A missing key | that key's name |
| An unknown `kind` | `kind` |
| An `event_id` that is not a version 4 UUID in lower case | `event_id` |
| An `occurred_at` that is not RFC 3339 with an offset, or has a fraction of a second | `occurred_at` |
| A `label` that breaks the rules, or is `null` for a kind that needs one, or is not `null` for a kind that does not | `label` |
| `data` not an object, a key it should not have, a missing key | `data`, or `data.<key>` |
| A value outside its range or not one of its names | `data.<key>` |

The field name is what the app shows in its rejected counter and what the host's `422` names, so the two agree
about which part of the body was wrong.

### 8.3 The backoff, exactly

`failures` counts consecutive failures. The base delay for failure number *n* is 30, 60, 120, 300, 900, 1800
seconds for *n* = 1 to 6, and 3600 seconds after that. The jitter adds up to a fifth of the delay, from a 64-bit
generator seeded per sender:

```
state += 0x9E3779B97F4A7C15                     (64-bit, wraps)
z      = state
z      = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9  (64-bit, wraps)
z      = (z ^ (z >>> 27)) * 0x94D049BB133111EB  (64-bit, wraps)
z      =  z ^ (z >>> 31)
permille = (200 * (z >>> 11)) >> 53             (0 to 199)
delay_ms = base_ms + (base_ms * permille) / 1000
```

Integer arithmetic only, so Kotlin, Swift and the Python checker all get the same number. `Retry-After` on a
`429` is used as it is, with no jitter.

### 8.4 Counters

`accepted`, `duplicate`, `rejected`, `grantDropped`, `rateLimited`, `droppedOld`, `droppedFull`,
`pairingRefused`, `failed`, `held`, `notRecordedNoGrant`, `recorded`. Every one is shown to the user somewhere in
settings, and every one is in the vectors.

## 9. Tests and vectors

```sh
# kotlinc and swift on PATH
cd mobile-pack/core-kotlin && ./test.sh      # kotlinc, no Gradle
cd mobile-pack/core-swift && swift test      # Swift Testing
python3 mobile-pack/vectors/check.py         # the vectors against this document
```

`../vectors/events.json` builds or refuses bodies; `responses.json` maps an answer to an outbox action;
`backoff.json` pins the schedule; `scenarios.json` runs a scripted phone over a fake clock and a fake network and
states the sends and the outbox at the end. Both cores read all four and must agree with them, and with each
other, byte for byte, on the body they send.

## 10. What this leaves to the host and to the platform

- The connector accepting these bodies, each behind its family's grant and feature, and remembering `event_id`
  for seven days.
- Handing accepted events on to whatever watches for them, and the wake timing and event-triggered jobs that
  follow from them.
- Android and iOS: the receivers, the widget, the tile, the NFC reader, the Health observer queries. The core and
  this document are what those call; nothing here reads a sensor.
