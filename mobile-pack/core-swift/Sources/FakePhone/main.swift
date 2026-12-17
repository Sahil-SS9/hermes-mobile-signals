// The fake phone, Swift side.
//
// It runs the real core — the hook mappers, the consent gate, the outbox and the sender — over real HTTP to a real
// Hermes (FoundationNetworking on Linux). Only three things are its own: where the outbox file lives, how the week is
// read, and the faults it injects on purpose. Every line it prints comes from the core's own decisions.

import Foundation
import PhoneSignalsCore

#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

/// The outbox on disk: the phone's own storage, written as the same bodies the sender puts on the wire.
final class FileOutbox: OutboxStorage {
    private let file: URL

    init(_ file: URL) { self.file = file }

    func load() -> [SignalEvent] {
        guard let text = try? String(contentsOf: file, encoding: .utf8),
              let parsed = try? Json.parse(text), let items = parsed.items else { return [] }
        var events: [SignalEvent] = []
        for item in items {
            if case let .accepted(event) = EventBuilder.build(item) { events.append(event) }
        }
        return events
    }

    func save(_ events: [SignalEvent]) {
        let body = JsonValue.array(events.map { $0.body() })
        try? Json.write(body).write(to: file, atomically: true, encoding: .utf8)
    }
}

/// What the URL loading thread sends back, in one box the compiler will let that thread write to.
final class Answer: @unchecked Sendable {
    var status = 0
    var text = ""
    var retryAfter: Int64?
}

final class ScriptedClock: Clock {
    var now: Int64
    init(_ now: Int64) { self.now = now }
    func nowMillis() -> Int64 { now }
}

private func hookFor(_ item: JsonValue) -> HookEvent? {
    guard let inputs = item.get("inputs") else { return nil }
    switch item.get("hook")?.stringValue {
    case "power":
        if let direction = inputs.get("shortcut")?.stringValue { return PowerMapper.fromShortcut(direction) }
        return PowerMapper.fromAction(inputs.get("action")?.stringValue ?? "", level: nil,
                                      plugged: inputs.get("plugged")?.stringValue)
    case "day.unlock":
        return DayMapper.fromUnlock(firstOfDay: inputs.get("first_of_day")?.boolValue == true)
    case "day.alarm":
        return DayMapper.fromAlarm(alarmStopped: inputs.get("alarm_stopped")?.boolValue == true)
    case "health":
        return HealthMapper.fromRecord(inputs.get("record_type")?.stringValue ?? "",
                                       minutes: inputs.get("minutes")?.integerValue.map { Int($0) },
                                       activity: inputs.get("activity")?.stringValue)
    case "drive":
        return DriveMapper.fromCarConnection(connected: inputs.get("car_connected")?.boolValue == true)
    case "tap.checkin":
        return TapMapper.fromTile(label: inputs.get("label")?.stringValue)
    case "tap.tag":
        return TapMapper.fromTag(label: inputs.get("label")?.stringValue)
    default:
        return nil
    }
}

private func option(_ args: [String], _ name: String, _ fallback: String = "") -> String {
    guard let index = args.firstIndex(of: "--\(name)"), index + 1 < args.count else { return fallback }
    return args[index + 1]
}

private func phaseEvents(_ week: JsonValue, _ phase: String) -> Set<String> {
    guard let phases = week.get("phases")?.items else { return [] }
    for entry in phases where entry.get("name")?.stringValue == phase {
        let ids = entry.get("events")?.items?.compactMap { $0.integerValue } ?? []
        return Set(ids.map { String(format: "e%02d", $0) })
    }
    return []
}

// MARK: - the run

let args = CommandLine.arguments
let weekURL = URL(fileURLWithPath: option(args, "week"))
let week = try Json.parse(String(contentsOf: weekURL, encoding: .utf8))
let start = Time.parseRfc3339(week.get("start")?.stringValue ?? "") ?? 0
let phase = option(args, "phase")
let outboxURL = URL(fileURLWithPath: option(args, "outbox"))
let device = option(args, "device", "phone")
let token = option(args, "token")
let session = option(args, "session")
let base = option(args, "url").hasSuffix("/") ? String(option(args, "url").dropLast()) : option(args, "url")
let offline = option(args, "offline", "false") == "true"
let dropAfterStore = option(args, "drop-after-store")
let bodiesPath = option(args, "bodies")

