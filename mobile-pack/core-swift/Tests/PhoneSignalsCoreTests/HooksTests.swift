import Foundation
import Testing

@testable import PhoneSignalsCore

/// The phone hooks, held against the same vectors the Kotlin core is held to.

private let sampleId = "5d6e7f80-9a1b-4c2d-9e3f-a4b5c6d7e8f9"
private let sampleAt = "2026-12-14T07:42:10+00:00"

private func isNull(_ value: JsonValue) -> Bool {
    if case .null = value { return true }
    return false
}

/// The mapper one hooks.json case names, called the way its platform would call it.
private func hookFor(_ item: JsonValue) throws -> HookEvent? {
    let inputs = try #require(item.get("inputs"))
    switch item.get("hook")?.stringValue {
    case "power":
        if let direction = inputs.get("shortcut")?.stringValue {
            return PowerMapper.fromShortcut(direction)
        }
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
    case "meal":
        return MealMapper().fromRecord(meal: inputs.get("meal")?.stringValue,
                                       kcalToday: inputs.get("kcal_today")?.integerValue.map { Int($0) },
                                       foodName: inputs.get("food_name")?.stringValue)
    case "focus":
        return FocusMapper().fromLabel(inputs.get("label")?.stringValue, state: inputs.get("state")?.stringValue)
    case "audio":
        return AudioMapper().fromLabel(inputs.get("label")?.stringValue,
                                        connected: inputs.get("connected")?.boolValue)
    case "network":
        let known = (inputs.get("known")?.entries ?? []).reduce(into: [String: String]()) { result, entry in
            if let value = entry.1.stringValue { result[entry.0] = value }
        }
        let mapper = NetworkMapper(known: known)
        let at = inputs.get("at")?.stringValue ?? ""
        switch inputs.get("action")?.stringValue {
        case "joined":
            return mapper.joined(identifier: inputs.get("identifier")?.stringValue, at: at).first
        case "lost":
            _ = mapper.lost(identifier: inputs.get("identifier")?.stringValue, at: at)
            return mapper.flush(at: inputs.get("flush_at")?.stringValue ?? at).first
        default:
            return nil
        }
    default:
        throw JsonError(message: "hooks.json names a hook this runner does not know")
    }
}

@Test("T3-01 every hook case in hooks.json maps to the contract's event, or to nothing")
func everyHookCaseMapsOrNothing() throws {
    let cases = Vectors.objects(try Vectors.document("hooks.json"), "cases")
    #expect(cases.count == 33)
    var mapped = 0
    var refused = 0
    for item in cases {
        let id = item.get("id")?.stringValue ?? "?"
        let got = try hookFor(item)
        let expect = item.get("expect")
        if expect == nil || isNull(expect!) {
            #expect(got == nil, "\(id) should map to nothing")
            refused += 1
            continue
        }
        let wanted = try #require(expect)
        let event = try #require(got, "\(id) maps to nothing")
        #expect(event.kind.wire == wanted.get("kind")?.stringValue, "\(id) kind")
        #expect(event.label == wanted.get("label")?.stringValue, "\(id) label")
        #expect(event.data.map { $0.0 } == event.kind.dataKeys, "\(id) data keys are not the contract's")
        let data = try #require(wanted.get("data"))
        for key in event.kind.dataKeys {
            let have = event.dataValue(key)
            let want = data.get(key)
            #expect(have != nil && want != nil && Json.write(have!) == Json.write(want!), "\(id) data.\(key)")
        }
        mapped += 1
    }
    #expect(mapped == 19)
    #expect(refused == 14)
}

