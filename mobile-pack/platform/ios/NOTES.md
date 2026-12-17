# iOS: what each hook needs, and what it cannot do

Reference code only: there is no Xcode on this machine, so nothing here has been run on a device. The glue is
behind `#if canImport(...)`, so it parses on Linux and compiles on a Mac; `check_citations.py` holds the parse and
the citations.

| Hook | Permission or entitlement | Store review will ask | The user has to | The platform will not |
|---|---|---|---|---|
| `power.connected` / `power.disconnected` | none | nothing: the work is done by a Shortcuts automation, not by the app | build a "When charger is connected" personal automation that runs the app's intent | there is no background charger event: without the automation nothing arrives, and the automation is the user's, not the app's |
| `day.started` | none | nothing | build the "Alarm is stopped" / "When I wake up" automation | no wake or unlock event exists at all; `source: alarm` is honest about what this is |
| `sleep.ended`, `workout.ended` | HealthKit entitlement; `com.apple.developer.healthkit.background-delivery` | the HealthKit purpose strings, and why background delivery is needed | grant read access to sleep and workouts | delivery is rate-limited by the system and not guaranteed: the observer says *when to look*, and the anchored query reads what is there |
| `meal.logged` | HealthKit entitlement; `com.apple.developer.healthkit.background-delivery`; read access to dietary energy | the HealthKit purpose strings: only `dietaryEnergyConsumed` is read, and HealthKit has no standard meal-type field, so the meal is `unknown`; no food name is read | grant read access to dietary energy | HealthKit has no standard meal-type field; the app sends `unknown` and never guesses from the time; `HKMetadataKeyFoodType` is never read |
| `network.joined` / `network.lost` | none | nothing: the Shortcuts "When joining/leaving Wi-Fi" automation runs the app's intent with the user's label | build the joining and leaving Wi-Fi automations and give the label | there is no public Wi-Fi change API for this purpose, and the app never sees the network's name |
| `focus.changed` | none | nothing: the work is done by the app's Focus filter, which the user adds to a Focus in Settings (`SetFocusFilterIntent`, iOS 16 and later) | add the app's filter to the Focus they want to report and type their own label for it | the system's own name for a Focus never reaches the app; the docs say the system runs the filter again with the default parameter values when the Focus turns off, so the reference glue treats a nil label as `off` and reports the label it was last given. Whether that call arrives while the app is suspended is the user's device's answer, not the docs' |
| `audio.connected` / `audio.disconnected` | none | nothing: the Shortcuts "When connecting to / disconnecting from Bluetooth device" automation runs the app's intent with the user's label | build the connecting and disconnecting Bluetooth automations and give the label | there is no public audio-device change API for this purpose, and the app never sees the device's address |
| `journey.started` / `journey.ended` | Motion & Fitness: `NSMotionUsageDescription` in the app's Info.plist | why the app reads motion activity. It reads only whether the user is in a vehicle and when that changes, keeps no route, and sends the journey's start and length, never what kind of vehicle it was — Core Motion cannot tell a car from a bus, a train or a tram | grant Motion & Fitness | live updates (`startActivityUpdates`) arrive only while the app runs; the rest is a query of the past when the app next wakes, and the docs say the system stores only the last seven days of activity data at most, with a delay of up to several minutes in reported activities. Nothing there promises `automotive` covers buses, trains or trams, and the phone never claims which kind of vehicle it was |
| `airplane.changed` | none | nothing: the work is done by a Shortcuts personal automation, "Airplane Mode is turned on / off", which runs the app's intent with the state | build the airplane-mode automations and give the state | there is no public airplane-mode change API for this purpose. The held `on` lives in the app's process, so a store the system starts fresh for the `off` automation loses it (see below) |
| `drive.started` / `drive.ended` | none | nothing | build the CarPlay connect/disconnect automation | there is no public CarPlay connection API for this purpose; the automation is the only route |
| `checkin.tapped` | none | nothing | add the widget or a Control and give it the label | a parameterised Control is iOS 18 and later |
| `tag.tapped` | none for the automation; `com.apple.developer.nfc.readersession.formats` only for reading in-app | nothing, if the automation is used | build an NFC automation that passes the label | a Shortcuts NFC automation cannot pass the tag's serial to the app, which is why the label has to come from the user |

