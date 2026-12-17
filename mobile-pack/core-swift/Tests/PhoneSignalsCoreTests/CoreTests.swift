import Foundation
import Testing

@testable import PhoneSignalsCore

/// The eight claims, held against the same vectors the Kotlin core is held to.
final class FakeClock: Clock {
    var now: Int64

    init(_ now: Int64) {
        self.now = now
    }

    func nowMillis() -> Int64 { now }
}

private let idA = "b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1"
private let idB = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
private let idC = "11111111-1111-4111-8111-111111111111"
private let idD = "0f0f0f0f-0f0f-4f0f-af0f-0f0f0f0f0f0f"
private let base = Time.parseRfc3339("2026-12-14T07:30:00+00:00") ?? 0

private func accepted() -> JsonValue { .object([("status", .string("accepted"))]) }

private func buildEvent(
    _ kind: String,
    _ eventId: String,
    _ occurredAt: String,
    label: String? = nil,
    data: [(String, JsonValue)] = []
) throws -> SignalEvent {
    let body = JsonValue.object([
        ("kind", .string(kind)),
        ("event_id", .string(eventId)),
        ("occurred_at", .string(occurredAt)),
        ("label", label.map { JsonValue.string($0) } ?? .null),
        ("data", .object(data)),
    ])
    if case let .accepted(event) = EventBuilder.build(body) { return event }
    throw JsonError(message: "could not build \(kind)")
}

private struct Rig {
    let sender: Sender
    let outbox: Outbox
    let counters: Counters
    let storage: InMemoryOutboxStorage
}

private func rig(
    clock: FakeClock,
    granted: [String],
    features: [String],
    seed: UInt64,
    config: SenderConfig = SenderConfig(),
    http: @escaping HttpFunction
) -> Rig {
    let consent = Consent(granted: granted, features: features)
    let counters = Counters()
    let storage = InMemoryOutboxStorage()
    let outbox = Outbox(storage: storage, consent: consent, clock: clock, counters: counters, config: config)
    let sender = Sender(outbox: outbox, consent: consent, http: http, clock: clock, seed: seed, counters: counters)
    return Rig(sender: sender, outbox: outbox, counters: counters, storage: storage)
}

private func checkScenario(_ scenario: JsonValue) throws -> String? {
    guard let seed = scenario.integer("seed") else { return "no seed" }
    guard let startText = scenario.string("start"), let start = Time.parseRfc3339(startText) else { return "no start time" }
    let clock = FakeClock(start)
    let consent = Consent(granted: Vectors.strings(scenario, "granted"), features: Vectors.strings(scenario, "features"))
    var config = SenderConfig()
    if let given = scenario.get("config") {
        var limits = SenderConfig.defaultRateLimits
        if let listed = given.get("rate_limits")?.entries {
            for entry in listed { limits[entry.0] = Int(entry.1.integerValue ?? 10) }
        }
        config = SenderConfig(limit: Int(given.integer("outbox_limit") ?? Int64(SenderConfig.outboxLimit)), rateLimits: limits)
    }
    let counters = Counters()
    let storage = InMemoryOutboxStorage()
    let outbox = Outbox(storage: storage, consent: consent, clock: clock, counters: counters, config: config)
    var answers: [SignalResponse] = []
    var sent: [SendOutcome] = []
    let http: HttpFunction = { _ in
        if answers.isEmpty { return SignalResponse(status: 200, body: accepted()) }
        return answers.removeFirst()
    }
    let sender = Sender(
        outbox: outbox,
        consent: consent,
        http: http,
        clock: clock,
        seed: UInt64(seed),
        counters: counters
    )
    for step in Vectors.objects(scenario, "steps") {
        guard let atText = step.string("at"), let at = Time.parseRfc3339(atText) else { return "a step with no time" }
        clock.now = at
        switch step.string("do") {
        case "record":
            let built = EventBuilder.build(step.get("event"))
            if case let .refused(field) = built { return "a step records a body the contract refuses (\(field))" }
            if case let .accepted(event) = built { sender.record(event) }
        case "online": sender.setOnline(true)
        case "offline": sender.setOnline(false)
        case "foreground": sender.onForeground()
        case "place_confirmed": sender.onPlaceConfirmed()
        case "resume_after_pairing": sender.resumeAfterPairing()
        case "answer":
            answers.append(
                SignalResponse(
                    status: Int(step.integer("status") ?? 200),
                    body: step.get("body"),
                    retryAfterSeconds: step.integer("retry_after")
                )
            )
        case "pump": sent.append(contentsOf: sender.pump())
        default: return "a step that does something unknown: \(step.string("do") ?? "")"
        }
    }
    guard let expected = scenario.get("expect") else { return "no expectation" }
    let requests = JsonValue.array(
        sent.map { outcome in
            JsonValue.object([
                ("event_id", .string(outcome.eventId)),
                ("at", .string(Time.formatRfc3339(outcome.atMillis))),
                ("status", .number(String(outcome.status))),
                ("action", .string(outcome.action.rawValue)),
            ])
        }
    )
    if Json.write(requests) != Json.write(expected.get("requests") ?? .null) {
        return "requests \(Json.write(requests)) != \(Json.write(expected.get("requests") ?? .null))"
    }
    let outboxIds = JsonValue.array(outbox.events().map { JsonValue.string($0.event.eventId) })
    if Json.write(outboxIds) != Json.write(expected.get("outbox") ?? .null) {
        return "outbox \(Json.write(outboxIds)) != \(Json.write(expected.get("outbox") ?? .null))"
    }
    if Json.write(counters.asJSON()) != Json.write(expected.get("counters") ?? .null) {
        return "counters \(Json.write(counters.asJSON())) != \(Json.write(expected.get("counters") ?? .null))"
    }
    if sender.nextAttemptMillis != expected.integer("next_attempt_at_ms") {
        return "next attempt \(sender.nextAttemptMillis) != \(expected.integer("next_attempt_at_ms") ?? 0)"
    }
    if sender.paused != (expected.bool("paused") ?? false) {
        return "paused \(sender.paused) != \(expected.bool("paused") ?? false)"
    }
    return nil
}

