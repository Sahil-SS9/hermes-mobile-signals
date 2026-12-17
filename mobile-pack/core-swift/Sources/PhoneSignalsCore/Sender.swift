/// The phone's own clock, injected so a test can stand anywhere in time.
public protocol Clock: AnyObject {
    func nowMillis() -> Int64
}

/// The one request the core makes, as bytes, so a test can compare them exactly.
public struct SignalRequest {
    public let method: String
    public let path: String
    public let headers: [String: String]
    public let body: String

    public init(method: String, path: String, headers: [String: String], body: String) {
        self.method = method
        self.path = path
        self.headers = headers
        self.body = body
    }
}

/// What came back: an HTTP status, the parsed body when there was one, and a Retry-After when the host sent one.
/// A status of `Answers.noNetwork` is a request that never reached the host.
public struct SignalResponse {
    public let status: Int
    public let body: JsonValue?
    public let retryAfterSeconds: Int64?

    public init(status: Int, body: JsonValue? = nil, retryAfterSeconds: Int64? = nil) {
        self.status = status
        self.body = body
        self.retryAfterSeconds = retryAfterSeconds
    }
}

public typealias HttpFunction = (SignalRequest) -> SignalResponse

/// One send, as the sender saw it: what went, when, what came back and what the outbox did about it.
public struct SendOutcome {
    public let eventId: String
    public let atMillis: Int64
    public let status: Int
    public let action: Action
}

/// The sender (APP-CONTRACT-SIGNALS.md sections 5, 7 and 8): one request at a time, in the order things happened,
/// with the ladder and its jitter between failures, and every answer applied to the outbox.
public final class Sender {
    public static let pumpLimit = 1000

    private let outbox: Outbox
    private let consent: Consent
    private let http: HttpFunction
    private let clock: Clock
    private let counters: Counters
    private let deviceId: String
    private let token: String
    private var generator: SplitMix64
    private var sending = false
    private var online = true

    public private(set) var failures = 0
    public private(set) var nextAttemptMillis: Int64
    public private(set) var paused = false

    public init(
        outbox: Outbox,
        consent: Consent,
        http: @escaping HttpFunction,
        clock: Clock,
        seed: UInt64,
        counters: Counters,
        deviceId: String = "phone",
        token: String = ""
    ) {
        self.outbox = outbox
        self.consent = consent
        self.http = http
        self.clock = clock
        self.counters = counters
        self.deviceId = deviceId
        self.token = token
        generator = SplitMix64(seed: seed)
        nextAttemptMillis = clock.nowMillis()
    }

    /// Records an event, and tries at once rather than waiting out whatever backoff was running.
    @discardableResult
    public func record(_ event: SignalEvent) -> Bool {
        let recorded = outbox.record(event)
        if recorded && !paused { nextAttemptMillis = clock.nowMillis() }
        return recorded
    }

    /// Sends until there is nothing more to send right now. Returns at once when paused, when there is no network,
    /// or when a send is already in flight: that last rule is what stops two sends overlapping when an event is
    /// recorded from inside an HTTP call.
    public func pump() -> [SendOutcome] {
        if paused || !online || sending { return [] }
        var outcomes: [SendOutcome] = []
        sending = true
        defer { sending = false }
        var steps = 0
        while true {
            steps += 1
            if steps > Sender.pumpLimit { break }
            outbox.sweep()
            let now = clock.nowMillis()
            if now < nextAttemptMillis { break }
            guard let head = outbox.nextSendable() else { break }
            let response = http(request(head.event))
            let action = apply(head, response, now: now)
            outcomes.append(SendOutcome(eventId: head.event.eventId, atMillis: now, status: response.status, action: action))
            if paused { break }
            if clock.nowMillis() < nextAttemptMillis { break }
        }
        return outcomes
    }

    private func apply(_ head: Queued, _ response: SignalResponse, now: Int64) -> Action {
        let action = Answers.decide(
            status: response.status,
            body: response.body,
            retryAfterSeconds: response.retryAfterSeconds,
            kind: head.event.kind
        )
        switch action {
        case .delete:
            outbox.remove(head)
            counters.add("accepted")
            succeed(now)
        case .deleteDuplicate:
            outbox.remove(head)
            counters.add("duplicate")
            succeed(now)
        case .deleteRejected:
            outbox.remove(head)
            counters.add("rejected")
            succeed(now)
        case .deleteFamily:
            let family = head.event.kind.family
            counters.add("grantDropped", by: outbox.removeFamily(family))
            consent.revoke(family)
            succeed(now)
        case .stopPairing:
            paused = true
            counters.add("pairingRefused")
        case .hold:
            outbox.hold(head)
            counters.add("held")
            nextAttemptMillis = now
        case .retryAfter:
            failures += 1
            if let wait = response.retryAfterSeconds {
                nextAttemptMillis = now + wait * 1000
            } else {
                nextAttemptMillis = now + Backoff.delayMillis(&generator, failures: failures)
            }
        case .retryBackoff:
            failures += 1
            counters.add("failed")
            nextAttemptMillis = now + Backoff.delayMillis(&generator, failures: failures)
        }
        return action
    }

    private func succeed(_ now: Int64) {
        failures = 0
        nextAttemptMillis = now
    }

    private func request(_ event: SignalEvent) -> SignalRequest {
        SignalRequest(
            method: "POST",
            path: "/devices/\(deviceId)/events",
            headers: [
                "X-Hermes-Mobile-Device-Token": token,
                "Content-Type": "application/json",
            ],
            body: event.bodyJSON()
        )
    }

    /// The phone has a network again (or has lost it). Coming back tries at once, without resetting the ladder.
    public func setOnline(_ onlineNow: Bool) {
        online = onlineNow
        if onlineNow && !paused { nextAttemptMillis = clock.nowMillis() }
    }

    public func onForeground() {
        if !paused { nextAttemptMillis = clock.nowMillis() }
    }

    public func onNewEvent() {
        if !paused { nextAttemptMillis = clock.nowMillis() }
    }

    /// The place a held event belongs to has been confirmed, so that event may go now.
    public func onPlaceConfirmed() {
        outbox.releaseHolds()
        if !paused { nextAttemptMillis = clock.nowMillis() }
    }

    /// The user paired the phone again after a refused token.
    public func resumeAfterPairing() {
        paused = false
        failures = 0
        nextAttemptMillis = clock.nowMillis()
    }
}