let granted = week.get("granted")?.items?.compactMap { $0.stringValue } ?? []
let features = week.get("features")?.items?.compactMap { $0.stringValue } ?? []
let consent = Consent(granted: granted, features: features)
let counters = Counters()
let clock = ScriptedClock(start + 7 * 86_400 * 1000)
let outbox = Outbox(storage: FileOutbox(outboxURL), consent: consent, clock: clock, counters: counters)

// The core's own no-network answer: a fault reaches it the way a dropped connection does, not as a thrown error.
let http: HttpFunction = { request in
    if offline { return SignalResponse(status: Answers.noNetwork) }
    guard let url = URL(string: base + request.path) else { return SignalResponse(status: Answers.noNetwork) }
    var urlRequest = URLRequest(url: url)
    urlRequest.httpMethod = request.method
    urlRequest.timeoutInterval = 10
    for (name, value) in request.headers { urlRequest.setValue(value, forHTTPHeaderField: name) }
    if !session.isEmpty { urlRequest.setValue(session, forHTTPHeaderField: "X-Hermes-Session-Token") }
    print("REQUEST \(request.method) \(request.path) headers=device-token")
    if !request.body.isEmpty { urlRequest.httpBody = Data(request.body.utf8) }
    if !bodiesPath.isEmpty, let handle = FileHandle(forWritingAtPath: bodiesPath) {
        handle.seekToEndOfFile()
        handle.write(Data((request.body + "\n").utf8))
        handle.closeFile()
    }
    let semaphore = DispatchSemaphore(value: 0)
    let answer = Answer()
    let task = URLSession.shared.dataTask(with: urlRequest) { data, response, _ in
        answer.status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if let data { answer.text = String(data: data, encoding: .utf8) ?? "" }
        if let http = response as? HTTPURLResponse, let value = http.value(forHTTPHeaderField: "Retry-After") {
            answer.retryAfter = Int64(value)
        }
        semaphore.signal()
    }
    task.resume()
    _ = semaphore.wait(timeout: .now() + 20)
    if !dropAfterStore.isEmpty && request.body.contains("\"event_id\":\"\(dropAfterStore)\"") {
        // The host stored it and the answer never arrived: the phone must retry, and the reply must be a duplicate.
        return SignalResponse(status: Answers.noNetwork)
    }
    let parsed = answer.text.isEmpty ? nil : try? Json.parse(answer.text)
    return SignalResponse(status: answer.status, body: parsed, retryAfterSeconds: answer.retryAfter)
}
let sender = Sender(outbox: outbox, consent: consent, http: http, clock: clock,
                    seed: UInt64(option(args, "seed", "20261214")) ?? 20_261_214, counters: counters,
                    deviceId: device, token: token)

