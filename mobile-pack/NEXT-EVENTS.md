# Next events: what the phone should say, so workflows can do the rest

Status: plan (15 December 2026). E2 and E3 (meals and known networks), E4 and E5 (focus modes and audio
devices) and travel (journeys, airplane mode and bigger watched places) are built; the rest is not built.

## The idea

The phone reports **simple, private facts**: something happened, at a time, with a name the user chose. Hermes
**workflows** (a cron job or skill triggered by an event or a timed check) combine those facts with what Hermes
already has: memory, email (via Awareness), calendar, maps and search, and any connectors the user set up. Our part
is only to expose the right facts, safely. The workflows below are examples to show what becomes possible. They are
not ours to build into the pack.

Rules for every new event (the same as for the first set):

- It is off until the user turns its family on.
- It sends no coordinates, network names, device serials, message or screen text, or food or item names.
- Labels are names the user chose ("home", "washing", "work headphones").
- If iOS can't report it in the background, it arrives through a Shortcuts automation, and the contract says so.

## Candidate events

| # | Event | What it carries | Android source | iOS source | Family (new or existing) | Store hurdle |
|---|---|---|---|---|---|---|
| E1 | `area.left` / `area.returned` | user's area label (e.g. `home-area`) | a large geofence | region monitoring | **new** `signals.away` | high: background location (Android declaration, iOS "Always") |
| E2 | `meal.logged` | meal type (breakfast, lunch, dinner, snack); calories so far today | Health Connect `NutritionRecord` | HealthKit `dietaryEnergyConsumed` | **new** `signals.food` | medium: a health data declaration |
| E3 | `network.lost` / `network.joined` | user's label for a known network (`home`, `office`) | connectivity callback | Shortcuts Wi-Fi automation | **new** `signals.network` | medium-high on Android: reading the joined network needs `ACCESS_FINE_LOCATION` (and location enabled) and the callback asks for location information |
| E4 | `focus.changed` | user's label for the mode (`work`, `sleep`, `personal`) | Do Not Disturb filter change | Focus filter App Intent | **new** `signals.focus` | low |
| E5 | `audio.connected` / `audio.disconnected` | user's label for the device (`gym headphones`, `car`) | Bluetooth audio connect | Shortcuts Bluetooth automation | `signals.driving` widened to `signals.devices`, or new | low |
| E6 | `alarm.next_set` | the next alarm time | next-alarm-changed broadcast | none in the background; Shortcuts only | `signals.rhythm` | low |
| E7 | `steps.below_pace` / `steps.goal_reached` | steps so far and the user's goal | Health Connect steps | HealthKit steps | `signals.health` | medium |
| E8 | `battery.low` | percentage band (20, 10, 5) | battery-low broadcast | Shortcuts battery automation | `signals.power` | low |
| E9 | `sleep.started` | none | Health Connect sleep session start | HealthKit sleep analysis | `signals.health` | medium |

Excluded on purpose: payments (unreliable, and earlier research found the amount missing about a third of the
time), constant location tracking, browsing or app usage, message contents, and anything that helps reach a network
or account the user doesn't own.

## Workflows these enable (examples for Hermes, not built by us)

| Workflow | Events it uses | What else it needs from Hermes |
|---|---|---|
| **Missed lunch, nearby options** (example A) | E1, E2 (a timed check: no lunch logged by the end of the usual window) | memory (usual lunch window, calorie target, liked cuisines), email via Awareness (takeaway orders, to learn preferences), the on-demand "where am I" request the connector already has, maps and search, and menu calorie data (UK chains publish it; small places mostly don't) |
| **Run the washing when power is cheapest** (example C) | `tag.tapped` "washing" (built) | memory (usual washing rhythm), the supplier's hourly prices, the phone alarm (`alarms.manage`, already in the connector) |
| Commute briefing | `drive.started` and `drive.ended` (built) | calendar, messages held by Awareness until the drive ends |
| Wind-down and alarm check | `power.connected` after 21:00 (built), E6 | tomorrow's first calendar entry, then "your alarm is 07:30 but your first call is 08:00; move it?" |
| Hold interruptions during focus | E4 | Awareness wake rules: hold non-urgent items, give a digest when focus ends |
| Gym session log | `checkin.tapped` gym or `place.arrived` gym (built), E5 gym headphones, `workout.ended` (built) | memory, the gym count (P1), meal suggestions after a workout with E2 |
| Home internet down | E3 home `network.lost` while at home | the provider's status page, then "your broadband looks down; it's a known outage until 15:00" |
| Long day, low battery | E8 while E1 says away | calendar (evening plans), then a reminder to charge or to take a charger |
| Step nudge | E7 below pace by 17:00 | calendar gaps, weather, then "30 free minutes at 17:30; a walk would close the gap" |
| Morning start | `day.started` (built) | the morning digest Awareness already plans |

## Travel (replaces E1; decided 15 December 2026)

"Out of town" is widened into travel support: `journey.started`/`journey.ended` from the phone's motion sensors,
`airplane.changed`, and bigger watched places, so "home area" and stations or airports need no new event. The phone
never claims to know bus, train or tram. Hermes infers that from bookings, places and time.

| Workflow | Facts it uses | What else it needs from Hermes |
|---|---|---|
| Train day | booking email, a temporary watched place on the station, `place.arrived`, `journey.*` | live departures; "on time, platform 4"; alternatives if a delay hits during the journey |
| Flight day | booking email, the airport as a watched place, `airplane.changed` off after the flight | hotel, local time difference, onward travel |
| Commute | `journey.started` at the usual time, no booking | the usual route from memory, disruption check |
| Out of town and home again | the "home area" watched place | switching between away and normal routines |

## Order (proposal)

1. **E2 and E3**, then **E4 and E5**: low store risk, and they make examples A and C, and most of the
   table, possible.
2. **E1** last, as its own opt-in, because background location is the hardest store review.
3. Each batch follows the pattern of the first set: the contract, both cores, the vectors, the connector, hooks and
   a week in the fake phone. One review per batch.

Open question: whether to build any of this now, or to ship the pack first and offer this list as "next".