@Test("T3-02 no hook records a family the user has not granted, and every hook records when it is granted")
func noHookRecordsAnUngrantedFamily() throws {
    var checked = 0
    for item in Vectors.objects(try Vectors.document("hooks.json"), "cases") {
        guard let hook = try hookFor(item) else { continue }
        let id = item.get("id")?.stringValue ?? "?"
        let clock = FakeClock(1_797_256_980_000)

        let dropped = Counters()
        let blind = Consent(granted: [], features: [])
        let blindOutbox = Outbox(storage: InMemoryOutboxStorage(), consent: blind, clock: clock, counters: dropped)
        #expect(Recorder(consent: blind, outbox: blindOutbox, counters: dropped)
            .record(hook, eventId: sampleId, occurredAt: sampleAt) == false, "\(id) recorded a family nothing granted")
        #expect(blindOutbox.size() == 0, "\(id) was recorded without its family")
        #expect(dropped.of("notRecordedNoGrant") == 1, "\(id) did not count the dropped family")
        #expect(dropped.of("recorded") == 0, "\(id) counted a record it did not make")

        let counters = Counters()
        let consent = Consent(granted: [hook.kind.family], features: [hook.kind.feature])
        let outbox = Outbox(storage: InMemoryOutboxStorage(), consent: consent, clock: clock, counters: counters)
        #expect(Recorder(consent: consent, outbox: outbox, counters: counters)
            .record(hook, eventId: sampleId, occurredAt: sampleAt), "\(id) was not recorded although its family is granted")
        #expect(outbox.size() == 1, "\(id) did not reach the outbox")
        checked += 1
    }
    #expect(checked == 19)
}

private func bodyJSON(_ hook: HookEvent, at: String? = nil) -> String {
    SignalEvent(kind: hook.kind, eventId: sampleId, occurredAt: at ?? hook.occurredAt ?? sampleAt,
                label: hook.label, data: hook.data).bodyJSON()
}

private func dataJSON(_ hook: HookEvent) -> String {
    Json.write(.object(hook.data))
}

@Test("T4-01 the three new kinds build and refuse exactly as the vectors say")
func newKindsBuildAndRefuseFromVectors() throws {
    let wanted: Set<String> = ["meal.logged", "network.joined", "network.lost"]
    var checked = 0
    for item in Vectors.objects(try Vectors.document("events.json"), "cases") {
        guard let body = item.get("body"), let kind = body.string("kind"), wanted.contains(kind) else { continue }
        checked += 1
        let id = item.get("id")?.stringValue ?? "?"
        let expect = try #require(item.get("expect"))
        switch EventBuilder.build(body) {
        case .accepted(let event):
            #expect(expect.bool("build") == true, "\(id)")
            #expect(event.bodyJSON() == expect.string("json"), "\(id)")
        case .refused(let field):
            #expect(expect.bool("build") == false, "\(id)")
            #expect(field == expect.string("refuse"), "\(id) refused \(field)")
        }
    }
    #expect(checked >= 18)
}

private func mappedEventMatches(_ actual: HookEvent, _ expected: JsonValue) -> Bool {
    guard let kind = expected.get("kind")?.stringValue, kind == actual.kind.wire else { return false }
    if actual.label != expected.get("label")?.stringValue { return false }
    if actual.occurredAt != expected.get("occurred_at")?.stringValue { return false }
    guard let data = expected.get("data") else { return false }
    return Json.write(.object(actual.data)) == Json.write(data)
}

@Test("T4-02 meal grouping rules from the shared mappers vectors")
func mealGrouping() throws {
    var checked = 0
    for item in Vectors.objects(try Vectors.document("mappers.json"), "meal_cases") {
        let id = item.get("id")?.stringValue ?? "?"
        let mapper = MealMapper()
        var produced: [HookEvent] = []
        for step in item.get("steps")?.items ?? [] {
            switch step.get("op")?.stringValue {
            case "record":
                var kcal: Double?
                if case let .number(text)? = step.get("kilocalories") { kcal = Double(text) }
                mapper.add(meal: step.get("meal")?.stringValue,
                           occurredAt: step.get("occurred_at")?.stringValue ?? "",
                           kilocalories: kcal,
                           foodName: step.get("food_name")?.stringValue)
            case "flush":
                produced.append(contentsOf: mapper.flush())
            default:
                Issue.record("\(id) has an unknown step")
            }
        }
        let expected = item.get("expect")?.items ?? []
        #expect(produced.count == expected.count, "\(id) produced \(produced.count), expected \(expected.count)")
        for index in expected.indices where index < produced.count {
            #expect(mappedEventMatches(produced[index], expected[index]),
                    "\(id) event \(index) was \(produced[index])")
        }
        checked += 1
    }
    #expect(checked >= 8)
}

