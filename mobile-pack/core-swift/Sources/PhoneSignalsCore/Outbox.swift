/// Everything the core dropped or sent, by name, so the settings screen can say why a signal stopped arriving
/// without a log (APP-CONTRACT-SIGNALS.md section 8.4).
public final class Counters {
    public static let keys = [
        "accepted",
        "duplicate",
        "rejected",
        "grantDropped",
        "rateLimited",
        "droppedOld",
        "droppedFull",
        "pairingRefused",
        "failed",
        "held",
        "notRecordedNoGrant",
        "recorded",
    ]

    private var values: [String: Int] = [:]

    public init() {
        for key in Counters.keys { values[key] = 0 }
    }

    public func add(_ key: String, by: Int = 1) {
        values[key] = (values[key] ?? 0) + by
    }

    public func of(_ key: String) -> Int { values[key] ?? 0 }

    public func snapshot() -> [String: Int] { values }

    public func asJSON() -> JsonValue {
        .object(Counters.keys.map { ($0, .number(String(of($0)))) })
    }
}

/// Where the outbox lives between runs. The platform supplies its own; this is the one the tests use.
public protocol OutboxStorage: AnyObject {
    func load() -> [SignalEvent]
    func save(_ events: [SignalEvent])
}

public final class InMemoryOutboxStorage: OutboxStorage {
    private var events: [SignalEvent] = []

    public init() {}

    public func load() -> [SignalEvent] { events }

    public func save(_ events: [SignalEvent]) { self.events = events }
}

public struct SenderConfig {
    public static let outboxLimit = 500
    public static let oldEventMillis: Int64 = 7 * 86400 * 1000
    public static let rateWindowMillis: Int64 = 3600 * 1000
    public static let defaultRateLimits: [String: Int] = [
        "power.connected": 30,
        "power.disconnected": 30,
        "drive.started": 20,
        "drive.ended": 20,
        "checkin.tapped": 60,
        "tag.tapped": 60,
        "day.started": 10,
        "sleep.ended": 10,
        "workout.ended": 10,
        "meal.logged": 10,
        "network.joined": 20,
        "network.lost": 20,
        "focus.changed": 20,
        "audio.connected": 20,
        "audio.disconnected": 20,
        "journey.started": 20,
        "journey.ended": 20,
        "airplane.changed": 20,
        "place.arrived": 10,
        "place.left": 10,
    ]

    public var limit: Int
    public var rateLimits: [String: Int]

    public init(limit: Int = SenderConfig.outboxLimit, rateLimits: [String: Int] = SenderConfig.defaultRateLimits) {
        self.limit = limit
        self.rateLimits = rateLimits
    }
}

/// One event waiting to be sent, and whether a place the host has not confirmed is holding it back.
public final class Queued {
    public let event: SignalEvent
    public let occurredMillis: Int64
    public var held = false

    public init(event: SignalEvent, occurredMillis: Int64) {
        self.event = event
        self.occurredMillis = occurredMillis
    }
}

/// The queue and its rules (APP-CONTRACT-SIGNALS.md sections 6 and 7): nothing is recorded for a family the user
/// has not granted, nothing older than a week is kept, the noisiest kind gives way when the queue is full, and
/// every drop is counted.
public final class Outbox {
    private let storage: OutboxStorage
    private let consent: Consent
    private let clock: Clock
    private let counters: Counters
    public let config: SenderConfig
    private var queue: [Queued] = []
    private var recordedTimes: [String: [Int64]] = [:]

    public init(
        storage: OutboxStorage,
        consent: Consent,
        clock: Clock,
        counters: Counters,
        config: SenderConfig = SenderConfig()
    ) {
        self.storage = storage
        self.consent = consent
        self.clock = clock
        self.counters = counters
        self.config = config
        for event in storage.load() { queue.append(Queued(event: event, occurredMillis: event.occurredAtMillis())) }
        sort()
    }

    public func events() -> [Queued] { queue }

    public func size() -> Int { queue.count }

    @discardableResult
    public func record(_ event: SignalEvent) -> Bool {
        guard consent.allows(event.kind) else {
            counters.add("notRecordedNoGrant")
            return false
        }
        sweep()
        let occurredMillis = event.occurredAtMillis()
        if occurredMillis < clock.nowMillis() - SenderConfig.oldEventMillis {
            counters.add("droppedOld")
            return false
        }
        var times = recordedTimes[event.kind.wire] ?? []
        let cutoff = clock.nowMillis() - SenderConfig.rateWindowMillis
        times.removeAll { $0 <= cutoff }
        let limit = config.rateLimits[event.kind.wire] ?? 10
        if times.count >= limit {
            counters.add("rateLimited")
            return false
        }
        if queue.count >= config.limit { dropNoisiest() }
        queue.append(Queued(event: event, occurredMillis: occurredMillis))
        sort()
        times.append(clock.nowMillis())
        recordedTimes[event.kind.wire] = times
        counters.add("recorded")
        persist()
        return true
    }

    /// Drops what is too old to send, counting each one. Runs before anything is sent and whenever an event arrives.
    public func sweep() {
        let cutoff = clock.nowMillis() - SenderConfig.oldEventMillis
        let dropped = queue.filter { $0.occurredMillis < cutoff }.count
        guard dropped > 0 else { return }
        queue.removeAll { $0.occurredMillis < cutoff }
        counters.add("droppedOld", by: dropped)
        persist()
    }

    /// The oldest event that is not held back, or nil when everything waiting is.
    public func nextSendable() -> Queued? { queue.first { !$0.held } }

    public func remove(_ queued: Queued) {
        queue.removeAll { $0 === queued }
        persist()
    }

    public func hold(_ queued: Queued) { queued.held = true }

    public func releaseHolds() {
        for queued in queue { queued.held = false }
    }

    /// How many events of this family were queued: what a refused grant takes away.
    @discardableResult
    public func removeFamily(_ family: String) -> Int {
        let before = queue.count
        queue.removeAll { $0.event.kind.family == family }
        let removed = before - queue.count
        if removed > 0 { persist() }
        return removed
    }

    private func dropNoisiest() {
        var counts: [String: Int] = [:]
        var oldest: [String: Int64] = [:]
        for queued in queue {
            let kind = queued.event.kind.wire
            counts[kind] = (counts[kind] ?? 0) + 1
            if oldest[kind] == nil { oldest[kind] = queued.occurredMillis }
        }
        let noisiest = counts.keys.sorted { left, right in
            let leftCount = counts[left] ?? 0
            let rightCount = counts[right] ?? 0
            if leftCount != rightCount { return leftCount > rightCount }
            let leftOldest = oldest[left] ?? 0
            let rightOldest = oldest[right] ?? 0
            if leftOldest != rightOldest { return leftOldest < rightOldest }
            return left < right
        }.first
        guard let victim = queue.first(where: { $0.event.kind.wire == noisiest }) else { return }
        queue.removeAll { $0 === victim }
        counters.add("droppedFull")
    }

    private func sort() {
        queue.sort { left, right in
            if left.occurredMillis != right.occurredMillis { return left.occurredMillis < right.occurredMillis }
            return left.event.eventId < right.event.eventId
        }
    }

    private func persist() {
        storage.save(queue.map(\.event))
    }
}