print("PHASE \(phase) (host \(offline ? "off" : "on")) as \(device)")
let wanted = phaseEvents(week, phase)
var recorded = 0
var refusedByConsent = 0
func labelMap(_ week: JsonValue, _ key: String) -> [String: String] {
    (week.get(key)?.entries ?? []).reduce(into: [:]) { result, entry in
        if let value = entry.1.stringValue { result[entry.0] = value }
    }
}
let knownNetworks = labelMap(week, "known_networks")
let knownFocus = labelMap(week, "known_focus_modes")
let knownAudio = labelMap(week, "known_audio_devices")
let meals = MealMapper()
let networks = NetworkMapper(known: knownNetworks)
let focuses = FocusMapper(known: knownFocus)
let audios = AudioMapper(known: knownAudio)
var lostIds: [String: String] = [:]
var heldFocusIds: [String: String] = [:]
var heldAudioIds: [String: String] = [:]
let journeys = JourneyMapper()
let airplanes = AirplaneMapper()
var journeyStartId: String?
var journeyExitId: String?
var airplaneOnId: String?
let recorder = Recorder(consent: consent, outbox: outbox, counters: counters)
@MainActor func recordHook(_ hook: HookEvent, _ eventId: String, _ at: String, _ label: String) {
    let ok = recorder.record(hook, eventId: eventId, occurredAt: at)
    if ok {
        recorded += 1
        sender.onNewEvent()
    } else {
        refusedByConsent += 1
        print("DROPPED \(label) \(hook.kind.wire): the user has not shared \(hook.kind.family)")
    }
}
for item in week.get("events")?.items ?? [] {
    guard let id = item.get("id")?.stringValue, wanted.contains(id) else { continue }
    guard let offset = item.get("offset")?.integerValue else { continue }
    let occurred = start + offset * 1000
    // The week moves in real time as it is scripted, or a failure's backoff would never expire.
    if occurred >= clock.now { clock.now = occurred + 1000 }
    let at = Time.formatRfc3339(occurred)
    // A loss held for sixty seconds is sent at the first callback after it is due.
    for due in networks.flush(at: at) {
        let label = due.label ?? ""
        let lostId = lostIds.removeValue(forKey: label) ?? item.get("event_id")?.stringValue ?? ""
        recordHook(due, lostId, due.occurredAt ?? at, "lost-\(label)")
    }
    // The same for a focus mode turning off and an audio device disconnecting.
    for due in focuses.flush(at: at) {
        let label = due.label ?? ""
        let id = heldFocusIds.removeValue(forKey: label) ?? item.get("event_id")?.stringValue ?? ""
        recordHook(due, id, due.occurredAt ?? at, "focus-off-\(label)")
    }
    for due in audios.flush(at: at) {
        let label = due.label ?? ""
        let id = heldAudioIds.removeValue(forKey: label) ?? item.get("event_id")?.stringValue ?? ""
        recordHook(due, id, due.occurredAt ?? at, "audio-off-\(label)")
    }
    let entryId = item.get("event_id")?.stringValue ?? ""
    // A journey that has reached five minutes starts, and a stop of three minutes ends one; an airplane on held for
    // five minutes is sent.
    for due in journeys.flush(at: at) {
        let id: String
        if due.kind == .journeyEnded {
            id = journeyExitId ?? entryId
        } else {
            id = journeyStartId ?? entryId
        }
        recordHook(due, id, due.occurredAt ?? at, "journey-\(due.kind.wire)")
        if due.kind == .journeyEnded {
            journeyExitId = nil
            journeyStartId = nil
        }
    }
    for due in airplanes.flush(at: at) {
        let id = airplaneOnId ?? entryId
        recordHook(due, id, due.occurredAt ?? at, "airplane")
        airplaneOnId = nil
    }
    switch item.get("hook")?.stringValue {
    case "meal":
        guard let inputs = item.get("inputs") else { continue }
        var kcal: Double?
        if case let .number(text)? = inputs.get("kcal") { kcal = Double(text) }
        meals.add(meal: inputs.get("meal")?.stringValue, occurredAt: at, kilocalories: kcal,
                  foodName: inputs.get("food_name")?.stringValue)
        for hook in meals.flush() { recordHook(hook, entryId, hook.occurredAt ?? at, id) }
    case "network":
        guard let inputs = item.get("inputs") else { continue }
        let identifier = inputs.get("identifier")?.stringValue
        if inputs.get("connected")?.boolValue == true {
            for hook in networks.joined(identifier: identifier, at: at) {
                let id = hook.kind == .networkLost
                    ? (lostIds.removeValue(forKey: hook.label ?? "") ?? entryId)
                    : entryId
                recordHook(hook, id, hook.occurredAt ?? at, id)
            }
        } else {
            if let identifier, let label = knownNetworks[identifier] { lostIds[label] = entryId }
            _ = networks.lost(identifier: identifier, at: at)
        }
    case "focus":
        guard let inputs = item.get("inputs") else { continue }
        let identifier = inputs.get("identifier")?.stringValue
        let state = inputs.get("state")?.stringValue
        if state == "off", let identifier, let label = knownFocus[identifier] {
            heldFocusIds[label] = entryId
        }
        for hook in focuses.changed(identifier: identifier, state: state, at: at) {
            let isOff = hook.dataValue("state")?.stringValue == "off"
            let eventId = isOff ? (heldFocusIds.removeValue(forKey: hook.label ?? "") ?? entryId) : entryId
            recordHook(hook, eventId, hook.occurredAt ?? at, id)
        }
    case "audio":
        guard let inputs = item.get("inputs") else { continue }
        let identifier = inputs.get("identifier")?.stringValue
        if inputs.get("connected")?.boolValue == true {
            for hook in audios.connected(identifier: identifier, at: at) {
                let eventId = hook.kind == .audioDisconnected
                    ? (heldAudioIds.removeValue(forKey: hook.label ?? "") ?? entryId)
                    : entryId
                recordHook(hook, eventId, hook.occurredAt ?? at, id)
            }
        } else {
            if let identifier, let label = knownAudio[identifier] { heldAudioIds[label] = entryId }
            _ = audios.disconnected(identifier: identifier, at: at)
        }
    case "journey":
        guard let inputs = item.get("inputs") else { continue }
        let activity = inputs.get("activity")?.stringValue
        let produced: [HookEvent]
        if activity == "in_vehicle" {
            journeyStartId = entryId
            produced = journeys.entered(at: at)
        } else {
            journeyExitId = entryId
            produced = journeys.exited(at: at)
        }
        for hook in produced {
            let hookId: String
            if hook.kind == .journeyEnded {
                hookId = journeyExitId ?? entryId
            } else {
                hookId = journeyStartId ?? entryId
            }
            recordHook(hook, hookId, hook.occurredAt ?? at, id)
            if hook.kind == .journeyEnded {
                journeyExitId = nil
                journeyStartId = nil
            }
        }
    case "airplane":
        guard let inputs = item.get("inputs") else { continue }
        let state = inputs.get("state")?.stringValue
        if state == "on" { airplaneOnId = entryId }
        for hook in airplanes.changed(state: state, at: at) {
            let isOn = hook.dataValue("state")?.stringValue == "on"
            let hookId = isOn ? (airplaneOnId ?? entryId) : entryId
            recordHook(hook, hookId, hook.occurredAt ?? at, id)
            if isOn { airplaneOnId = nil }
        }
    default:
        guard let hook = hookFor(item) else { continue }
        recordHook(hook, entryId, at, id)
    }
}
for item in week.get("place_events")?.items ?? [] {
    guard let wire = item.get("kind")?.stringValue, let kind = SignalKind(rawValue: wire),
          let offset = item.get("offset")?.integerValue else { continue }
    if let named = item.get("phase")?.stringValue, named != phase { continue }
    let hook = HookEvent(kind: kind, label: item.get("label")?.stringValue)
    let at = Time.formatRfc3339(start + offset * 1000)
    if !recorder.record(hook, eventId: item.get("event_id")?.stringValue ?? "", occurredAt: at) {
        refusedByConsent += 1
        print("DROPPED \(item.get("id")?.stringValue ?? "?") \(kind.wire): the user has not shared \(kind.family)")
    }
}

var sent = 0
var duplicates = 0
var refused403 = 0
for outcome in sender.pump() {
    print("SEND \(outcome.eventId) status=\(outcome.status) action=\(outcome.action.rawValue)")
    switch outcome.action {
    case .delete: sent += 1
    case .deleteDuplicate: sent += 1; duplicates += 1
    case .deleteFamily: refused403 += 1
    default: break
    }
}
let counts = counters.snapshot()
print("COUNTERS recorded=\(recorded) dropped_no_grant=\(counts["notRecordedNoGrant"] ?? 0) "
    + "accepted=\(counts["accepted"] ?? 0) duplicate=\(counts["duplicate"] ?? 0) "
    + "family_refused=\(counts["pairingRefused"] ?? 0) outbox_left=\(outbox.size()) "
    + "sent=\(sent) duplicates_seen=\(duplicates) refused403=\(refused403) refused_by_consent=\(refusedByConsent)")