@Test("T4-03 network flap rules from the shared mappers vectors")
func networkFlaps() throws {
    var checked = 0
    for item in Vectors.objects(try Vectors.document("mappers.json"), "network_cases") {
        let id = item.get("id")?.stringValue ?? "?"
        let known = (item.get("known")?.entries ?? []).reduce(into: [String: String]()) { result, entry in
            if let value = entry.1.stringValue { result[entry.0] = value }
        }
        let mapper = NetworkMapper(known: known)
        var produced: [HookEvent] = []
        var identifiers: [String] = []
        for step in item.get("steps")?.items ?? [] {
            switch step.get("op")?.stringValue {
            case "joined":
                if let identifier = step.get("identifier")?.stringValue { identifiers.append(identifier) }
                produced.append(contentsOf: mapper.joined(identifier: step.get("identifier")?.stringValue,
                                                          at: step.get("at")?.stringValue ?? ""))
            case "lost":
                if let identifier = step.get("identifier")?.stringValue { identifiers.append(identifier) }
                if let event = mapper.lost(identifier: step.get("identifier")?.stringValue,
                                           at: step.get("at")?.stringValue ?? "") {
                    produced.append(event)
                }
            case "flush":
                produced.append(contentsOf: mapper.flush(at: step.get("at")?.stringValue ?? ""))
            default:
                Issue.record("\(id) has an unknown step")
            }
        }
        let expected = item.get("expect")?.items ?? []
        #expect(produced.count == expected.count, "\(id) produced \(produced.count), expected \(expected.count)")
        for index in expected.indices where index < produced.count {
            #expect(mappedEventMatches(produced[index], expected[index]),
                    "\(id) event \(index) was \(produced[index])")
            let body = bodyJSON(produced[index], at: produced[index].occurredAt ?? sampleAt)
            for identifier in identifiers {
                #expect(!body.contains(identifier), "\(id) leaked identifier \(identifier)")
            }
        }
        checked += 1
    }
    #expect(checked >= 5)
}

@Test("T4-04 no food name and no network identifier can reach a body")
func noFoodNameOrNetworkIdentifierReachesBody() throws {
    let meal = try #require(MealMapper().fromRecord(meal: "lunch", kcalToday: 640, foodName: "Chicken salad"))
    let mealBody = bodyJSON(meal)
    #expect(!mealBody.contains("Chicken") && !mealBody.contains("salad") && !mealBody.contains("food"))

    let grouped = MealMapper()
    grouped.add(meal: "lunch", occurredAt: sampleAt, kilocalories: 640, foodName: "Chicken salad")
    let groupedEvent = grouped.flush()[0]
    #expect(!bodyJSON(groupedEvent).contains("Chicken"))

    var foodInputs = 0
    var networkInputs = 0
    for item in Vectors.objects(try Vectors.document("hooks.json"), "cases") {
        let inputs = try #require(item.get("inputs"))
        if inputs.has("food_name") { foodInputs += 1 }
        if inputs.has("ssid") || inputs.has("network_id") { networkInputs += 1 }
        guard let hook = try hookFor(item) else { continue }
        let body = bodyJSON(hook)
        if inputs.has("food_name") {
            #expect(!body.contains("Chicken") && !body.contains("Toast"))
        }
        if inputs.has("ssid") || inputs.has("network_id") {
            #expect(!body.contains("net-home") && !body.contains("net-office") && !body.contains("net-other"))
            #expect(!body.contains("ssid"))
        }
    }
    #expect(foodInputs >= 2)
    #expect(networkInputs >= 3)
}

