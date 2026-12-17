/// The platform hooks as mappers: what the platform reports in, the event to record out,
/// or nothing. No platform imports here: the glue that receives the callback is under mobile-pack/platform/, and it
/// does nothing but call one of these and then `Recorder.record`.
///
/// Every case in vectors/hooks.json is one of these calls, and the Kotlin core answers all of them the same way.

/// What a hook decided to record: the kind, the platform's label if the kind takes one, and the data values.
public struct HookEvent {
    public let kind: SignalKind
    public let label: String?
    public let data: [(String, JsonValue)]
    public let occurredAt: String?

    public init(kind: SignalKind, label: String? = nil, data: [(String, JsonValue)] = [],
                occurredAt: String? = nil) {
        self.kind = kind
        self.label = label
        self.data = data
        self.occurredAt = occurredAt
    }

    /// The value of one data key, as the event will send it.
    public func dataValue(_ key: String) -> JsonValue? {
        for entry in data where entry.0 == key { return entry.1 }
        return nil
    }
}

private func minuteData(_ minutes: Int) -> [(String, JsonValue)] {
    [("minutes", .number(String(minutes)))]
}

/// The charger. Android reports it as a broadcast; iOS only as a Shortcuts automation, so it names the direction.
public enum PowerMapper {
    public static let connectedAction = "android.intent.action.ACTION_POWER_CONNECTED"
    public static let disconnectedAction = "android.intent.action.ACTION_POWER_DISCONNECTED"

    /// `level` is the battery percentage and `plugged` the plug type: the platform reports both, and neither is in
    /// the contract, so neither reaches the event. An action this plugin does not answer returns nil.
    public static func fromAction(_ action: String, level: Double? = nil, plugged: String? = nil) -> HookEvent? {
        switch action {
        case connectedAction: return HookEvent(kind: .powerConnected)
        case disconnectedAction: return HookEvent(kind: .powerDisconnected)
        default: return nil
        }
    }

    /// iOS: the automation says which way the charger went.
    public static func fromShortcut(_ direction: String) -> HookEvent? {
        switch direction {
        case "connected": return HookEvent(kind: .powerConnected)
        case "disconnected": return HookEvent(kind: .powerDisconnected)
        default: return nil
        }
    }
}

/// The start of the day. Android has no such event: the app registers for the first unlock of its own local day and
/// calls `fromUnlock` with whether this was that one. iOS has an alarm automation, a different source, and the
/// contract's `source` says which it was.
public enum DayMapper {
    public static func fromUnlock(firstOfDay: Bool) -> HookEvent? {
        firstOfDay ? HookEvent(kind: .dayStarted, data: [("source", .string("unlock"))]) : nil
    }

    public static func fromAlarm(alarmStopped: Bool) -> HookEvent? {
        alarmStopped ? HookEvent(kind: .dayStarted, data: [("source", .string("alarm"))]) : nil
    }
}

/// A health record the poll found. Android polls Health Connect's changes token; iOS uses an anchored query. Either
/// way the platform reports a record type and a duration, and only the two types the contract has become events.
public enum HealthMapper {
    public static let sleep = "sleep.session"
    public static let workout = "exercise.session"

    public static func fromRecord(_ recordType: String, minutes: Int?, activity: String? = nil) -> HookEvent? {
        switch recordType {
        case sleep:
            guard let minutes else { return nil }
            return HookEvent(kind: .sleepEnded, data: minuteData(minutes))
        case workout:
            guard let minutes, let activity else { return nil }
            return HookEvent(kind: .workoutEnded, data: [("activity", .string(activity))] + minuteData(minutes))
        default:
            return nil
        }
    }
}

/// Driving: the car's own connection tells the phone before anything else does, on both platforms.
public enum DriveMapper {
    public static func fromCarConnection(connected: Bool) -> HookEvent {
        HookEvent(kind: connected ? .driveStarted : .driveEnded)
    }
}

/// A tap the user set up: a tile or widget on Android, an App Intent or Control on iOS, and for a tag the record
/// the user wrote, never the tag's serial. A label the contract would refuse is a tap that records nothing.
public enum TapMapper {
    public static func fromTile(label: String?) -> HookEvent? {
        guard let label, EventBuilder.validLabel(label) else { return nil }
        return HookEvent(kind: .checkinTapped, label: label)
    }

