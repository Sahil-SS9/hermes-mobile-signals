/// The eleven kinds of the first set (APP-CONTRACT-SIGNALS.md section 4), each with the family it belongs to and
/// the data keys it is allowed to carry. A kind that is not in this list cannot be built at all.
public enum SignalKind: String, CaseIterable, Sendable {
    case powerConnected = "power.connected"
    case powerDisconnected = "power.disconnected"
    case dayStarted = "day.started"
    case sleepEnded = "sleep.ended"
    case workoutEnded = "workout.ended"
    case mealLogged = "meal.logged"
    case networkJoined = "network.joined"
    case networkLost = "network.lost"
    case focusChanged = "focus.changed"
    case audioConnected = "audio.connected"
    case audioDisconnected = "audio.disconnected"
    case journeyStarted = "journey.started"
    case journeyEnded = "journey.ended"
    case airplaneChanged = "airplane.changed"
    case driveStarted = "drive.started"
    case driveEnded = "drive.ended"
    case checkinTapped = "checkin.tapped"
    case tagTapped = "tag.tapped"
    case placeArrived = "place.arrived"
    case placeLeft = "place.left"

    public var wire: String { rawValue }

    public var family: String {
        switch self {
        case .powerConnected, .powerDisconnected: return "signals.power"
        case .dayStarted: return "signals.rhythm"
        case .sleepEnded, .workoutEnded: return "signals.health"
        case .mealLogged: return "signals.food"
        case .networkJoined, .networkLost: return "signals.network"
        case .focusChanged: return "signals.focus"
        case .audioConnected, .audioDisconnected: return "signals.devices"
        case .journeyStarted, .journeyEnded, .airplaneChanged: return "signals.travel"
        case .driveStarted, .driveEnded: return "signals.driving"
        case .checkinTapped, .tagTapped: return "signals.taps"
        case .placeArrived, .placeLeft: return "location.geofence"
        }
    }

    public var feature: String {
        switch self {
        case .placeArrived, .placeLeft: return "geofences"
        default: return family
        }
    }

    public var labelRequired: Bool {
        switch self {
        case .checkinTapped, .tagTapped, .placeArrived, .placeLeft, .networkJoined, .networkLost,
             .focusChanged, .audioConnected, .audioDisconnected:
            return true
        default: return false
        }
    }

    public var dataKeys: [String] {
        switch self {
        case .dayStarted: return ["source"]
        case .sleepEnded: return ["minutes"]
        case .workoutEnded: return ["activity", "minutes"]
        case .mealLogged: return ["meal", "kcal_today"]
        case .focusChanged: return ["state"]
        case .journeyEnded: return ["minutes"]
        case .airplaneChanged: return ["state"]
        default: return []
        }
    }
}

/// The activities a workout may name, and the sources a day may start from.
public enum Allowed {
    public static let activities = ["run", "walk", "cycle", "swim", "strength", "hiit", "yoga", "other"]
    public static let sources = ["unlock", "alarm"]
    public static let meals = ["breakfast", "lunch", "dinner", "snack", "unknown"]
    public static let states = ["on", "off"]
}

/// One event, in the shape the host is sent. The body is built here and nowhere else, so both cores send the same
/// bytes: five keys in the contract's order, and for a kind with data, its keys in the order the table lists them.
public struct SignalEvent {
    public let kind: SignalKind
    public let eventId: String
    public let occurredAt: String
    public let label: String?
    public let data: [(String, JsonValue)]

    public init(kind: SignalKind, eventId: String, occurredAt: String, label: String?, data: [(String, JsonValue)]) {
        self.kind = kind
        self.eventId = eventId
        self.occurredAt = occurredAt
        self.label = label
        self.data = data
    }

    public func dataValue(_ key: String) -> JsonValue? {
        for entry in data where entry.0 == key { return entry.1 }
        return nil
    }

    public func dataInteger(_ key: String) -> Int64? { dataValue(key)?.integerValue }

    public func dataString(_ key: String) -> String? { dataValue(key)?.stringValue }

    /// The body as a value, in the contract's order.
    public func body() -> JsonValue {
        var dataEntries: [(String, JsonValue)] = []
        for key in kind.dataKeys {
            dataEntries.append((key, dataValue(key) ?? .null))
        }
        return .object([
            ("kind", .string(kind.wire)),
            ("event_id", .string(eventId)),
            ("occurred_at", .string(occurredAt)),
            ("label", label.map { JsonValue.string($0) } ?? .null),
            ("data", .object(dataEntries)),
        ])
    }

    /// The body as the bytes that go on the wire.
    public func bodyJSON() -> String { Json.write(body()) }

    /// When the system reported it, for ordering the outbox.
    public func occurredAtMillis() -> Int64 { Time.parseRfc3339(occurredAt) ?? 0 }
}

/// Either the event, or the name of the field to blame (APP-CONTRACT-SIGNALS.md section 8.2).
public enum BuildResult {
    case accepted(SignalEvent)
    case refused(String)
}

public enum EventBuilder {
    static let bodyKeys = ["kind", "event_id", "occurred_at", "label", "data"]