@Test("T5-01 the focus and audio kinds build and refuse exactly as the vectors say")
func newFocusAndAudioKindsBuildAndRefuseFromVectors() throws {
    let wanted: Set<String> = ["focus.changed", "audio.connected", "audio.disconnected"]
    var checked = 0
    for item in Vectors.objects(try Vectors.document("events.json"), "cases") {
        guard let body = item.get("body"), let kind = body.string("kind"), wanted.contains(kind) else { continue }
        checked += 1
        let id = item.get("id")?.stringValue ?? "?"
        let expect = try #require(item.get("expect"))
        switch EventBuilder.build(body) {
        case .accepted(let event):
            #expect(expect.bool("build") == true, "\(id)")
            #expect(event.bodyJSON() == expect.string("json"), "\(id)")
        case .refused(let field):
            #expect(expect.bool("build") == false, "\(id)")
            #expect(field == expect.string("refuse"), "\(id) refused \(field)")
        }
    }
    #expect(checked >= 14)
}

private func knownMap(_ item: JsonValue) -> [String: String] {
    (item.get("known")?.entries ?? []).reduce(into: [String: String]()) { result, entry in
        if let value = entry.1.stringValue { result[entry.0] = value }
    }
}

private func checkFlapCase(_ id: String, _ produced: [HookEvent], _ expected: [JsonValue],
                           _ identifiers: [String]) {
    #expect(produced.count == expected.count, "\(id) produced \(produced.count), expected \(expected.count)")
    for index in expected.indices where index < produced.count {
        #expect(mappedEventMatches(produced[index], expected[index]),
                "\(id) event \(index) was \(produced[index])")
        let body = bodyJSON(produced[index], at: produced[index].occurredAt ?? sampleAt)
        for identifier in identifiers {
            #expect(!body.contains(identifier), "\(id) leaked \(identifier)")
        }
    }
}

@Test("T5-02 focus and audio mapper rules from the shared mappers vectors")
func focusAndAudioFlaps() throws {
    var focusChecked = 0
    for item in Vectors.objects(try Vectors.document("mappers.json"), "focus_cases") {
        let id = item.get("id")?.stringValue ?? "?"
        let mapper = FocusMapper(known: knownMap(item))
        var produced: [HookEvent] = []
        var identifiers: [String] = []
        for step in item.get("steps")?.items ?? [] {
            switch step.get("op")?.stringValue {
            case "changed":
                let identifier = step.get("identifier")?.stringValue
                if let identifier { identifiers.append(identifier) }
                produced.append(contentsOf: mapper.changed(identifier: identifier,
                                                            state: step.get("state")?.stringValue,
                                                            at: step.get("at")?.stringValue ?? ""))
            case "flush":
                produced.append(contentsOf: mapper.flush(at: step.get("at")?.stringValue ?? ""))
            default:
                Issue.record("\(id) has an unknown step")
            }
        }
        checkFlapCase(id, produced, item.get("expect")?.items ?? [], identifiers)
        focusChecked += 1
    }
    #expect(focusChecked >= 8)

    var audioChecked = 0
    for item in Vectors.objects(try Vectors.document("mappers.json"), "audio_cases") {
        let id = item.get("id")?.stringValue ?? "?"
        let mapper = AudioMapper(known: knownMap(item))
        var produced: [HookEvent] = []
        var identifiers: [String] = []
        for step in item.get("steps")?.items ?? [] {
            switch step.get("op")?.stringValue {
            case "connected":
                let identifier = step.get("identifier")?.stringValue
                if let identifier { identifiers.append(identifier) }
                produced.append(contentsOf: mapper.connected(identifier: identifier,
                                                              at: step.get("at")?.stringValue ?? ""))
            case "disconnected":
                let identifier = step.get("identifier")?.stringValue
                if let identifier { identifiers.append(identifier) }
                if let event = mapper.disconnected(identifier: identifier,
                                                   at: step.get("at")?.stringValue ?? "") {
                    produced.append(event)
                }
            case "flush":
                produced.append(contentsOf: mapper.flush(at: step.get("at")?.stringValue ?? ""))
            default:
                Issue.record("\(id) has an unknown step")
            }
        }
        checkFlapCase(id, produced, item.get("expect")?.items ?? [], identifiers)
        audioChecked += 1
    }
    #expect(audioChecked >= 7)
}

