// The hooks iOS can run, in the only shape it allows them: App Intents and HealthKit, behind `canImport` so this
// file parses on Linux and compiles on a Mac. Nothing here runs on this machine.
//
// Every Apple API used is cited at its use. The glue does no more than hand the platform's answer to a mapper and
// then to `Recorder.record`, exactly as the Android glue does.

#if canImport(AppIntents)
import AppIntents
import Foundation
import PhoneSignalsCore

/// The charger, as a Shortcuts personal automation reports it. iOS has no background charger event, so the
/// automation is the only way this arrives; the automation passes which way the charger went.
///
/// https://developer.apple.com/documentation/appintents/appintent
/// https://developer.apple.com/documentation/appintents/perform()
struct PowerIntent: AppIntent {
    static let title: LocalizedStringResource = "Phone reported a charger change"

    @Parameter(title: "Direction")
    var direction: String

    @MainActor
    func perform() async throws -> some IntentResult {
        let recorder = HookRuntime.shared.recorder
        guard let event = PowerMapper.fromShortcut(direction) else { return .result() }
        _ = recorder.record(event, eventId: HookRuntime.shared.newEventId(), occurredAt: HookRuntime.shared.now())
        return .result()
    }
}

/// The start of the day, from the "Alarm is stopped" / "When I wake up" automation.
///
/// https://developer.apple.com/documentation/appintents/appintent
struct DayIntent: AppIntent {
    static let title: LocalizedStringResource = "Phone reported the day started"

    @MainActor
    func perform() async throws -> some IntentResult {
        let recorder = HookRuntime.shared.recorder
        guard let event = DayMapper.fromAlarm(alarmStopped: true) else { return .result() }
        _ = recorder.record(event, eventId: HookRuntime.shared.newEventId(), occurredAt: HookRuntime.shared.now())
        return .result()
    }
}

/// A check-in tile or a tag. The label is the user's own name, carried by the automation; the tag's serial never
/// reaches this code, because a Shortcuts NFC automation has no way to pass it.
///
/// https://developer.apple.com/documentation/appintents/appintent
/// https://developer.apple.com/documentation/appintents/appintentparameter
struct TapIntent: AppIntent {
    static let title: LocalizedStringResource = "Phone recorded a tap"

    @Parameter(title: "Label")
    var label: String

    @MainActor
    func perform() async throws -> some IntentResult {
        let recorder = HookRuntime.shared.recorder
        guard let event = TapMapper.fromTile(label: label) else { return .result() }
        _ = recorder.record(event, eventId: HookRuntime.shared.newEventId(), occurredAt: HookRuntime.shared.now())
        return .result()
    }
}

/// The car connection, from the CarPlay connect/disconnect automation. There is no public CarPlay connection API
/// for this purpose, so the automation is the only route; it passes whether the car connected or disconnected.
///
/// https://developer.apple.com/documentation/appintents/appintent
/// https://developer.apple.com/documentation/appintents/appintentparameter
struct CarPlayIntent: AppIntent {
    static let title: LocalizedStringResource = "Phone reported a car connection change"

    @Parameter(title: "Connected")
    var connected: Bool

    @MainActor
    func perform() async throws -> some IntentResult {
        let recorder = HookRuntime.shared.recorder
        let event = DriveMapper.fromCarConnection(connected: connected)
        _ = recorder.record(event, eventId: HookRuntime.shared.newEventId(), occurredAt: HookRuntime.shared.now())
        return .result()
    }
}

/// The known network, from the Shortcuts "When joining/leaving Wi-Fi" personal automation. The app never sees the
/// network's name: the user's label is the parameter, and that is the only text that reaches the event.
///
/// https://developer.apple.com/documentation/appintents/appintent
/// https://developer.apple.com/documentation/appintents/appintentparameter
struct NetworkIntent: AppIntent {
    static let title: LocalizedStringResource = "Phone reported a known network change"

    @Parameter(title: "Network")
    var label: String

    @Parameter(title: "Connected")
    var connected: Bool

    @MainActor
    func perform() async throws -> some IntentResult {
        let recorder = HookRuntime.shared.recorder
        guard let event = NetworkMapper().fromLabel(label, connected: connected) else { return .result() }
        _ = recorder.record(event, eventId: HookRuntime.shared.newEventId(), occurredAt: HookRuntime.shared.now())
        return .result()
    }
}

/// The audio device, from the Shortcuts "When connecting to / disconnecting from Bluetooth device" personal
/// automation. The app never sees the device's address: the user's label is the parameter, and that is the only
/// text that reaches the event.
///
/// https://developer.apple.com/documentation/appintents/appintent
/// https://developer.apple.com/documentation/appintents/appintentparameter
struct AudioIntent: AppIntent {
    static let title: LocalizedStringResource = "Phone reported an audio device change"

