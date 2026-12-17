# Android: what each hook needs, and what it cannot do

Reference code only: there is no Android SDK on this machine, so nothing here has been run on a device. The
glue is compiled against `stubs/`, whose every signature cites developer.android.com; `check_stubs.py` holds both
claims.

| Hook | Permission or entitlement | Store review will ask | The user has to | The platform will not |
|---|---|---|---|---|
| `power.connected` / `power.disconnected` | none | nothing: it is a manifest receiver for a protected broadcast | install the app | — |
| `day.started` | none | why the app wants the user-present broadcast | leave the app installed; the receiver is registered at runtime by the app | there is no "day started" event: this is the first unlock of the app's own local day, and if the phone is never unlocked it never arrives |
| `sleep.ended`, `workout.ended` | `android.permission.health.READ_SLEEP`, `READ_EXERCISE` (Health Connect) | the Health Connect declaration form: what is read, why, and that it stays on the device until the user grants the family | install Health Connect and grant read access | Health Connect keeps no live push: a `WorkManager` periodic job polls `getChanges`, so a session is reported on the next run, not when it ends |
| `meal.logged` | `android.permission.health.READ_NUTRITION` (Health Connect) | the Health Connect declaration form: the meal type and the day's total energy are read, and no food name is read or sent | install Health Connect and grant read access to nutrition | Health Connect keeps no live push: the same `getChanges` poll reads `NutritionRecord`; `NutritionRecord.name` is never read |
| `network.joined` / `network.lost` | `android.permission.ACCESS_FINE_LOCATION` and location enabled, to read the joined Wi-Fi network; `ACCESS_NETWORK_STATE` for the callback | why a network observer needs location permission and what it sends: only the user's label for a known network, never the identifier | grant location permission and list their known networks with labels | without location permission the callback redacts the Wi-Fi identifier; `onLost` carries no capabilities, so the last identifier seen for that network is remembered; a loss is held 60 seconds |
| `focus.changed` | `android.permission.ACCESS_NOTIFICATION_POLICY` in the manifest, and the user's Do Not Disturb access, granted in Settings (`isNotificationPolicyAccessGranted()` says whether it is on) | why the app wants Do Not Disturb access at all: it reads only which interruption filter is on, keeps its own names for the modes, and sends nothing but the user's label and `on` or `off` | grant the app Do Not Disturb access in Settings and type their own names for the filters they share | the broadcast reaches only receivers registered at runtime, and from Android 10 only packages granted Do Not Disturb access, so a change while the app is not running is missed until it next asks; the system's own name for a per-mode rule is not readable, because `getAutomaticZenRules()` returns only the rules the calling app owns, so the interruption filter is what the phone tells apart, not Bedtime or Work by name |
| `audio.connected` / `audio.disconnected` | `android.permission.BLUETOOTH_CONNECT`, a runtime permission in the "Nearby devices" group on Android 12 and later | the store question: why an audio observer asks for permission to talk to already-paired Bluetooth devices. The device's address is a key into the user's known list and is never sent | grant the Nearby devices permission and list their known devices with labels | the callback reports every audio device, not only Bluetooth ones, so the glue looks only at Bluetooth outputs; a disconnect is held sixty seconds, the same as a network loss |
| `journey.started` / `journey.ended` | `android.permission.ACTIVITY_RECOGNITION`, a runtime permission on Android 10 and later (`com.google.android.gms.permission.ACTIVITY_RECOGNITION` in the manifest on older versions) | the store question, which is much smaller than background location's: why the app wants the physical activity permission. It reads only whether the user is in a vehicle and when that changes, keeps no route and no coordinates, and sends the journey's start and length, never what kind of vehicle it was | grant the Physical activity permission | the Transition API says when the user enters and leaves a vehicle, not which kind of vehicle it was, and the phone cannot tell a car from a bus, a train or a tram; the callback carries elapsed real time since boot, which the glue turns into the phone's wall clock; a journey counts only once its segment reaches five minutes, and a periodic tick is provided, not scheduled |
| `airplane.changed` | none | nothing: it is a receiver for a protected broadcast | leave the app installed | the docs do not exempt `ACTION_AIRPLANE_MODE_CHANGED` from the Android 8.0 rule against manifest-declared receivers for implicit broadcasts, so the receiver is registered at runtime and hears a change only while the app's process is alive; the value comes from `Settings.Global.AIRPLANE_MODE_ON`, and an `on` is held for five minutes |
| `drive.started` / `drive.ended` | none documented for `CarConnection` | nothing beyond the app's purpose | have Android Auto or a car head unit that reports connection | a connection is not a drive: getting in to charge reports the same state |
| `checkin.tapped` | none for a `TileService` or a widget | nothing | add the tile or the widget, and type the label | the label is the user's; a tile cannot ask for it at tap time |
| `tag.tapped` | none for a foreground reader; `android.permission.NFC` for a reader app | nothing | write an NDEF record with the label and tap it | the tag's serial is readable, and is not used: the label comes from the record |