@Test("T5-03 no system mode name and no device identifier can reach a body")
func noModeNameOrDeviceIdentifierReachesBody() throws {
    let focus = FocusMapper(known: ["mode-deep-work": "work"])
    let on = try #require(focus.changed(identifier: "mode-deep-work", state: "on", at: sampleAt).first)
    let focusBody = bodyJSON(on, at: sampleAt)
    #expect(!focusBody.contains("mode-deep-work") && !focusBody.contains("deep"))

    let audio = AudioMapper(known: ["bt-gym": "gym-headphones"])
    let connected = try #require(audio.connected(identifier: "bt-gym", at: sampleAt).first)
    let audioBody = bodyJSON(connected, at: sampleAt)
    #expect(!audioBody.contains("bt-gym"))
    #expect(audioBody.contains("gym-headphones"))
    #expect(!audioBody.contains("address"))

    var modeInputs = 0
    var addressInputs = 0
    for item in Vectors.objects(try Vectors.document("hooks.json"), "cases") {
        let inputs = try #require(item.get("inputs"))
        if inputs.has("mode_name") { modeInputs += 1 }
        if inputs.has("address") { addressInputs += 1 }
        guard let hook = try hookFor(item) else { continue }
        let body = bodyJSON(hook)
        if inputs.has("mode_name") {
            #expect(!body.contains("mode-deep-work") && !body.contains("Deep Work"))
        }
        if inputs.has("address") {
            #expect(!body.contains("bt-gym") && !body.contains("AA:BB:CC:DD:EE:FF"))
        }
    }
    #expect(modeInputs >= 2)
    #expect(addressInputs >= 2)
}

@Test("T6-01 the travel kinds build and refuse exactly as the vectors say")
func newTravelKindsBuildAndRefuseFromVectors() throws {
    #expect(SignalKind.journeyStarted.family == "signals.travel")
    #expect(SignalKind.journeyEnded.family == "signals.travel")
    #expect(SignalKind.airplaneChanged.family == "signals.travel")
    #expect(!SignalKind.journeyStarted.labelRequired)
    #expect(SignalKind.airplaneChanged.dataKeys == ["state"])
    let wanted: Set<String> = ["journey.started", "journey.ended", "airplane.changed"]
    var checked = 0
    for item in Vectors.objects(try Vectors.document("events.json"), "cases") {
        guard let body = item.get("body"), let kind = body.string("kind"), wanted.contains(kind) else { continue }
        checked += 1
        let id = item.get("id")?.stringValue ?? "?"
        let expect = try #require(item.get("expect"))
        switch EventBuilder.build(body) {
        case .accepted(let event):
            #expect(expect.bool("build") == true, "\(id)")
            #expect(event.bodyJSON() == expect.string("json"), "\(id)")
        case .refused(let field):
            #expect(expect.bool("build") == false, "\(id)")
            #expect(field == expect.string("refuse"), "\(id) refused \(field)")
        }
    }
    #expect(checked >= 17)
}