    public static func fromTag(label: String?) -> HookEvent? {
        guard let label, EventBuilder.validLabel(label) else { return nil }
        return HookEvent(kind: .tagTapped, label: label)
    }
}

/// A meal record. The platform reports one record at a time, with the meal type, the record's start time and any
/// energy, and may include a food name: `foodName` is accepted so the caller can pass the raw platform record and is
/// never read into an event. Records are grouped when `MealMapper.flush` is called: one event per (local date,
/// named meal) and one per 60-minute window for `unknown`; `occurredAt` is the earliest record's start, and
/// `kcal_today` is the whole day's energy rounded down, or null when no record that day carried energy.
public struct MealRecord {
    public let meal: String?
    public let occurredAt: String
    public let kilocalories: Double?
    public let foodName: String?

    public init(meal: String?, occurredAt: String, kilocalories: Double?, foodName: String? = nil) {
        self.meal = meal
        self.occurredAt = occurredAt
        self.kilocalories = kilocalories
        self.foodName = foodName
    }
}

public final class MealMapper {
    private struct Pending {
        let meal: String
        let occurredAt: String
        let millis: Int64
        let kilocalories: Double?
        let index: Int
    }

    private var pending: [Pending] = []
    private var nextIndex = 0
    private var sentMeals: Set<String> = []
    private var dayEnergy: [String: Double] = [:]
    private var dayHasEnergy: Set<String> = []
    private var unknownWindows: [Int64] = []

    public init() {}

    /// A single record mapped without grouping, for the hook vectors.
    public func fromRecord(meal: String?, kcalToday: Int? = nil, foodName: String? = nil) -> HookEvent? {
        guard let meal, Allowed.meals.contains(meal) else { return nil }
        return HookEvent(kind: .mealLogged, data: mealData(meal, kcalToday.map { Int64($0) }))
    }

    public func add(meal: String?, occurredAt: String, kilocalories: Double?, foodName: String? = nil) {
        guard let meal, Allowed.meals.contains(meal), let millis = Time.parseRfc3339(occurredAt) else { return }
        pending.append(Pending(meal: meal, occurredAt: occurredAt, millis: millis,
                               kilocalories: kilocalories, index: nextIndex))
        nextIndex += 1
    }

    public func add(_ record: MealRecord) {
        add(meal: record.meal, occurredAt: record.occurredAt, kilocalories: record.kilocalories,
            foodName: record.foodName)
    }

    public func flush() -> [HookEvent] {
        guard !pending.isEmpty else { return [] }
        let sorted = pending.sorted { lhs, rhs in
            lhs.millis == rhs.millis ? lhs.index < rhs.index : lhs.millis < rhs.millis
        }
        for record in sorted {
            let date = localDate(record.occurredAt)
            if let kcal = record.kilocalories {
                dayEnergy[date, default: 0] += kcal
                dayHasEnergy.insert(date)
            }
        }
        var events: [HookEvent] = []
        for record in sorted {
            let date = localDate(record.occurredAt)
            if record.meal == "unknown" {
                let window = unknownWindows.contains { record.millis >= $0 && record.millis < $0 + 3_600_000 }
                if window { continue }
                unknownWindows.append(record.millis)
                events.append(HookEvent(kind: .mealLogged, data: mealData("unknown", kcalToday(date)),
                                        occurredAt: record.occurredAt))
                continue
            }
            let key = "\(date)|\(record.meal)"
            if !sentMeals.insert(key).inserted { continue }
            events.append(HookEvent(kind: .mealLogged, data: mealData(record.meal, kcalToday(date)),
                                    occurredAt: record.occurredAt))
        }
        pending.removeAll()
        return events
    }

    private func localDate(_ occurredAt: String) -> String { String(occurredAt.prefix(10)) }

    private func kcalToday(_ date: String) -> Int64? {
        guard dayHasEnergy.contains(date) else { return nil }
        let total = dayEnergy[date] ?? 0
        return Int64(min(20000.0, max(0.0, total)).rounded(.down))
    }

    private func mealData(_ meal: String, _ kcalToday: Int64?) -> [(String, JsonValue)] {
        [("meal", .string(meal)), ("kcal_today", kcalToday.map { .number(String($0)) } ?? .null)]
    }
}