    public static func build(_ body: JsonValue?) -> BuildResult {
        guard let object = body, let _ = object.entries else { return .refused("body") }
        for key in bodyKeys where !object.has(key) { return .refused(key) }
        guard let kind = SignalKind(rawValue: object.string("kind") ?? "") else { return .refused("kind") }
        for key in object.keys.sorted() where !bodyKeys.contains(key) { return .refused(key) }
        guard case let .string(eventId)? = object.get("event_id"), validUuid4(eventId) else {
            return .refused("event_id")
        }
        guard let occurredAt = object.string("occurred_at"), Time.parseRfc3339(occurredAt) != nil else {
            return .refused("occurred_at")
        }
        let labelValue = object.get("label")
        let label: String?
        if kind.labelRequired {
            guard let text = labelValue?.stringValue, validLabel(text) else { return .refused("label") }
            label = text
        } else {
            guard let value = labelValue, case .null = value else { return .refused("label") }
            label = nil
        }
        guard let dataValue = object.get("data"), let data = dataValue.entries else { return .refused("data") }
        for key in dataValue.keys.sorted() where !kind.dataKeys.contains(key) { return .refused("data.\(key)") }
        for key in kind.dataKeys where !dataValue.has(key) { return .refused("data.\(key)") }
        if let refusal = validateData(kind, dataValue) { return .refused(refusal) }
        let ordered = kind.dataKeys.compactMap { key in dataValue.get(key).map { (key, $0) } }
        return .accepted(SignalEvent(kind: kind, eventId: eventId, occurredAt: occurredAt, label: label, data: ordered))
    }

    private static func validateData(_ kind: SignalKind, _ data: JsonValue) -> String? {
        switch kind {
        case .dayStarted:
            guard let source = data.string("source"), Allowed.sources.contains(source) else { return "data.source" }
            return nil
        case .sleepEnded:
            guard let minutes = data.integer("minutes"), minutes >= 0, minutes <= 1440 else { return "data.minutes" }
            return nil
        case .workoutEnded:
            guard let activity = data.string("activity"), Allowed.activities.contains(activity) else {
                return "data.activity"
            }
            guard let minutes = data.integer("minutes"), minutes >= 1, minutes <= 600 else { return "data.minutes" }
            return nil
        case .mealLogged:
            guard let meal = data.string("meal"), Allowed.meals.contains(meal) else { return "data.meal" }
            guard let kcalValue = data.get("kcal_today") else { return "data.kcal_today" }
            if case .null = kcalValue { return nil }
            guard let kcal = kcalValue.integerValue, kcal >= 0, kcal <= 20000 else { return "data.kcal_today" }
            return nil
        case .focusChanged:
            guard let state = data.string("state"), Allowed.states.contains(state) else { return "data.state" }
            return nil
        case .journeyEnded:
            guard let minutes = data.integer("minutes"), minutes >= 5, minutes <= 1440 else { return "data.minutes" }
            return nil
        case .airplaneChanged:
            guard let state = data.string("state"), Allowed.states.contains(state) else { return "data.state" }
            return nil
        default:
            return nil
        }
    }

    public static func validUuid4(_ text: String) -> Bool {
        let characters = Array(text)
        guard characters.count == 36 else { return false }
        for index in [8, 13, 18, 23] where characters[index] != "-" { return false }
        for (index, character) in characters.enumerated() {
            if [8, 13, 18, 23].contains(index) { continue }
            if isLowerHex(character) { continue }
            return false
        }
        return characters[14] == "4" && "89ab".contains(characters[19])
    }

    public static func validLabel(_ text: String) -> Bool {
        let characters = Array(text)
        guard !characters.isEmpty, characters.count <= 32 else { return false }
        guard let first = characters.first, isLowerLetterOrDigit(first) else { return false }
        return characters.allSatisfy { isLowerLetterOrDigit($0) || $0 == "-" }
    }

    private static func isLowerLetterOrDigit(_ character: Character) -> Bool {
        guard character.isASCII else { return false }
        return character.isNumber || ("a"..."z").contains(character)
    }

    private static func isLowerHex(_ character: Character) -> Bool {
        guard character.isASCII else { return false }
        return character.isNumber || ("a"..."f").contains(character)
    }
}

/// The families the last registration said are on, and the features this build can do at all. A family needs both.
public final class Consent {
    private var grants: Set<String>
    private var capabilities: Set<String>

    public init(granted: [String], features: [String]) {
        grants = Set(granted)
        capabilities = Set(features)
    }

    public func allows(_ kind: SignalKind) -> Bool {
        grants.contains(kind.family) && capabilities.contains(kind.feature)
    }

    public func revoke(_ family: String) {
        grants.remove(family)
        capabilities.remove(family)
    }

    public func granted() -> [String] { grants.sorted() }

    public func features() -> [String] { capabilities.sorted() }
}

/// What the outbox does with one answer (APP-CONTRACT-SIGNALS.md section 5).
public enum Action: String, Sendable {
    case delete = "delete"
    case deleteDuplicate = "delete_duplicate"
    case deleteRejected = "delete_rejected"
    case deleteFamily = "delete_family"
    case stopPairing = "stop_pairing"
    case hold = "hold"
    case retryAfter = "retry_after"
    case retryBackoff = "retry_backoff"
}

public enum Answers {
    public static let noNetwork: Int = 0

    public static func decide(
        status: Int,
        body: JsonValue?,
        retryAfterSeconds: Int64?,
        kind: SignalKind
    ) -> Action {
        switch status {
        case 200:
            guard let answer = body, answer.entries != nil else { return .retryBackoff }
            switch answer.string("status") {
            case "accepted": return answer.bool("duplicate") == true ? .deleteDuplicate : .delete
            case "duplicate": return .deleteDuplicate
            default: return .retryBackoff
            }
        case 422: return .deleteRejected
        case 403: return .deleteFamily
        case 401: return .stopPairing
        case 409:
            let reason = body?.string("reason")
            let aPlace = kind.wire.hasPrefix("place.")
            return aPlace && reason == "not_confirmed" ? .hold : .retryBackoff
        case 429:
            return retryAfterSeconds != nil ? .retryAfter : .retryBackoff
        default:
            return .retryBackoff
        }
    }
}