    @Parameter(title: "Device")
    var label: String

    @Parameter(title: "Connected")
    var connected: Bool

    @MainActor
    func perform() async throws -> some IntentResult {
        let recorder = HookRuntime.shared.recorder
        guard let event = AudioMapper().fromLabel(label, connected: connected) else { return .result() }
        _ = recorder.record(event, eventId: HookRuntime.shared.newEventId(), occurredAt: HookRuntime.shared.now())
        return .result()
    }
}

/// The focus mode, from a Focus filter the user adds to a Focus in Settings. The system runs this intent when the
/// Focus turns on, and runs it again with the default parameter values when the Focus turns off: the documentation
/// for the sample says a parameter comes back as its default, so a nil label means the mode the user turned on has
/// ended, and the label that ended is the one this intent was last given. The system's own name for the Focus
/// never reaches the app.
///
/// https://developer.apple.com/documentation/appintents/setfocusfilterintent
/// https://developer.apple.com/documentation/appintents/defining-your-app-s-focus-filter
/// https://developer.apple.com/documentation/appintents/appintent
/// https://developer.apple.com/documentation/appintents/appintentparameter
/// https://developer.apple.com/documentation/foundation/userdefaults
struct FocusFilterIntent: SetFocusFilterIntent {
    static let title: LocalizedStringResource = "Phone reported a focus mode change"

    @Parameter(title: "Mode label")
    var label: String?

    @MainActor
    func perform() async throws -> some IntentResult {
        let runtime = HookRuntime.shared
        let state: String
        let chosen: String?
        if let label {
            state = "on"
            chosen = label
            UserDefaults.standard.set(label, forKey: "focus.lastLabel")
        } else {
            state = "off"
            chosen = UserDefaults.standard.string(forKey: "focus.lastLabel")
        }
        guard let event = FocusMapper().fromLabel(chosen, state: state) else { return .result() }
        _ = runtime.recorder.record(event, eventId: runtime.newEventId(), occurredAt: runtime.now())
        return .result()
    }
}

/// Airplane mode, from the Shortcuts "Airplane Mode is turned on / off" personal automation. The automation passes
/// the state; the hold is the contract's, so it goes through the same mapper the Android receiver does.
///
/// https://developer.apple.com/documentation/appintents/appintent
/// https://developer.apple.com/documentation/appintents/appintentparameter
struct AirplaneIntent: AppIntent {
    static let title: LocalizedStringResource = "Phone reported airplane mode"

    @Parameter(title: "On")
    var on: Bool

    @MainActor
    func perform() async throws -> some IntentResult {
        AirplaneHook.report(state: on ? "on" : "off", at: HookRuntime.shared.now())
        return .result()
    }
}

/// The airplane hold, kept in one place so the `on` and the `off` automations meet in the same mapper.
enum AirplaneHook {
    private static let mapper = AirplaneMapper()

    static func report(state: String, at: String) {
        let runtime = HookRuntime.shared
        for hook in mapper.changed(state: state, at: at) {
            _ = runtime.recorder.record(hook, eventId: runtime.newEventId(), occurredAt: hook.occurredAt ?? at)
        }
    }

    /// Call when the app comes to the front, so an `on` still held after five minutes is sent.
    static func flush(at: String) {
        let runtime = HookRuntime.shared
        for hook in mapper.flush(at: at) {
            _ = runtime.recorder.record(hook, eventId: runtime.newEventId(), occurredAt: hook.occurredAt ?? at)
        }
    }
}
#endif

#if canImport(HealthKit)
import Foundation
import HealthKit
import PhoneSignalsCore

/// A sleep session or a workout the anchored query found. Android polls Health Connect's changes token; iOS is told,
/// which is why this one is behind `HKObserverQuery` and background delivery, and reads what arrived with an
/// anchored query.
///
/// https://developer.apple.com/documentation/healthkit/hkobserverquery
/// https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery(for:withcompletion:)
/// https://developer.apple.com/documentation/healthkit/hkhealthstore/execute(_:)
/// https://developer.apple.com/documentation/healthkit/hkanchoredobjectquery/init(type:predicate:anchor:limit:resultshandler:)
enum HealthHook {
    private static var anchors: [String: HKQueryAnchor] = [:]
    private static let meals = MealMapper()
    static let meal = "meal.energy"