/// The user's known networks, by the phone's own identifier, and the 60-second hold on a loss. The identifier is an
/// input only: every event carries the user's label, and nothing else. A lost network that rejoins within 60 seconds
/// sends neither event; a loss still held after 60 seconds is sent by `flush`.
public final class NetworkMapper {
    private struct HeldLost {
        let label: String
        let at: String
        let millis: Int64
    }

    private let known: [String: String]
    private var heldLost: [String: HeldLost] = [:]

    public init(known: [String: String] = [:]) {
        self.known = known
    }

    /// iOS: the automation passes the user's label directly; there is no identifier on that platform.
    public func fromLabel(_ label: String?, connected: Bool) -> HookEvent? {
        guard let label, EventBuilder.validLabel(label) else { return nil }
        return HookEvent(kind: connected ? .networkJoined : .networkLost, label: label)
    }

    public func joined(identifier: String?, at: String) -> [HookEvent] {
        guard let identifier, let label = known[identifier], let millis = Time.parseRfc3339(at) else { return [] }
        var events: [HookEvent] = []
        if let held = heldLost.removeValue(forKey: label) {
            if millis - held.millis <= 60_000 { return [] }
            events.append(HookEvent(kind: .networkLost, label: label, occurredAt: held.at))
        }
        events.append(HookEvent(kind: .networkJoined, label: label, occurredAt: at))
        return events
    }

    public func lost(identifier: String?, at: String) -> HookEvent? {
        guard let identifier, let label = known[identifier], let millis = Time.parseRfc3339(at) else { return nil }
        if heldLost[label] == nil {
            heldLost[label] = HeldLost(label: label, at: at, millis: millis)
        }
        return nil
    }

    public func flush(at: String) -> [HookEvent] {
        guard let now = Time.parseRfc3339(at) else { return [] }
        let due = heldLost.values.filter { now - $0.millis > 60_000 }
            .sorted { lhs, rhs in
                lhs.millis == rhs.millis ? lhs.label < rhs.label : lhs.millis < rhs.millis
            }
        for entry in due { heldLost.removeValue(forKey: entry.label) }
        return due.map { HookEvent(kind: .networkLost, label: $0.label, occurredAt: $0.at) }
    }
}

/// The user's focus modes, by the system's own name for each, and the 60-second hold on a mode turning off. The
/// system's name is an input only: every event carries the user's label, and nothing else. An off that returns
/// within 60 seconds sends neither event (the same rule as a network loss); an off still held after 60 seconds is
/// sent by `flush`, and a later return with no flush in between sends the off and then the on.
public final class FocusMapper {
    private struct HeldOff {
        let label: String
        let at: String
        let millis: Int64
    }

    private let known: [String: String]
    private var heldOff: [String: HeldOff] = [:]

    public init(known: [String: String] = [:]) {
        self.known = known
    }

    /// iOS: the Focus filter passes the user's label directly; there is no system name on that platform.
    public func fromLabel(_ label: String?, state: String?) -> HookEvent? {
        guard let label, EventBuilder.validLabel(label), let state, Allowed.states.contains(state) else { return nil }
        return HookEvent(kind: .focusChanged, label: label, data: focusData(state))
    }

    public func changed(identifier: String?, state: String?, at: String) -> [HookEvent] {
        guard let identifier, let label = known[identifier], let state, Allowed.states.contains(state),
              let millis = Time.parseRfc3339(at) else { return [] }
        if state == "off" {
            if heldOff[label] == nil { heldOff[label] = HeldOff(label: label, at: at, millis: millis) }
            return []
        }
        var events: [HookEvent] = []
        if let held = heldOff.removeValue(forKey: label) {
            if millis - held.millis <= 60_000 { return [] }
            events.append(HookEvent(kind: .focusChanged, label: label, data: focusData("off"), occurredAt: held.at))
        }
        events.append(HookEvent(kind: .focusChanged, label: label, data: focusData("on"), occurredAt: at))
        return events
    }

    public func flush(at: String) -> [HookEvent] {
        guard let now = Time.parseRfc3339(at) else { return [] }
        let due = heldOff.values.filter { now - $0.millis > 60_000 }
            .sorted { lhs, rhs in
                lhs.millis == rhs.millis ? lhs.label < rhs.label : lhs.millis < rhs.millis
            }
        for entry in due { heldOff.removeValue(forKey: entry.label) }
        return due.map { HookEvent(kind: .focusChanged, label: $0.label, data: focusData("off"), occurredAt: $0.at) }
    }