@Test("T1-01 every case in events.json builds or is refused with the expected field")
func t1_01_eventCases() throws {
    let document = try Vectors.document("events.json")
    let kinds = document.get("kinds")
    let mine = Dictionary(uniqueKeysWithValues: SignalKind.allCases.map { ($0.wire, $0.dataKeys) })
    #expect(Set((kinds?.keys) ?? []) == Set(mine.keys), "the vector's kinds are not this core's kinds")
    for key in kinds?.keys ?? [] {
        let listed = (kinds?.get(key)?.items ?? []).compactMap(\.stringValue)
        #expect(listed == mine[key], "\(key) carries \(listed)")
    }
    for item in Vectors.objects(document, "cases") {
        let id = item.string("id") ?? ""
        guard let expect = item.get("expect") else {
            Issue.record("\(id) has no expectation")
            continue
        }
        switch EventBuilder.build(item.get("body")) {
        case let .accepted(event):
            #expect(expect.bool("build") == true, "\(id) built, but the vector says it is refused")
            #expect(event.bodyJSON() == expect.string("json"), "\(id) built \(event.bodyJSON())")
        case let .refused(field):
            #expect(expect.bool("build") == false, "\(id) refused with \(field), the vector says it builds")
            #expect(field == expect.string("refuse"), "\(id) refused \(field), expected \(expect.string("refuse") ?? "")")
        }
    }
}

@Test("T1-02 every answer in responses.json gives the expected outbox action")
func t1_02_answers() throws {
    let document = try Vectors.document("responses.json")
    let seed = UInt64(document.integer("seed") ?? 0)
    for item in Vectors.objects(document, "cases") {
        let id = item.string("id") ?? ""
        guard let kind = SignalKind(rawValue: item.string("kind") ?? "") else {
            Issue.record("\(id) names no kind")
            continue
        }
        guard let expect = item.get("expect") else {
            Issue.record("\(id) has no expectation")
            continue
        }
        let action = Answers.decide(
            status: Int(item.integer("status") ?? 0),
            body: item.get("body"),
            retryAfterSeconds: item.integer("retry_after"),
            kind: kind
        )
        #expect(action.rawValue == expect.string("action"), "\(id) answered \(action.rawValue)")
        if action == .retryBackoff {
            let failures = Int(expect.integer("failure") ?? 0)
            let floor = Backoff.baseSeconds(failures) * 1000
            let delay = Backoff.delayForFailure(seed: seed, failures: failures)
            #expect(delay >= floor && delay <= floor + floor / 5, "\(id) waited \(delay) ms")
        }
        if action == .retryAfter {
            #expect(expect.integer("wait_seconds") != nil, "\(id) has no wait")
        }
    }
}