    /// Start watching one record type: background delivery asks the system to wake the app, the observer says when
    /// to look, and the anchored query reads what is new since the anchor kept for this record type.
    ///
    /// https://developer.apple.com/documentation/healthkit/hkobserverquery
    /// https://developer.apple.com/documentation/healthkit/hkhealthstore/enablebackgrounddelivery(for:withcompletion:)
    /// https://developer.apple.com/documentation/healthkit/hkhealthstore/execute(_:)
    static func start(for recordType: String, store: HKHealthStore) -> HKObserverQuery? {
        guard let sample = sampleType(for: recordType) else { return nil }
        store.enableBackgroundDelivery(for: sample, frequency: .immediate) { _, _ in }
        let query = HKObserverQuery(sampleType: sample, predicate: nil) { _, completion, _ in
            read(recordType: recordType, store: store)
            completion()
        }
        store.execute(query)
        return query
    }

    /// The anchored query: the observer only says when to look, this reads the samples since the last anchor.
    ///
    /// https://developer.apple.com/documentation/healthkit/hkanchoredobjectquery
    /// https://developer.apple.com/documentation/healthkit/hkanchoredobjectquery/init(type:predicate:anchor:limit:resultshandler:)
    /// https://developer.apple.com/documentation/healthkit/hkobjectquerynolimit
    /// https://developer.apple.com/documentation/healthkit/hkqueryanchor
    static func read(recordType: String, store: HKHealthStore) {
        guard let sample = sampleType(for: recordType) else { return }
        let query = HKAnchoredObjectQuery(
            type: sample,
            predicate: nil,
            anchor: anchors[recordType],
            limit: HKObjectQueryNoLimit
        ) { _, samples, _, newAnchor, _ in
            if let newAnchor {
                anchors[recordType] = newAnchor
            }
            guard let samples else { return }
            record(recordType: recordType, samples: samples)
        }
        store.execute(query)
    }

    /// Hand each new sample to the mapper and then to `Recorder.record`.
    ///
    /// https://developer.apple.com/documentation/healthkit/hksample
    /// https://developer.apple.com/documentation/healthkit/hksample/startdate
    /// https://developer.apple.com/documentation/healthkit/hksample/enddate
    /// https://developer.apple.com/documentation/healthkit/hkworkout
    /// https://developer.apple.com/documentation/healthkit/hkworkout/workoutactivitytype
    /// https://developer.apple.com/documentation/healthkit/hkquantitysample
    /// https://developer.apple.com/documentation/healthkit/hkquantity
    /// https://developer.apple.com/documentation/healthkit/hkunit
    /// https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/dietaryenergyconsumed
    /// https://developer.apple.com/documentation/foundation/iso8601dateformatter
    static func record(recordType: String, samples: [HKSample]) {
        let runtime = HookRuntime.shared
        for sample in samples {
            let minutes = Int(max(0, sample.endDate.timeIntervalSince(sample.startDate) / 60))
            let event: HookEvent?
            switch recordType {
            case HealthMapper.sleep:
                event = HealthMapper.fromRecord(HealthMapper.sleep, minutes: minutes)
            case HealthMapper.workout:
                let activity = (sample as? HKWorkout).map { activityName($0.workoutActivityType) } ?? "other"
                event = HealthMapper.fromRecord(HealthMapper.workout, minutes: minutes, activity: activity)
            case meal:
                // HealthKit has no standard meal-type field, so the meal is always `unknown`; the time is never guessed.
                if let quantitySample = sample as? HKQuantitySample {
                    let kcal = quantitySample.quantity.doubleValue(for: HKUnit.kilocalorie())
                    let formatter = ISO8601DateFormatter()
                    meals.add(meal: "unknown", occurredAt: formatter.string(from: quantitySample.startDate),
                              kilocalories: kcal)
                }
                event = nil
            default:
                event = nil
            }
            if let event {
                _ = runtime.recorder.record(event, eventId: runtime.newEventId(), occurredAt: runtime.now())
            }
        }
        for mealEvent in meals.flush() {
            _ = runtime.recorder.record(mealEvent, eventId: runtime.newEventId(),
                                        occurredAt: mealEvent.occurredAt ?? runtime.now())
        }
    }

    /// The Apple activity type, mapped to the contract's `activity` values.
    ///
    /// https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype
    static func activityName(_ activity: HKWorkoutActivityType) -> String {
        switch activity {
        case .running: return "run"
        case .walking: return "walk"
        case .cycling: return "cycle"
        case .swimming: return "swim"
        case .traditionalStrengthTraining, .functionalStrengthTraining: return "strength"
        case .highIntensityIntervalTraining: return "hiit"
        case .yoga: return "yoga"
        default: return "other"
        }
    }