Citations: [AppIntent](https://developer.apple.com/documentation/appintents/appintent),
[AppIntent.perform()](https://developer.apple.com/documentation/appintents/perform()),
[AppIntentParameter](https://developer.apple.com/documentation/appintents/appintentparameter),
[SetFocusFilterIntent](https://developer.apple.com/documentation/appintents/setfocusfilterintent),
[Defining your app's Focus filter](https://developer.apple.com/documentation/appintents/defining-your-app-s-focus-filter),
[UserDefaults](https://developer.apple.com/documentation/foundation/userdefaults),
[HKObserverQuery](https://developer.apple.com/documentation/healthkit/hkobserverquery),
[enableBackgroundDelivery](https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery(for:withcompletion:)),
[HKHealthStore.execute](https://developer.apple.com/documentation/healthkit/hkhealthstore/execute(_:)),
[HKAnchoredObjectQuery](https://developer.apple.com/documentation/healthkit/hkanchoredobjectquery),
[HKAnchoredObjectQuery.init](https://developer.apple.com/documentation/healthkit/hkanchoredobjectquery/init(type:predicate:anchor:limit:resultshandler:)),
[HKQueryAnchor](https://developer.apple.com/documentation/healthkit/hkqueryanchor),
[HKSample](https://developer.apple.com/documentation/healthkit/hksample),
[HKWorkout](https://developer.apple.com/documentation/healthkit/hkworkout),
[HKWorkoutActivityType](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype),
[HKObjectQueryNoLimit](https://developer.apple.com/documentation/healthkit/hkobjectquerynolimit),
[HKObjectType.categoryType](https://developer.apple.com/documentation/healthkit/hkobjecttype/categorytype(foridentifier:)),
[HKObjectType.quantityType](https://developer.apple.com/documentation/healthkit/hkobjecttype/quantitytype(foridentifier:)),
[HKQuantityTypeIdentifier.dietaryEnergyConsumed](https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/dietaryenergyconsumed),
[HKQuantitySample](https://developer.apple.com/documentation/healthkit/hkquantitysample),
[HKQuantity](https://developer.apple.com/documentation/healthkit/hkquantity),
[HKUnit](https://developer.apple.com/documentation/healthkit/hkunit),
[ISO8601DateFormatter](https://developer.apple.com/documentation/foundation/iso8601dateformatter),
[CMMotionActivityManager](https://developer.apple.com/documentation/coremotion/cmmotionactivitymanager),
[CMMotionActivityManager.startActivityUpdates](https://developer.apple.com/documentation/coremotion/cmmotionactivitymanager/startactivityupdates(to:withhandler:)),
[CMMotionActivityManager.queryActivityStarting](https://developer.apple.com/documentation/coremotion/cmmotionactivitymanager/queryactivitystarting(from:to:to:withhandler:)),
[CMMotionActivity](https://developer.apple.com/documentation/coremotion/cmmotionactivity),
[CMMotionActivity.automotive](https://developer.apple.com/documentation/coremotion/cmmotionactivity/automotive),
[CMMotionActivity.stationary](https://developer.apple.com/documentation/coremotion/cmmotionactivity/stationary),
[CMMotionActivity.startDate](https://developer.apple.com/documentation/coremotion/cmmotionactivity/startdate),
[CMMotionActivity.confidence](https://developer.apple.com/documentation/coremotion/cmmotionactivity/confidence),
[CMMotionActivityConfidence](https://developer.apple.com/documentation/coremotion/cmmotionactivityconfidence),
[NSMotionUsageDescription](https://developer.apple.com/documentation/bundleresources/information-property-list/nsmotionusagedescription),
[CLLocationManager.maximumRegionMonitoringDistance](https://developer.apple.com/documentation/corelocation/cllocationmanager/maximumregionmonitoringdistance),
[CLLocationManager.startMonitoring(for:)](https://developer.apple.com/documentation/corelocation/cllocationmanager/startmonitoring(for:)).

## Watched places: the largest radius

The connector's limit on a watched place's radius was 10 km; it is now 50 km, the contract's cap. Neither platform
documents a numeric maximum below that:

- iOS: `CLLocationManager.maximumRegionMonitoringDistance` is "the largest boundary distance that can be assigned to
  a region"; the docs say the value is the device's, and -1 when region monitoring is unavailable.
  `startMonitoring(for:)` says radii between 1 and 400 metres "work better" on iPhone 4S or later, and that an app
  may monitor 20 regions at once. Neither page gives a number
  ([maximumRegionMonitoringDistance](https://developer.apple.com/documentation/corelocation/cllocationmanager/maximumregionmonitoringdistance),
  [startMonitoring(for:)](https://developer.apple.com/documentation/corelocation/cllocationmanager/startmonitoring(for:))).
- Android: the geofencing guide gives a minimum radius of 100 to 150 metres and no maximum, and says a larger radius
  is the right choice where location accuracy is several kilometres
  ([Geofencing](https://developer.android.com/develop/sensors-and-location/location/geofencing)).

## To check on a device

- Whether a personal automation can run an App Intent that writes to the app's shared container while the app is
  suspended, which is where the outbox lives.
- Whether the CarPlay connect/disconnect automation can pass a Boolean `connected` parameter to the App Intent, or
  whether the automation has to select a separate connect intent and disconnect intent.
- Whether the Shortcuts "When joining/leaving Wi-Fi" automation can pass the user's label and a Boolean to the
  network App Intent, and whether it fires when the screen is off. The app never sees the network's name.
- Whether `enableBackgroundDelivery` for sleep analysis delivers promptly enough for `sleep.ended` to arrive the same
  morning, and what the system's rate limit does to a week of workouts.
- Whether an anchored query on `dietaryEnergyConsumed` delivers each nutrition record as its own `HKQuantitySample`,
  how records added together for one meal appear, and whether `HKQuantitySample.startDate` gives the meal's start.
- Whether any HealthKit type carries a standard meal type; the contract says iOS sends `unknown` unless the docs
  show one, and the app never infers it from the time. `HKMetadataKeyFoodType` is never read.
- Whether the app can persist the `HKQueryAnchor` across launches and whether the anchored query's results handler
  runs on a queue where the recorder and outbox are safe to use.
- Whether mapping `HKWorkoutActivityType` to the contract's `activity` values covers the workout types the sample
  data contains, and what an unmapped type should send.
- Whether a Control (iOS 18) can carry a text parameter, or whether the label has to be a fixed per-Control choice.
- Whether an NFC automation can pass any text at all to an App Intent, or whether the label must be typed into the
  shortcut.
- Whether a Focus filter runs `perform` when the Focus turns off with the default parameter values, as the docs'
  sample describes for its own parameters, and whether a nil label is what arrives; the reference glue treats a
  nil label as `off` and reports the label it was last given, which it keeps in `UserDefaults`.
- Whether the Shortcuts "When connecting to / disconnecting from Bluetooth device" automation can pass the user's
  label and a Boolean to the audio App Intent while the app is suspended; nothing here has run on a device.
- Whether the Shortcuts "Airplane Mode is turned on / off" automation can pass a Boolean to `AirplaneIntent` at all,
  and whether it runs while the app is suspended. The held `on` lives in one `AirplaneMapper` in the app's process: if
  the system starts a fresh process for the `off` automation, the hold is gone and the `off` is sent alone.
- Whether `automotive` arrives for a bus, a train or a tram: the docs say "in an automobile" and name the activity
  automotive, and nothing there promises public transport. `automotive` and `stationary` can both be true at once (a
  car stopped at a red light), which the glue reads as in a vehicle.
- Whether `queryActivityStarting` can return the full seven days on a device that has been asleep, and how many
  samples a week of it produces; replaying the last seven days on every wake with a fresh `JourneyMapper` would send
  the same journey twice, and the reference glue keeps one mapper per process.
- Whether a 50 km watched place is accepted by region monitoring on a given iPhone: the maximum is
  `maximumRegionMonitoringDistance`, a value the docs say the device decides (and which is -1 when region monitoring
  is unavailable); the docs give no number of their own. `startMonitoring(for:)` says 20 regions per app at once and
  that radii between 1 and 400 metres "work better", not that larger ones are refused.

## What is not built

Nothing on this list: the anchored queries (`HealthHook.start/read/record`, including sleep, workouts and dietary
energy), the CarPlay App Intent (`CarPlayIntent`), the known-network App Intent (`NetworkIntent`), the audio App
Intent (`AudioIntent`), the Focus filter (`FocusFilterIntent`), the airplane-mode App Intent (`AirplaneIntent` and
`AirplaneHook`) and the Core Motion journey observer (`JourneyHook`) are in `Hooks.swift`, parse on Linux, and call
the same mappers and `Recorder` as the other hooks. Reading real HealthKit
samples, motion activity and running the automations still need a device, which is the list above.