@Test("T1-03 the backoff schedule matches backoff.json exactly with the seeded jitter")
func t1_03_backoff() throws {
    let document = try Vectors.document("backoff.json")
    let ladder = (document.get("ladder_seconds")?.items ?? []).compactMap(\.integerValue)
    #expect(ladder == Backoff.ladderSeconds, "the ladder is \(ladder)")
    let documentSeed = UInt64(document.integer("seed") ?? 0)
    for item in Vectors.objects(document, "cases") {
        let id = item.string("id") ?? ""
        let failures = Int(item.integer("failures") ?? 0)
        let seed = UInt64(item.integer("seed") ?? Int64(documentSeed))
        #expect(Backoff.baseSeconds(failures) == item.integer("base_seconds"), "\(id) has the wrong base")
        let delay = Backoff.delayForFailure(seed: seed, failures: failures)
        #expect(delay == item.integer("delay_ms"), "\(id) waited \(delay) ms, the vector says \(item.integer("delay_ms") ?? 0)")
    }
}

@Test("T1-04 every scenario produces exactly the expected sends and final outbox")
func t1_04_scenarios() throws {
    for scenario in Vectors.objects(try Vectors.document("scenarios.json"), "scenarios") {
        let problem = try checkScenario(scenario)
        #expect(problem == nil, "\(scenario.string("name") ?? ""): \(problem ?? "")")
    }
}

@Test("T1-05 a family that is not granted is never recorded, and a 403 empties it and stops it")
func t1_05_consent() throws {
    let defaults = SenderConfig()
    #expect(defaults.limit == 500, "the outbox holds \(defaults.limit)")
    #expect(defaults.rateLimits == SenderConfig.defaultRateLimits, "the rate limits are not the contract's")
    #expect(defaults.rateLimits["power.connected"] == 30)
    #expect(defaults.rateLimits["drive.started"] == 20)
    #expect(defaults.rateLimits["checkin.tapped"] == 60)
    #expect(defaults.rateLimits["sleep.ended"] == 10)
    #expect(defaults.rateLimits["meal.logged"] == 10)
    #expect(defaults.rateLimits["network.joined"] == 20)
    #expect(defaults.rateLimits["network.lost"] == 20)

    let clock = FakeClock(base)
    let healthOnly = rig(clock: clock, granted: ["signals.health"], features: ["signals.health"], seed: 1) { _ in
        SignalResponse(status: 200, body: accepted())
    }
    let ungranted = healthOnly.sender.record(try buildEvent("power.connected", idA, "2026-12-14T07:00:00+00:00"))
    #expect(!ungranted, "an event of a family with no grant was recorded")
    #expect(healthOnly.outbox.size() == 0, "the outbox took an event it should not have")
    #expect(healthOnly.counters.of("notRecordedNoGrant") == 1, "the drop was not counted")
    #expect(healthOnly.storage.load().isEmpty, "a refused event reached storage")

    var calls = 0
    let twoFamilies = rig(
        clock: clock,
        granted: ["signals.power", "signals.health"],
        features: ["signals.power", "signals.health"],
        seed: 2
    ) { _ in
        calls += 1
        return calls == 1
            ? SignalResponse(status: 403, body: .object([("detail", .string("grant withdrawn"))]))
            : SignalResponse(status: 200, body: accepted())
    }
    twoFamilies.sender.record(try buildEvent("power.connected", idA, "2026-12-14T07:00:00+00:00"))
    twoFamilies.sender.record(try buildEvent("power.disconnected", idB, "2026-12-14T07:01:00+00:00"))
    twoFamilies.sender.record(
        try buildEvent(
            "workout.ended", idC, "2026-12-14T07:02:00+00:00",
            data: [("activity", .string("run")), ("minutes", .number("31"))]
        )
    )
    let outcomes = twoFamilies.sender.pump()
    #expect(outcomes.count == 2, "the pump sent \(outcomes.count)")
    #expect(outcomes.first?.action == .deleteFamily)
    #expect(twoFamilies.counters.of("grantDropped") == 2, "the family's two queued events were not dropped together")
    #expect(twoFamilies.counters.of("accepted") == 1, "the other family's event was not sent afterwards")
    #expect(twoFamilies.outbox.size() == 0, "the outbox was left holding something")
    #expect(!twoFamilies.sender.record(try buildEvent("power.connected", idD, "2026-12-14T07:03:00+00:00")),
            "the family was recorded again after its grant was refused")
    #expect(twoFamilies.counters.of("notRecordedNoGrant") == 1)
}