    /// https://developer.apple.com/documentation/healthkit/hkobjecttype/categorytype(foridentifier:)
    /// https://developer.apple.com/documentation/healthkit/hkobjecttype/quantitytype(foridentifier:)
    static func sampleType(for recordType: String) -> HKSampleType? {
        switch recordType {
        case HealthMapper.sleep: return HKObjectType.categoryType(forIdentifier: .sleepAnalysis)
        case HealthMapper.workout: return HKObjectType.workoutType()
        case meal: return HKObjectType.quantityType(forIdentifier: .dietaryEnergyConsumed)
        default: return nil
        }
    }
}
#endif

#if canImport(CoreMotion)
import CoreMotion
import Foundation
import PhoneSignalsCore

/// Journeys: Core Motion's activity data. `automotive` says the phone is in a vehicle,
/// and Core Motion never says which kind. The platform's properties are not mutually exclusive — a car stopped at a
/// red light is `automotive` and `stationary` at once — so `automotive` is read first and the others only label a
/// sample that is not one.
///
/// Live updates arrive only while the app runs, and the rest is a query of the past when the app next wakes: the
/// docs say the system stores only the last seven days of activity data at most, and that a delay of up to several
/// minutes in reported activities is expected. A sample the platform is unsure of (`low` confidence) changes
/// nothing, which is [JourneyMapper]'s rule for every sample it is given.
///
/// Reading motion data needs `NSMotionUsageDescription` in the app's Info.plist.
///
/// https://developer.apple.com/documentation/coremotion/cmmotionactivitymanager
/// https://developer.apple.com/documentation/coremotion/cmmotionactivitymanager/startactivityupdates(to:withhandler:)
/// https://developer.apple.com/documentation/coremotion/cmmotionactivitymanager/queryactivitystarting(from:to:to:withhandler:)
/// https://developer.apple.com/documentation/coremotion/cmmotionactivity
/// https://developer.apple.com/documentation/coremotion/cmmotionactivity/automotive
/// https://developer.apple.com/documentation/coremotion/cmmotionactivity/stationary
/// https://developer.apple.com/documentation/coremotion/cmmotionactivity/startdate
/// https://developer.apple.com/documentation/coremotion/cmmotionactivity/confidence
/// https://developer.apple.com/documentation/bundleresources/information-property-list/nsmotionusagedescription
/// https://developer.apple.com/documentation/foundation/iso8601dateformatter
enum JourneyHook {
    private static let manager = CMMotionActivityManager()
    private static let mapper = JourneyMapper()
    private static let formatter = ISO8601DateFormatter()

    /// Live updates, while the app is running.
    static func startUpdates() {
        guard CMMotionActivityManager.isActivityAvailable() else { return }
        manager.startActivityUpdates(to: .main) { activity in
            guard let activity else { return }
            observe(activity)
        }
    }

    /// What the phone learnt while the app was not running: the last seven days at most.
    static func catchUp(now: Date = Date()) {
        guard CMMotionActivityManager.isActivityAvailable() else { return }
        guard let from = Calendar.current.date(byAdding: .day, value: -7, to: now) else { return }
        manager.queryActivityStarting(from: from, to: now, to: .main) { activities, _ in
            for activity in activities ?? [] { observe(activity) }
            flush(at: formatter.string(from: now))
        }
    }

    /// One sample: the platform's own name for the activity, and its confidence, go to the mapper and no further.
    static func observe(_ activity: CMMotionActivity) {
        let label: String
        if activity.automotive {
            label = JourneyMapper.automotive
        } else if activity.walking {
            label = "walking"
        } else if activity.running {
            label = "running"
        } else if activity.cycling {
            label = "cycling"
        } else if activity.stationary {
            label = "still"
        } else {
            label = "unknown"
        }
        let confidence: String
        switch activity.confidence {
        case .high: confidence = "high"
        case .medium: confidence = "medium"
        case .low: confidence = "low"
        @unknown default: confidence = "low"
        }
        let at = formatter.string(from: activity.startDate)
        let runtime = HookRuntime.shared
        for hook in mapper.sample(activity: label, confidence: confidence, at: at) {
            _ = runtime.recorder.record(hook, eventId: runtime.newEventId(), occurredAt: hook.occurredAt ?? at)
        }
    }

    /// Call when the app wakes: a journey that has reached five minutes starts, and a stop of three minutes ends.
    static func flush(at: String = ISO8601DateFormatter().string(from: Date())) {
        let runtime = HookRuntime.shared
        for hook in mapper.flush(at: at) {
            _ = runtime.recorder.record(hook, eventId: runtime.newEventId(), occurredAt: hook.occurredAt ?? at)
        }
    }
}
#endif