Citations: [Intent](https://developer.android.com/reference/android/content/Intent),
[BroadcastReceiver](https://developer.android.com/reference/android/content/BroadcastReceiver),
[Context.registerReceiver](https://developer.android.com/reference/android/content/Context#registerReceiver(android.content.BroadcastReceiver,%20android.content.IntentFilter)),
[TileService](https://developer.android.com/reference/android/service/quicksettings/TileService),
[Health Connect](https://developer.android.com/health-and-fitness/guides/health-connect),
[HealthConnectClient](https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient),
[ChangesTokenRequest](https://developer.android.com/reference/kotlin/androidx/health/connect/client/request/ChangesTokenRequest),
[ChangesResponse](https://developer.android.com/reference/kotlin/androidx/health/connect/client/response/ChangesResponse),
[WorkManager](https://developer.android.com/reference/kotlin/androidx/work/WorkManager),
[PeriodicWorkRequest](https://developer.android.com/reference/kotlin/androidx/work/PeriodicWorkRequest),
[CoroutineWorker](https://developer.android.com/reference/kotlin/androidx/work/CoroutineWorker),
[CarConnection](https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection),
[LiveData](https://developer.android.com/reference/kotlin/androidx/lifecycle/LiveData),
[NutritionRecord](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/NutritionRecord),
[MealType](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType),
[Energy](https://developer.android.com/reference/kotlin/androidx/health/connect/client/units/Energy),
[ConnectivityManager](https://developer.android.com/reference/android/net/ConnectivityManager),
[ConnectivityManager.NetworkCallback](https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback),
[NetworkCapabilities](https://developer.android.com/reference/android/net/NetworkCapabilities),
[WifiInfo](https://developer.android.com/reference/android/net/wifi/WifiInfo),
[ACCESS_FINE_LOCATION](https://developer.android.com/reference/android/Manifest.permission#ACCESS_FINE_LOCATION),
[NotificationManager](https://developer.android.com/reference/android/app/NotificationManager),
[ACTION_INTERRUPTION_FILTER_CHANGED](https://developer.android.com/reference/android/app/NotificationManager#ACTION_INTERRUPTION_FILTER_CHANGED),
[getCurrentInterruptionFilter](https://developer.android.com/reference/android/app/NotificationManager#getCurrentInterruptionFilter()),
[isNotificationPolicyAccessGranted](https://developer.android.com/reference/android/app/NotificationManager#isNotificationPolicyAccessGranted()),
[AutomaticZenRule](https://developer.android.com/reference/android/app/AutomaticZenRule),
[ACCESS_NOTIFICATION_POLICY](https://developer.android.com/reference/android/Manifest.permission#ACCESS_NOTIFICATION_POLICY),
[AudioManager](https://developer.android.com/reference/android/media/AudioManager),
[AudioDeviceCallback](https://developer.android.com/reference/android/media/AudioDeviceCallback),
[AudioDeviceInfo](https://developer.android.com/reference/android/media/AudioDeviceInfo),
[AudioDeviceInfo.getAddress](https://developer.android.com/reference/android/media/AudioDeviceInfo#getAddress()),
[AudioDeviceInfo.getType](https://developer.android.com/reference/android/media/AudioDeviceInfo#getType()),
[BLUETOOTH_CONNECT](https://developer.android.com/reference/android/Manifest.permission#BLUETOOTH_CONNECT),
[Bluetooth permissions](https://developer.android.com/develop/connectivity/bluetooth/bt-permissions),
[ACTION_NDEF_DISCOVERED](https://developer.android.com/reference/android/nfc/NfcAdapter#ACTION_NDEF_DISCOVERED),
[Activity Recognition Transition API](https://developer.android.com/develop/sensors-and-location/location/transitions),
[ACTIVITY_RECOGNITION](https://developer.android.com/reference/android/Manifest.permission#ACTIVITY_RECOGNITION),
[PendingIntent](https://developer.android.com/reference/android/app/PendingIntent),
[PendingIntent.getBroadcast](https://developer.android.com/reference/android/app/PendingIntent#getBroadcast(android.content.Context,%20int,%20android.content.Intent,%20int)),
[SystemClock.elapsedRealtimeNanos](https://developer.android.com/reference/android/os/SystemClock#elapsedRealtimeNanos()),
[ACTION_AIRPLANE_MODE_CHANGED](https://developer.android.com/reference/android/content/Intent#ACTION_AIRPLANE_MODE_CHANGED),
[Settings.Global.AIRPLANE_MODE_ON](https://developer.android.com/reference/android/provider/Settings.Global#AIRPLANE_MODE_ON),
[Implicit broadcast exceptions](https://developer.android.com/develop/background-work/background-tasks/broadcasts/broadcast-exceptions),
[Geofencing](https://developer.android.com/develop/sensors-and-location/location/geofencing).

## Watched places: the largest radius

The connector's limit on a watched place's radius was 10 km; it is now 50 km, the contract's cap. Neither platform
documents a numeric maximum below that:

- Android: the geofencing guide gives a minimum radius of 100 to 150 metres and no maximum, says a larger radius is
  the right choice where location accuracy is several kilometres, and says an app may register at most 100 geofences
  ([Geofencing](https://developer.android.com/develop/sensors-and-location/location/geofencing)); `Geofence.Builder`
  takes the radius in metres and its page gives no upper bound
  ([GeofencingRequest reference](https://developer.android.com/develop/sensors-and-location/location/geofencing)).
- iOS: `CLLocationManager.maximumRegionMonitoringDistance` is "the largest boundary distance that can be assigned to
  a region", a value the device decides (and -1 when region monitoring is unavailable), and `startMonitoring(for:)`
  says radii between 1 and 400 metres "work better" on iPhone 4S or later and that an app may monitor 20 regions at
  once. Neither page gives a number
  ([maximumRegionMonitoringDistance](https://developer.apple.com/documentation/corelocation/cllocationmanager/maximumregionmonitoringdistance)).

## To check on a device

- Whether `ACTION_USER_PRESENT` arrives while the app is in the background on the target OEM's build. The docs say
  the broadcast is registered at runtime; several vendors restrict background receivers further than AOSP does.
- Whether the Health Connect changes token returns a sleep session's *end* time at the granularity this contract
  expects (`minutes`), and how long after the session ends the worker runs.
- Whether a 15-minute `PeriodicWorkRequest` survives the OEM's battery optimisations, and whether WorkManager's
  minimum interval is the right cadence for `sleep.ended`, `workout.ended` and `meal.logged`.
- Whether `NutritionRecord.mealType` is populated by the health apps the user has (it can be `MEAL_TYPE_UNKNOWN`),
  and whether `NutritionRecord.energy` is present or null; `NutritionRecord.name` is never read.
- Whether `getChanges` returns changes in pages the contract's week can process without an `hasMore` loop that runs
  past the worker's time budget, and how the changes token behaves when it expires or the user revokes access.
- Whether `CarConnection` reports a phone that is merely charging in a car, which would turn a charge into a drive,
  and what its first `LiveData` value is when the app starts outside a car.
- Whether `WifiInfo.ssid` is quoted or redacted on the target Android version/OEM, whether it changes with location
  permission or the location toggle, and whether the default-network callback reports the Wi-Fi network on every
  OEM. The identifier is used only as a key into the user's known list.
- Whether `onLost` arrives soon enough for the 60-second hold and whether a periodic tick is needed to flush a held
  loss when the app is not otherwise receiving callbacks.
- Whether `ACTION_INTERRUPTION_FILTER_CHANGED` reaches a receiver registered at runtime on the target OEM with Do
  Not Disturb access granted, and what `getCurrentInterruptionFilter()` reports while a per-mode rule is active.
  The docs make the broadcast registered-receivers-only and, from Android 10, limited to packages granted Do Not
  Disturb access; a manifest receiver is not something the docs promise.
- Whether `AudioDeviceInfo.getAddress()` needs `BLUETOOTH_CONNECT` on the target version: the Bluetooth permissions
  guide names that permission for talking to already-paired Bluetooth devices, while the `AudioDeviceInfo` page
  does not name a permission for the method. The reference glue asks for it and uses the address only as a key.
- Whether `onAudioDevicesAdded` fires for a device that was already connected when the app started, and whether
  `onAudioDevicesRemoved` arrives in time for the 60-second hold (a periodic tick is provided, not scheduled).
- Whether a tile can be added to the Quick Settings panel without the user opening the app first.
- Whether the NFC reader mode needs the screen on for a home-screen shortcut.
- Whether the Transition API's `IN_VEHICLE` enter and exit arrive at all in a bus, a train or a tram on the target
  device: the docs name the activity "in vehicle", and nothing there promises it fires for public transport. The
  phone never claims which kind of vehicle it was either way.
- Whether `ActivityTransitionEvent.getElapsedRealTimeNanos()` can be turned into a wall-clock time the way the glue
  does it (the difference between `SystemClock.elapsedRealtimeNanos()` and the phone's wall clock now) across a
  reboot, since elapsed real time starts again at boot, and whether the event ever arrives across one.
- Whether the Transition API's callback arrives soon enough for the five-minute threshold and the three-minute stop
  to be flushed on time: a periodic tick is provided, not scheduled.
- Whether `ACTION_AIRPLANE_MODE_CHANGED` reaches a receiver registered at runtime while the app's process is alive on
  the target OEM, and whether `Settings.Global.AIRPLANE_MODE_ON` reads the value the broadcast carried.
- Whether Android's geofencing triggers at a 50 km radius: the geofencing guide gives a minimum radius of 100 to 150
  metres and no maximum, and says a larger radius is right where location accuracy is several kilometres.

## What is not built

Nothing on this list: the Health Connect poller (`HealthConnectHook.kt`, `HealthConnectWorker` and the
`WorkManager` schedule), the known-network observer (`NetworkHook.kt`), the focus observer (`FocusHook.kt`),
the audio-device observer (`AudioHook.kt`), the journey observer (`JourneyHook.kt` and `JourneyReceiver`), the
airplane-mode receiver (`AirplaneHook.kt`), the `CarConnection` observer (`DriveHook.kt`) and the other hooks
are in `glue/`, compiled against the stubs, and call the same mappers and `Recorder` as the other hooks. What is not done is running any of them on a device, which is the list above.