@Test("T6-02 journey rules from the shared mappers vectors")
func journeyRules() throws {
    var checked = 0
    for item in Vectors.objects(try Vectors.document("mappers.json"), "journey_cases") {
        let id = item.get("id")?.stringValue ?? "?"
        let mapper = JourneyMapper()
        var produced: [HookEvent] = []
        var inputs: [String] = []
        for step in item.get("steps")?.items ?? [] {
            let at = step.get("at")?.stringValue ?? ""
            if let activity = step.get("activity")?.stringValue { inputs.append(activity) }
            if let confidence = step.get("confidence")?.stringValue { inputs.append(confidence) }
            switch step.get("op")?.stringValue {
            case "entered":
                produced.append(contentsOf: mapper.entered(at: at))
            case "exited":
                produced.append(contentsOf: mapper.exited(at: at))
            case "sample":
                produced.append(contentsOf: mapper.sample(activity: step.get("activity")?.stringValue,
                                                          confidence: step.get("confidence")?.stringValue,
                                                          at: at))
            case "flush":
                produced.append(contentsOf: mapper.flush(at: at))
            default:
                Issue.record("\(id) has an unknown step")
            }
        }
        checkFlapCase(id, produced, item.get("expect")?.items ?? [], inputs)
        checked += 1
    }
    #expect(checked >= 12)
}

@Test("T6-03 airplane mode hold rules from the shared mappers vectors")
func airplaneHold() throws {
    var checked = 0
    for item in Vectors.objects(try Vectors.document("mappers.json"), "airplane_cases") {
        let id = item.get("id")?.stringValue ?? "?"
        let mapper = AirplaneMapper()
        var produced: [HookEvent] = []
        for step in item.get("steps")?.items ?? [] {
            let at = step.get("at")?.stringValue ?? ""
            switch step.get("op")?.stringValue {
            case "changed":
                produced.append(contentsOf: mapper.changed(state: step.get("state")?.stringValue, at: at))
            case "flush":
                produced.append(contentsOf: mapper.flush(at: at))
            default:
                Issue.record("\(id) has an unknown step")
            }
        }
        checkFlapCase(id, produced, item.get("expect")?.items ?? [], [])
        checked += 1
    }
    #expect(checked >= 9)
}

@Test("T6-08 no kind of vehicle and no platform activity name can reach a body")
func noVehicleKindReachesBody() throws {
    let mapper = JourneyMapper()
    var produced: [HookEvent] = []
    produced.append(contentsOf: mapper.sample(activity: JourneyMapper.automotive, confidence: "high",
                                              at: "2026-12-14T09:00:00+00:00"))
    produced.append(contentsOf: mapper.exited(at: "2026-12-14T09:05:00+00:00"))
    produced.append(contentsOf: mapper.flush(at: "2026-12-14T09:08:00+00:00"))
    #expect(produced.count == 2)
    #expect(produced.first?.kind == .journeyStarted)
    #expect(produced.first?.label == nil)
    #expect(produced.first?.data.isEmpty == true)
    #expect(produced.last?.kind == .journeyEnded)
    #expect(produced.last?.data.count == 1)
    let words = ["automotive", "in_vehicle", "vehicle", "car", "bus", "train", "tram", "bicycle", "walking", "still"]
    for event in produced {
        let body = bodyJSON(event)
        for word in words {
            #expect(!body.contains(word), "the word \(word) reached \(body)")
        }
    }
    var activityInputs = 0
    for item in Vectors.objects(try Vectors.document("mappers.json"), "journey_cases") {
        for step in item.get("steps")?.items ?? [] {
            guard let activity = step.get("activity")?.stringValue else { continue }
            activityInputs += 1
            let replay = JourneyMapper()
            var bodies: [String] = []
            for inner in item.get("steps")?.items ?? [] {
                let at = inner.get("at")?.stringValue ?? ""
                let events: [HookEvent]
                switch inner.get("op")?.stringValue {
                case "entered":
                    events = replay.entered(at: at)
                case "exited":
                    events = replay.exited(at: at)
                case "sample":
                    events = replay.sample(activity: inner.get("activity")?.stringValue,
                                           confidence: inner.get("confidence")?.stringValue, at: at)
                case "flush":
                    events = replay.flush(at: at)
                default:
                    events = []
                }
                bodies.append(contentsOf: events.map { bodyJSON($0) })
            }
            for body in bodies {
                #expect(!body.contains(activity), "leaked \(activity)")
            }
        }
    }
    #expect(activityInputs >= 10)
}