    private func focusData(_ state: String) -> [(String, JsonValue)] {
        [("state", .string(state))]
    }
}

/// The user's known audio devices, by the phone's own identifier for each, and the 60-second hold on a disconnect.
/// The identifier, such as a Bluetooth address, is an input only: every event carries the user's label. The hold
/// is the network rule with different names: a disconnect that returns within 60 seconds sends neither event, a
/// disconnect still held after 60 seconds is sent by `flush`, and a later return with no flush sends both, in order.
public final class AudioMapper {
    private struct HeldDisconnect {
        let label: String
        let at: String
        let millis: Int64
    }

    private let known: [String: String]
    private var held: [String: HeldDisconnect] = [:]

    public init(known: [String: String] = [:]) {
        self.known = known
    }

    /// iOS: the automation passes the user's label directly; the app never sees the device's identifier.
    public func fromLabel(_ label: String?, connected: Bool?) -> HookEvent? {
        guard let label, EventBuilder.validLabel(label), let connected else { return nil }
        return HookEvent(kind: connected ? .audioConnected : .audioDisconnected, label: label)
    }

    public func connected(identifier: String?, at: String) -> [HookEvent] {
        guard let identifier, let label = known[identifier], let millis = Time.parseRfc3339(at) else { return [] }
        var events: [HookEvent] = []
        if let heldDisconnect = held.removeValue(forKey: label) {
            if millis - heldDisconnect.millis <= 60_000 { return [] }
            events.append(HookEvent(kind: .audioDisconnected, label: label, occurredAt: heldDisconnect.at))
        }
        events.append(HookEvent(kind: .audioConnected, label: label, occurredAt: at))
        return events
    }

    public func disconnected(identifier: String?, at: String) -> HookEvent? {
        guard let identifier, let label = known[identifier], let millis = Time.parseRfc3339(at) else { return nil }
        if held[label] == nil { held[label] = HeldDisconnect(label: label, at: at, millis: millis) }
        return nil
    }

    public func flush(at: String) -> [HookEvent] {
        guard let now = Time.parseRfc3339(at) else { return [] }
        let due = held.values.filter { now - $0.millis > 60_000 }
            .sorted { lhs, rhs in
                lhs.millis == rhs.millis ? lhs.label < rhs.label : lhs.millis < rhs.millis
            }
        for entry in due { held.removeValue(forKey: entry.label) }
        return due.map { HookEvent(kind: .audioDisconnected, label: $0.label, occurredAt: $0.at) }
    }
}

/// Time in a vehicle: a car, a bus, a train or a tram, all the same to the phone. The platform's own activity name
/// is an input only, and no event ever says what kind of vehicle it was. A segment counts once it reaches five
/// minutes; a stop of under three minutes joins one journey and three minutes or longer ends it. `journey.started`
/// carries the segment's true start and `journey.ended` its length in whole minutes, rounded down, 5 to 1440.
///
/// Android reports a vehicle enter and exit (the Activity Recognition Transition API); iOS reports CMMotionActivity
/// samples, which is what `sample` takes. A sample the platform is unsure of changes nothing.
public final class JourneyMapper {
    public static let inVehicle = "in_vehicle"
    public static let automotive = "automotive"
    public static let fiveMinutes: Int64 = 300_000
    public static let stopJoin: Int64 = 180_000

    private var active = false
    private var startAt: String?
    private var startMillis: Int64 = 0
    private var started = false
    private var stopAt: String?
    private var stopMillis: Int64 = 0

    public init() {}

    /// iOS: one Core Motion activity sample. A low-confidence sample says nothing, so it changes nothing.
    public func sample(activity: String?, confidence: String?, at: String) -> [HookEvent] {
        if confidence == "low" { return [] }
        if activity == JourneyMapper.inVehicle || activity == JourneyMapper.automotive { return entered(at: at) }
        return exited(at: at)
    }

    /// The vehicle segment entered at `at`.
    public func entered(at: String) -> [HookEvent] {
        guard let millis = Time.parseRfc3339(at) else { return [] }
        if stopAt != nil {
            if millis - stopMillis < JourneyMapper.stopJoin {
                stopAt = nil
                active = true
                return maybeStart(at: at)
            }
            let events = finish()
            begin(at: at, millis: millis)
            return events
        }
        if active { return [] }
        begin(at: at, millis: millis)
        return []
    }