private final class Holder {
    var sender: Sender?
}

@Test("T1-06 two sends never overlap, even when a new event arrives during a send")
func t1_06_noOverlap() throws {
    let clock = FakeClock(base)
    let holder = Holder()
    var inFlight = 0
    var mostInFlight = 0
    var calls = 0
    let http: HttpFunction = { _ in
        inFlight += 1
        mostInFlight = max(mostInFlight, inFlight)
        calls += 1
        if calls == 1 {
            _ = holder.sender?.record(try! buildEvent("power.disconnected", idB, "2026-12-14T07:01:00+00:00"))
            holder.sender?.onNewEvent()
            let nested = holder.sender?.pump() ?? []
            #expect(nested.isEmpty, "a pump inside a send sent something")
        }
        inFlight -= 1
        return SignalResponse(status: 200, body: accepted())
    }
    let parts = rig(clock: clock, granted: ["signals.power"], features: ["signals.power"], seed: 3, http: http)
    holder.sender = parts.sender
    parts.sender.record(try buildEvent("power.connected", idA, "2026-12-14T07:00:00+00:00"))
    let outcomes = parts.sender.pump()
    #expect(mostInFlight == 1, "\(mostInFlight) requests were in flight at once")
    #expect(calls == 2, "the event recorded during a send was not sent after it: \(calls) calls")
    #expect(outcomes.count == 2)
    #expect(parts.outbox.size() == 0, "the outbox was left holding something")
}

@Test("T1-07 check.py passes on the vectors and fails on a planted bad vector")
func t1_07_checker() throws {
    #expect(try Vectors.runCheck(Vectors.directory) == 0, "check.py did not pass on the vectors as they are")
    let copy = try Vectors.scratch("planted-vectors")
    for name in ["events.json", "responses.json", "backoff.json", "scenarios.json"] {
        try FileManager.default.copyItem(
            at: Vectors.directory.appendingPathComponent(name),
            to: copy.appendingPathComponent(name)
        )
    }
    let backoff = copy.appendingPathComponent("backoff.json")
    let text = try String(contentsOf: backoff, encoding: .utf8)
    guard let range = text.range(of: "\"delay_ms\": [0-9]+", options: .regularExpression) else {
        Issue.record("no delay_ms in the copy")
        return
    }
    let matched = String(text[range])
    let value = Int64(matched.replacingOccurrences(of: "\"delay_ms\": ", with: "")) ?? 0
    let wrong = text.replacingCharacters(in: range, with: "\"delay_ms\": \(value + 1)")
    try wrong.write(to: backoff, atomically: true, encoding: .utf8)
    #expect(try Vectors.runCheck(copy) == 1, "check.py did not notice a planted bad vector")
}

@Test("T1-08 both cores produce byte-identical JSON bodies, keys in a fixed order")
func t1_08_bytes() throws {
    let worked = try buildEvent(
        "workout.ended", "c0ffee00-1234-4abc-9def-0123456789ab", "2026-12-14T07:42:10+00:00",
        data: [("activity", .string("run")), ("minutes", .number("31"))]
    )
    let body = worked.bodyJSON()
    let expected = "{\"kind\":\"workout.ended\",\"event_id\":\"c0ffee00-1234-4abc-9def-0123456789ab\","
        + "\"occurred_at\":\"2026-12-14T07:42:10+00:00\",\"label\":null,\"data\":{\"activity\":\"run\",\"minutes\":31}}"
    #expect(body == expected, "the body is \(body)")
    var previous = -1
    for key in ["\"kind\"", "\"event_id\"", "\"occurred_at\"", "\"label\"", "\"data\""] {
        guard let found = body.range(of: key) else {
            Issue.record("the body has no \(key)")
            return
        }
        let position = body.distance(from: body.startIndex, to: found.lowerBound)
        #expect(position > previous, "the five keys are not in order")
        previous = position
    }
    #expect(body.range(of: "\"activity\"")!.lowerBound < body.range(of: "\"minutes\"")!.lowerBound,
            "the data keys are not in the table order")
    for item in Vectors.objects(try Vectors.document("events.json"), "cases") {
        guard item.get("expect")?.bool("build") == true else { continue }
        guard case let .accepted(event) = EventBuilder.build(item.get("body")) else {
            Issue.record("\(item.string("id") ?? "") did not build")
            continue
        }
        #expect(event.bodyJSON() == item.get("expect")?.string("json"),
                "\(item.string("id") ?? "") does not send the shared bytes")
    }
}