    /// The vehicle segment exited at `at`. The journey is held for three minutes in case the vehicle resumes.
    public func exited(at: String) -> [HookEvent] {
        guard let millis = Time.parseRfc3339(at) else { return [] }
        if !active { return [] }
        active = false
        stopAt = at
        stopMillis = millis
        return maybeStart(at: at)
    }

    /// `at` is the moment the app asked: a journey that has reached five minutes starts, and a stop ends.
    public func flush(at: String) -> [HookEvent] {
        guard let millis = Time.parseRfc3339(at) else { return [] }
        var events: [HookEvent] = []
        if active, !started, millis - startMillis >= JourneyMapper.fiveMinutes {
            started = true
            events.append(HookEvent(kind: .journeyStarted, occurredAt: startAt))
        }
        if !active, stopAt != nil, millis - stopMillis >= JourneyMapper.stopJoin {
            events.append(contentsOf: finish())
        }
        return events
    }

    private func begin(at: String, millis: Int64) {
        active = true
        startAt = at
        startMillis = millis
        started = false
        stopAt = nil
    }

    private func maybeStart(at: String) -> [HookEvent] {
        guard let millis = Time.parseRfc3339(at) else { return [] }
        if !started, millis - startMillis >= JourneyMapper.fiveMinutes {
            started = true
            return [HookEvent(kind: .journeyStarted, occurredAt: startAt)]
        }
        return []
    }

    private func finish() -> [HookEvent] {
        var events: [HookEvent] = []
        let stop = stopAt
        if !started, stopMillis - startMillis >= JourneyMapper.fiveMinutes {
            started = true
            events.append(HookEvent(kind: .journeyStarted, occurredAt: startAt))
        }
        if started, let stop {
            let raw = (stopMillis - startMillis) / 60_000
            let minutes = Int(min(max(raw, 5), 1440))
            events.append(HookEvent(kind: .journeyEnded, data: minuteData(minutes), occurredAt: stop))
        }
        active = false
        startAt = nil
        started = false
        stopAt = nil
        return events
    }
}

/// Airplane mode, held for five minutes. An `on` is held: if it turns `off` within five minutes neither is sent; an
/// `on` still held after five minutes is sent (by `flush`) at the time it was turned on; an `off` with no flush in
/// between sends both, in order; an `off` with nothing held is sent straight away.
public final class AirplaneMapper {
    public static let holdMillis: Int64 = 300_000

    private var onAt: String?
    private var onMillis: Int64 = 0

    public init() {}

    public func changed(state: String?, at: String) -> [HookEvent] {
        guard state == "on" || state == "off", let millis = Time.parseRfc3339(at) else { return [] }
        if state == "on" {
            if onAt == nil {
                onAt = at
                onMillis = millis
            }
            return []
        }
        guard let held = onAt else { return [event("off", at: at)] }
        onAt = nil
        if millis - onMillis <= AirplaneMapper.holdMillis { return [] }
        return [event("on", at: held), event("off", at: at)]
    }

    public func flush(at: String) -> [HookEvent] {
        guard let millis = Time.parseRfc3339(at), let held = onAt else { return [] }
        if millis - onMillis <= AirplaneMapper.holdMillis { return [] }
        onAt = nil
        return [event("on", at: held)]
    }

    private func event(_ state: String, at: String) -> HookEvent {
        HookEvent(kind: .airplaneChanged, data: [("state", .string(state))], occurredAt: at)
    }
}

/// Recording one hook's event: the consent gate first, then the outbox with its own rules (contract sections 6 and
/// 7). No hook may bypass this, which is what T3-02 holds: a family the user has not granted is never recorded,
/// whatever the platform reported.
public final class Recorder {
    private let consent: Consent
    private let outbox: Outbox
    private let counters: Counters

    public init(consent: Consent, outbox: Outbox, counters: Counters) {
        self.consent = consent
        self.outbox = outbox
        self.counters = counters
    }

    @discardableResult
    public func record(_ hook: HookEvent, eventId: String, occurredAt: String) -> Bool {
        guard consent.allows(hook.kind) else {
            counters.add("notRecordedNoGrant")
            return false
        }
        return outbox.record(SignalEvent(kind: hook.kind, eventId: eventId, occurredAt: occurredAt,
                                         label: hook.label, data: hook.data))
    }
}
