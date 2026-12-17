package ai.nousresearch.hermes.mobile.signals

import java.io.File
import java.nio.file.Files
import kotlin.system.exitProcess

/**
 * The dependency-free test runner for the Kotlin core. Each test names the claim it holds; the vectors it reads are the ones the Swift core is held to as well.
 */

private class Case(val id: String, val name: String, val block: () -> Unit)

private val CASES = ArrayList<Case>()

private fun test(id: String, name: String, block: () -> Unit) {
    CASES.add(Case(id, name, block))
}

class FakeClock(var now: Long) : Clock {
    override fun nowMillis(): Long = now
}

object Vectors {
    val dir: File = System.getenv("PHONE_SIGNALS_VECTORS")?.let { File(it) } ?: File("../vectors")

    fun document(name: String): JsonValue.Obj {
        val file = File(dir, name)
        require(file.isFile) { "no vector file at ${file.absolutePath}" }
        return Json.parse(file.readText()) as JsonValue.Obj
    }

    fun items(document: JsonValue.Obj, key: String): List<JsonValue.Obj> =
        (document.get(key) as JsonValue.Arr).items.map { it as JsonValue.Obj }

    fun strings(document: JsonValue.Obj, key: String): List<String> =
        (document.get(key) as JsonValue.Arr).items.map { (it as JsonValue.Str).value }
}

private fun accepted(): JsonValue.Obj = obj("status" to stringOf("accepted"))

private fun event(
    kind: String,
    eventId: String,
    occurredAt: String,
    label: String? = null,
    data: JsonValue.Obj = obj(),
): SignalEvent {
    val built = EventBuilder.build(
        obj(
            "kind" to stringOf(kind),
            "event_id" to stringOf(eventId),
            "occurred_at" to stringOf(occurredAt),
            "label" to (label?.let { stringOf(it) } ?: JsonValue.Null),
            "data" to data,
        ),
    )
    return (built as? BuildResult.Accepted)?.event ?: error("could not build $kind: ${(built as BuildResult.Refused).field}")
}

private val BASE = Time.parseRfc3339("2026-12-14T07:30:00+00:00")!!

private const val ID_A = "b3f1c2d4-6a1e-4c0f-9d2b-71f5a0c3e8d1"
private const val ID_B = "7c9e6679-7425-40de-944b-e07fc1f90ae7"

private fun rig(
    clock: FakeClock,
    granted: List<String>,
    features: List<String>,
    seed: ULong,
    config: SenderConfig = SenderConfig(),
    http: HttpFunction,
): Pair<Sender, Triple<Outbox, Counters, InMemoryOutboxStorage>> {
    val consent = Consent(granted, features)
    val counters = Counters()
    val storage = InMemoryOutboxStorage()
    val outbox = Outbox(storage, consent, clock, counters, config)
    val sender = Sender(outbox, consent, http, clock, seed, counters)
    return sender to Triple(outbox, counters, storage)
}

private fun checkScenario(scenario: JsonValue.Obj): String? {
    val seed = scenario.integer("seed") ?: return "no seed"
    val start = Time.parseRfc3339(scenario.string("start") ?: "") ?: return "no start time"
    val clock = FakeClock(start)
    val consent = Consent(Vectors.strings(scenario, "granted"), Vectors.strings(scenario, "features"))
    val counters = Counters()
    val given = scenario.get("config") as? JsonValue.Obj
    val config = if (given == null) {
        SenderConfig()
    } else {
        val limits = LinkedHashMap(SenderConfig.DEFAULT_RATE_LIMITS)
        (given.get("rate_limits") as? JsonValue.Obj)?.entries?.forEach { limits[it.first] = (it.second as JsonValue.Num).integerOrNull()?.toInt() ?: 10 }
        SenderConfig(given.integer("outbox_limit")?.toInt() ?: SenderConfig.OUTBOX_LIMIT, limits)
    }
    val storage = InMemoryOutboxStorage()
    val outbox = Outbox(storage, consent, clock, counters, config)
    val answers = ArrayDeque<SignalResponse>()
    val sent = ArrayList<SendOutcome>()
    val http = HttpFunction { _ -> if (answers.isEmpty()) SignalResponse(200, accepted()) else answers.removeFirst() }
    val sender = Sender(outbox, consent, http, clock, seed.toULong(), counters)
    for (step in Vectors.items(scenario, "steps")) {
        val at = Time.parseRfc3339(step.string("at") ?: "") ?: return "a step with no time"
        clock.now = at
        when (step.string("do")) {
            "record" -> {
                val built = EventBuilder.build(step.get("event"))
                if (built is BuildResult.Refused) return "a step records a body the contract refuses (${built.field})"
                sender.record((built as BuildResult.Accepted).event)
            }
            "online" -> sender.setOnline(true)
            "offline" -> sender.setOnline(false)
            "foreground" -> sender.onForeground()
            "place_confirmed" -> sender.onPlaceConfirmed()
            "resume_after_pairing" -> sender.resumeAfterPairing()
            "answer" -> answers.addLast(
                SignalResponse(step.integer("status")?.toInt() ?: 200, step.get("body"), step.integer("retry_after")),
            )
            "pump" -> sent.addAll(sender.pump())
            else -> return "a step that does something unknown: ${step.string("do")}"
        }
    }
    val expected = scenario.get("expect") as JsonValue.Obj
    val requests = JsonValue.Arr(
        sent.map {
            obj(
                "event_id" to stringOf(it.eventId),
                "at" to stringOf(Time.formatRfc3339(it.atMillis)),
                "status" to numOf(it.status.toLong()),
                "action" to stringOf(it.action.wire),
            )
        },
    )
    if (Json.write(requests) != Json.write(expected.get("requests")!!)) {
        return "requests ${Json.write(requests)} != ${Json.write(expected.get("requests")!!)}"
    }
    val outboxIds = JsonValue.Arr(outbox.events().map { stringOf(it.event.eventId) })
    if (Json.write(outboxIds) != Json.write(expected.get("outbox")!!)) {
        return "outbox ${Json.write(outboxIds)} != ${Json.write(expected.get("outbox")!!)}"
    }
    if (Json.write(counters.asJson()) != Json.write(expected.get("counters")!!)) {
        return "counters ${Json.write(counters.asJson())} != ${Json.write(expected.get("counters")!!)}"
    }
    if (sender.nextAttemptMillis != expected.integer("next_attempt_at_ms")) {
        return "next attempt ${sender.nextAttemptMillis} != ${expected.integer("next_attempt_at_ms")}"
    }
    if (sender.paused != (expected.bool("paused") ?: false)) {
        return "paused ${sender.paused} != ${expected.bool("paused")}"
    }
    return null
}

private fun runCheck(dir: File): Int {
    val process = ProcessBuilder("python3", File(Vectors.dir, "check.py").absolutePath, dir.absolutePath)
        .redirectErrorStream(true)
        .start()
    val output = process.inputStream.bufferedReader().readText()
    val code = process.waitFor()
    if (code != 0) println("      check.py on ${dir.name}: ${output.lines().firstOrNull()}")
    return code
}

/** The mapper one hooks.json case names, called the way its platform would call it. */
private fun hookFor(case: JsonValue.Obj): HookEvent? {
    val inputs = case.get("inputs") as JsonValue.Obj
    return when (case.string("hook")) {
        "power" -> if (inputs.has("shortcut")) {
            PowerMapper.fromShortcut(inputs.string("shortcut") ?: "")
        } else {
            PowerMapper.fromAction(inputs.string("action") ?: "", null, inputs.string("plugged"))
        }
        "day.unlock" -> DayMapper.fromUnlock(inputs.bool("first_of_day") == true)
        "day.alarm" -> DayMapper.fromAlarm(inputs.bool("alarm_stopped") == true)
        "health" -> HealthMapper.fromRecord(
            inputs.string("record_type") ?: "",
            inputs.integer("minutes")?.toInt(),
            inputs.string("activity"),
        )
        "drive" -> DriveMapper.fromCarConnection(inputs.bool("car_connected") == true)
        "tap.checkin" -> TapMapper.fromTile(inputs.string("label"))
        "tap.tag" -> TapMapper.fromTag(inputs.string("label"))
        "meal" -> MealMapper().fromRecord(
            inputs.string("meal"),
            inputs.integer("kcal_today")?.toInt(),
            inputs.string("food_name"),
        )
        "focus" -> FocusMapper().fromLabel(inputs.string("label"), inputs.string("state"))
        "audio" -> AudioMapper().fromLabel(inputs.string("label"), inputs.bool("connected"))
        "network" -> {
            val knownObj = inputs.get("known") as? JsonValue.Obj
            val known = knownObj?.entries?.associate { entry ->
                entry.first to ((entry.second as JsonValue.Str).value)
            } ?: emptyMap()
            val mapper = NetworkMapper(known)
            val at = inputs.string("at") ?: ""
            when (inputs.string("action")) {
                "joined" -> mapper.joined(inputs.string("identifier"), at).firstOrNull()
                "lost" -> {
                    mapper.lost(inputs.string("identifier"), at)
                    mapper.flush(inputs.string("flush_at") ?: at).firstOrNull()
                }
                else -> null
            }
        }
        else -> error("hooks.json names a hook this runner does not know: ${case.string("hook")}")
    }
}

private const val SAMPLE_ID = "5d6e7f80-9a1b-4c2d-9e3f-a4b5c6d7e8f9"
private const val SAMPLE_AT = "2026-12-14T07:42:10+00:00"

private fun register() {
    test("T1-01", "every case in events.json builds or is refused with the expected field") {
        val document = Vectors.document("events.json")
        val kinds = document.get("kinds") as JsonValue.Obj
        val mine = SignalKind.entries.associate { it.wire to it.dataKeys }
        require(kinds.keys().sorted() == mine.keys.sorted()) { "the vector's kinds are not this core's kinds" }
        for (entry in kinds.entries) {
            val listed = (entry.second as JsonValue.Arr).items.map { (it as JsonValue.Str).value }
            require(listed == mine[entry.first]) { "${entry.first} carries $listed, this core has ${mine[entry.first]}" }
        }
        for (case in Vectors.items(document, "cases")) {
            val id = case.string("id")
            val expect = case.get("expect") as JsonValue.Obj
            when (val result = EventBuilder.build(case.get("body"))) {
                is BuildResult.Accepted -> {
                    require(expect.bool("build") == true) { "$id built, but the vector says it is refused" }
                    require(result.event.bodyJson() == expect.string("json")) {
                        "$id built ${result.event.bodyJson()}, the vector says ${expect.string("json")}"
                    }
                }
                is BuildResult.Refused -> {
                    require(expect.bool("build") == false) { "$id refused with ${result.field}, the vector says it builds" }
                    require(result.field == expect.string("refuse")) {
                        "$id refused ${result.field}, the vector expects ${expect.string("refuse")}"
                    }
                }
            }
        }
    }

    test("T1-02", "every answer in responses.json gives the expected outbox action") {
        val document = Vectors.document("responses.json")
        val seed = (document.integer("seed") ?: 0L).toULong()
        for (case in Vectors.items(document, "cases")) {
            val id = case.string("id")
            val kind = SignalKind.fromWire(case.string("kind") ?: "") ?: error("$id names no kind")
            val expect = case.get("expect") as JsonValue.Obj
            val action = Answers.decide(
                (case.integer("status") ?: 0L).toInt(),
                case.get("body"),
                case.integer("retry_after"),
                kind,
            )
            require(action.wire == expect.string("action")) {
                "$id answered ${action.wire}, the vector expects ${expect.string("action")}"
            }
            if (action == Action.RETRY_BACKOFF) {
                val failures = (expect.integer("failure") ?: 0L).toInt()
                val base = Backoff.baseSeconds(failures) * 1000
                val delay = Backoff.delayForFailure(seed, failures)
                require(delay in base..(base + base / 5)) { "$id waited $delay ms, which is not within a fifth of $base" }
            }
            if (action == Action.RETRY_AFTER) require(expect.integer("wait_seconds") != null) { "$id has no wait" }
        }
    }

    test("T1-03", "the backoff schedule matches backoff.json exactly with the seeded jitter") {
        val document = Vectors.document("backoff.json")
        val ladder = (document.get("ladder_seconds") as JsonValue.Arr).items.map { (it as JsonValue.Num).integerOrNull() }
        require(ladder == Backoff.LADDER_SECONDS) { "the ladder is $ladder, this core has ${Backoff.LADDER_SECONDS}" }
        val documentSeed = document.integer("seed") ?: 0L
        for (case in Vectors.items(document, "cases")) {
            val id = case.string("id")
            val failures = (case.integer("failures") ?: 0L).toInt()
            val seed = (case.integer("seed") ?: documentSeed).toULong()
            require(Backoff.baseSeconds(failures) == case.integer("base_seconds")) { "$id has the wrong base" }
            val delay = Backoff.delayForFailure(seed, failures)
            require(delay == case.integer("delay_ms")) { "$id waited $delay ms, the vector says ${case.integer("delay_ms")}" }
        }
    }

    test("T1-04", "every scenario produces exactly the expected sends and final outbox") {
        for (scenario in Vectors.items(Vectors.document("scenarios.json"), "scenarios")) {
            val problem = checkScenario(scenario)
            require(problem == null) { "${scenario.string("name")}: $problem" }
        }
    }

    test("T1-05", "a family that is not granted is never recorded, and a 403 empties it and stops it") {
        val defaults = SenderConfig()
        require(defaults.outboxLimit == 500) { "the outbox holds ${defaults.outboxLimit}" }
        require(defaults.rateLimits == SenderConfig.DEFAULT_RATE_LIMITS) { "the rate limits are not the contract's" }
        require(defaults.rateLimits["power.connected"] == 30)
        require(defaults.rateLimits["drive.started"] == 20)
        require(defaults.rateLimits["checkin.tapped"] == 60)
        require(defaults.rateLimits["sleep.ended"] == 10)
        require(defaults.rateLimits["meal.logged"] == 10)
        require(defaults.rateLimits["network.joined"] == 20)
        require(defaults.rateLimits["network.lost"] == 20)

        val clock = FakeClock(BASE)
        val healthOnly = rig(clock, listOf("signals.health"), listOf("signals.health"), 1uL) {
            SignalResponse(200, accepted())
        }
        val unGranted = healthOnly.first.record(event("power.connected", ID_A, "2026-12-14T07:00:00+00:00"))
        require(!unGranted) { "an event of a family with no grant was recorded" }
        require(healthOnly.second.first.size() == 0) { "the outbox took an event it should not have" }
        require(healthOnly.second.second.of("notRecordedNoGrant") == 1) { "the drop was not counted" }
        require(healthOnly.second.third.load().isEmpty()) { "a refused event reached storage" }

        var calls = 0
        val twoFamilies = rig(clock, listOf("signals.power", "signals.health"), listOf("signals.power", "signals.health"), 2uL) {
            calls += 1
            if (calls == 1) {
                SignalResponse(403, obj("detail" to stringOf("grant withdrawn")))
            } else {
                SignalResponse(200, accepted())
            }
        }
        val (sender, parts) = twoFamilies
        val (outbox, counters) = parts
        sender.record(event("power.connected", ID_A, "2026-12-14T07:00:00+00:00"))
        sender.record(event("power.disconnected", ID_B, "2026-12-14T07:01:00+00:00"))
        sender.record(
            event("workout.ended", "11111111-1111-4111-8111-111111111111", "2026-12-14T07:02:00+00:00",
                data = obj("activity" to stringOf("run"), "minutes" to numOf(31))),
        )
        val outcomes = sender.pump()
        require(outcomes.size == 2) { "the pump should have sent the refused family and then the other, not ${outcomes.size}" }
        require(outcomes.first().action == Action.DELETE_FAMILY)
        require(counters.of("grantDropped") == 2) { "the family's two queued events were not dropped together" }
        require(counters.of("accepted") == 1) { "the other family's event was not sent afterwards" }
        require(outbox.size() == 0) { "the outbox was left holding something" }
        require(!sender.record(event("power.connected", "22222222-2222-4222-9222-222222222222", "2026-12-14T07:03:00+00:00"))) {
            "the family was recorded again after its grant was refused"
        }
        require(counters.of("notRecordedNoGrant") == 1)
    }

    test("T1-06", "two sends never overlap, even when a new event arrives during a send") {
        val clock = FakeClock(BASE)
        var inFlight = 0
        var mostInFlight = 0
        var calls = 0
        lateinit var sender: Sender
        val http = HttpFunction {
            inFlight += 1
            mostInFlight = maxOf(mostInFlight, inFlight)
            calls += 1
            if (calls == 1) {
                sender.record(event("power.disconnected", ID_B, "2026-12-14T07:01:00+00:00"))
                sender.onNewEvent()
                val nested = sender.pump()
                require(nested.isEmpty()) { "a pump inside a send sent something" }
            }
            inFlight -= 1
            SignalResponse(200, accepted())
        }
        val parts = rig(clock, listOf("signals.power"), listOf("signals.power"), 3uL, http = http)
        sender = parts.first
        sender.record(event("power.connected", ID_A, "2026-12-14T07:00:00+00:00"))
        val outcomes = sender.pump()
        require(mostInFlight == 1) { "$mostInFlight requests were in flight at once" }
        require(calls == 2) { "the event recorded during a send was not sent after it: $calls calls" }
        require(outcomes.size == 2)
        require(parts.second.first.size() == 0) { "the outbox was left holding something" }
    }

    test("T1-07", "check.py passes on the vectors and fails on a planted bad vector") {
        require(runCheck(Vectors.dir) == 0) { "check.py did not pass on the vectors as they are" }
        val copy = Files.createTempDirectory("planted-vectors").toFile()
        for (name in listOf("events.json", "responses.json", "backoff.json", "scenarios.json")) {
            File(Vectors.dir, name).copyTo(File(copy, name), overwrite = true)
        }
        val backoff = File(copy, "backoff.json")
        val text = backoff.readText()
        val match = Regex("\"delay_ms\": (\\d+)").find(text) ?: error("no delay_ms in the copy")
        val wrong = match.groupValues[1].toLong() + 1
        backoff.writeText(text.replaceRange(match.range, "\"delay_ms\": $wrong"))
        require(runCheck(copy) == 1) { "check.py did not notice a planted bad vector" }
    }

    test("T1-08", "both cores produce byte-identical JSON bodies, keys in a fixed order") {
        val worked = event(
            "workout.ended", "c0ffee00-1234-4abc-9def-0123456789ab", "2026-12-14T07:42:10+00:00",
            data = obj("activity" to stringOf("run"), "minutes" to numOf(31)),
        )
        val body = worked.bodyJson()
        val expected = "{\"kind\":\"workout.ended\",\"event_id\":\"c0ffee00-1234-4abc-9def-0123456789ab\"," +
            "\"occurred_at\":\"2026-12-14T07:42:10+00:00\",\"label\":null,\"data\":{\"activity\":\"run\",\"minutes\":31}}"
        require(body == expected) { "the body is $body" }
        val order = listOf("\"kind\"", "\"event_id\"", "\"occurred_at\"", "\"label\"", "\"data\"")
        val positions = order.map { body.indexOf(it) }
        require(positions == positions.sorted() && positions.all { it >= 0 }) { "the five keys are not in order" }
        require(body.indexOf("\"activity\"") < body.indexOf("\"minutes\"")) { "the data keys are not in the table order" }
        for (case in Vectors.items(Vectors.document("events.json"), "cases")) {
            if (case.get("expect")?.let { (it as JsonValue.Obj).bool("build") } != true) continue
            val built = EventBuilder.build(case.get("body"))
            require(built is BuildResult.Accepted)
            val golden = (case.get("expect") as JsonValue.Obj).string("json")
            require(built.event.bodyJson() == golden) {
                "${case.string("id")} does not send the shared bytes"
            }
        }
    }

    test("T3-01", "every hook case in hooks.json maps to the contract's event, or to nothing") {
        var mapped = 0
        var refused = 0
        for (case in Vectors.items(Vectors.document("hooks.json"), "cases")) {
            val id = case.string("id")
            val got = hookFor(case)
            val expect = case.get("expect")
            if (expect is JsonValue.Null) {
                require(got == null) { "$id should map to nothing, but mapped to $got" }
                refused += 1
                continue
            }
            require(got != null) { "$id maps to nothing" }
            expect as JsonValue.Obj
            require(got.kind.wire == expect.string("kind")) {
                "$id mapped to ${got.kind.wire}, not ${expect.string("kind")}"
            }
            require(got.label == expect.string("label")) { "$id labelled ${got.label}, not ${expect.string("label")}" }
            require(got.data.map { it.first } == got.kind.dataKeys) { "$id data keys are not the contract's" }
            val want = expect.get("data") as JsonValue.Obj
            for (key in got.kind.dataKeys) {
                val have = got.data.firstOrNull { it.first == key }?.second
                val expectedValue = want.get(key)
                require(expectedValue != null && have != null && Json.write(have) == Json.write(expectedValue)) {
                    "$id data.$key is ${have?.let { Json.write(it) }}, not ${expectedValue?.let { Json.write(it) }}"
                }
            }
            require(want.keys().size == got.kind.dataKeys.size) { "$id expects keys its kind does not carry" }
            mapped += 1
        }
        require(mapped == 19) { "expected 19 mapping cases, ran $mapped" }
        require(refused == 14) { "expected 14 cases that map to nothing, ran $refused" }
    }

    test("T3-02", "no hook records a family the user has not granted, and every hook records when it is granted") {
        var checked = 0
        for (case in Vectors.items(Vectors.document("hooks.json"), "cases")) {
            val hook = hookFor(case) ?: continue
            val id = case.string("id")
            val clock = FakeClock(1797256980000L)
            val nothing = Counters()
            val blind = Consent(emptyList(), emptyList())
            val blindOutbox = Outbox(InMemoryOutboxStorage(), blind, clock, nothing)
            require(!Recorder(blind, blindOutbox, nothing).record(hook, SAMPLE_ID, SAMPLE_AT)) {
                "$id recorded a family nothing granted"
            }
            require(blindOutbox.size() == 0) { "$id was recorded without its family" }
            require(nothing.of("notRecordedNoGrant") == 1) { "$id did not count the dropped family" }
            require(nothing.of("recorded") == 0) { "$id counted a record it did not make" }

            val counters = Counters()
            val consent = Consent(listOf(hook.kind.family), listOf(hook.kind.feature))
            val outbox = Outbox(InMemoryOutboxStorage(), consent, clock, counters)
            require(Recorder(consent, outbox, counters).record(hook, SAMPLE_ID, SAMPLE_AT)) {
                "$id was not recorded although its family is granted"
            }
            require(outbox.size() == 1) { "$id did not reach the outbox" }
            checked += 1
        }
        require(checked == 19) { "expected 19 recording hooks, ran $checked" }
    }

    test("T4-01", "the three new kinds build and refuse exactly as the vectors say") {
        val wanted = setOf("meal.logged", "network.joined", "network.lost")
        var checked = 0
        for (case in Vectors.items(Vectors.document("events.json"), "cases")) {
            val body = case.get("body")
            val kind = (body as? JsonValue.Obj)?.string("kind") ?: continue
            if (kind !in wanted) continue
            checked += 1
            val id = case.string("id")
            val expect = case.get("expect") as JsonValue.Obj
            when (val result = EventBuilder.build(body)) {
                is BuildResult.Accepted -> {
                    require(expect.bool("build") == true) { "$id built, the vector says refused" }
                    require(result.event.bodyJson() == expect.string("json")) {
                        "$id built ${result.event.bodyJson()}, expected ${expect.string("json")}"
                    }
                }
                is BuildResult.Refused -> {
                    require(expect.bool("build") == false) { "$id refused ${result.field}, vector says builds" }
                    require(result.field == expect.string("refuse")) {
                        "$id refused ${result.field}, expected ${expect.string("refuse")}"
                    }
                }
            }
        }
        require(checked >= 18) { "expected at least 18 new-kind vector cases, ran $checked" }
    }

    fun mappedEventMatches(actual: HookEvent, expected: JsonValue): Boolean {
        val objectExpected = expected as? JsonValue.Obj ?: return false
        if (actual.kind.wire != objectExpected.string("kind")) return false
        val label = (objectExpected.get("label") as? JsonValue.Str)?.value
        if (actual.label != label) return false
        if (actual.occurredAt != objectExpected.string("occurred_at")) return false
        val data = objectExpected.get("data") ?: return false
        return Json.write(JsonValue.Obj(actual.data)) == Json.write(data)
    }

    test("T4-02", "meal grouping rules from the shared mappers vectors") {
        var checked = 0
        for (case in Vectors.items(Vectors.document("mappers.json"), "meal_cases")) {
            val id = case.string("id")
            val mapper = MealMapper()
            val produced = ArrayList<HookEvent>()
            for (step in Vectors.items(case, "steps")) {
                when (step.string("op")) {
                    "record" -> {
                        val kcal = (step.get("kilocalories") as? JsonValue.Num)?.text?.toDoubleOrNull()
                        mapper.add(step.string("meal"), step.string("occurred_at")!!, kcal, step.string("food_name"))
                    }
                    "flush" -> produced.addAll(mapper.flush())
                    else -> error("$id has an unknown step")
                }
            }
            val expected = Vectors.items(case, "expect")
            require(produced.size == expected.size) { "$id produced ${produced.size} events, expected ${expected.size}" }
            for (index in produced.indices) {
                require(mappedEventMatches(produced[index], expected[index])) {
                    "$id event $index was ${produced[index]} not ${Json.write(expected[index])}"
                }
            }
            checked += 1
        }
        require(checked >= 8) { "expected at least 8 meal vector cases, ran $checked" }
    }

    test("T4-03", "network flap rules from the shared mappers vectors") {
        var checked = 0
        for (case in Vectors.items(Vectors.document("mappers.json"), "network_cases")) {
            val id = case.string("id")
            val knownObj = case.get("known") as JsonValue.Obj
            val known = knownObj.entries.associate { entry -> entry.first to (entry.second as JsonValue.Str).value }
            val mapper = NetworkMapper(known)
            val produced = ArrayList<HookEvent>()
            val identifiers = ArrayList<String>()
            for (step in Vectors.items(case, "steps")) {
                when (step.string("op")) {
                    "joined" -> {
                        identifiers.add(step.string("identifier")!!)
                        produced.addAll(mapper.joined(step.string("identifier"), step.string("at")!!))
                    }
                    "lost" -> {
                        identifiers.add(step.string("identifier")!!)
                        mapper.lost(step.string("identifier"), step.string("at")!!)?.let { produced.add(it) }
                    }
                    "flush" -> produced.addAll(mapper.flush(step.string("at")!!))
                    else -> error("$id has an unknown step")
                }
            }
            val expected = Vectors.items(case, "expect")
            require(produced.size == expected.size) { "$id produced ${produced.size} events, expected ${expected.size}" }
            for (index in produced.indices) {
                require(mappedEventMatches(produced[index], expected[index])) {
                    "$id event $index was ${produced[index]} not ${Json.write(expected[index])}"
                }
                val body = SignalEvent(
                    produced[index].kind,
                    SAMPLE_ID,
                    produced[index].occurredAt ?: SAMPLE_AT,
                    produced[index].label,
                    produced[index].data,
                ).bodyJson()
                for (identifier in identifiers) {
                    require(!body.contains(identifier)) { "$id leaked identifier $identifier in $body" }
                }
            }
            checked += 1
        }
        require(checked >= 5) { "expected at least 5 network vector cases, ran $checked" }
    }

    test("T4-04", "no food name and no network identifier can reach a body") {
        val meal = MealMapper().fromRecord("lunch", 640, "Chicken salad")
        require(meal != null)
        val mealBody = SignalEvent(meal.kind, SAMPLE_ID, SAMPLE_AT, meal.label, meal.data).bodyJson()
        require(!mealBody.contains("Chicken") && !mealBody.contains("salad") && !mealBody.contains("food")) {
            "a food name reached $mealBody"
        }
        val grouped = MealMapper()
        grouped.add("lunch", SAMPLE_AT, 640.0, "Chicken salad")
        val groupedEvent = grouped.flush()[0]
        val groupedBody = SignalEvent(groupedEvent.kind, SAMPLE_ID, SAMPLE_AT, groupedEvent.label, groupedEvent.data)
        require(!groupedBody.bodyJson().contains("Chicken"))

        var foodInputs = 0
        var networkInputs = 0
        for (case in Vectors.items(Vectors.document("hooks.json"), "cases")) {
            val inputs = case.get("inputs") as JsonValue.Obj
            if (inputs.has("food_name")) foodInputs += 1
            if (inputs.has("ssid") || inputs.has("network_id")) networkInputs += 1
            val hook = hookFor(case) ?: continue
            val body = SignalEvent(hook.kind, SAMPLE_ID, hook.occurredAt ?: SAMPLE_AT, hook.label, hook.data).bodyJson()
            if (inputs.has("food_name")) {
                require(!body.contains("Chicken") && !body.contains("Toast")) { "${case.string("id")} leaked food" }
            }
            if (inputs.has("ssid") || inputs.has("network_id")) {
                require(!body.contains("net-home") && !body.contains("net-office") && !body.contains("net-other")) {
                    "${case.string("id")} leaked a network identifier: $body"
                }
                require(!body.contains("ssid")) { "${case.string("id")} leaked ssid" }
            }
        }
        require(foodInputs >= 2) { "the hooks vectors carry no food_name inputs" }
        require(networkInputs >= 3) { "the hooks vectors carry no network identifier inputs" }
    }

    test("T5-01", "the focus and audio kinds build and refuse exactly as the vectors say") {
        val wanted = setOf("focus.changed", "audio.connected", "audio.disconnected")
        var checked = 0
        for (case in Vectors.items(Vectors.document("events.json"), "cases")) {
            val body = case.get("body")
            val kind = (body as? JsonValue.Obj)?.string("kind") ?: continue
            if (kind !in wanted) continue
            checked += 1
            val id = case.string("id")
            val expect = case.get("expect") as JsonValue.Obj
            when (val result = EventBuilder.build(body)) {
                is BuildResult.Accepted -> {
                    require(expect.bool("build") == true) { "$id built, the vector says refused" }
                    require(result.event.bodyJson() == expect.string("json")) {
                        "$id built ${result.event.bodyJson()}, expected ${expect.string("json")}"
                    }
                }
                is BuildResult.Refused -> {
                    require(expect.bool("build") == false) { "$id refused ${result.field}, vector says builds" }
                    require(result.field == expect.string("refuse")) {
                        "$id refused ${result.field}, expected ${expect.string("refuse")}"
                    }
                }
            }
        }
        require(checked >= 14) { "expected at least 14 focus and audio vector cases, ran $checked" }
    }

    fun knownMap(case: JsonValue.Obj): Map<String, String> {
        val knownObj = case.get("known") as JsonValue.Obj
        return knownObj.entries.associate { entry -> entry.first to (entry.second as JsonValue.Str).value }
    }

    fun checkFlapCase(id: String, produced: List<HookEvent>, expected: List<JsonValue>, identifiers: List<String>) {
        require(produced.size == expected.size) { "$id produced ${produced.size} events, expected ${expected.size}" }
        for (index in produced.indices) {
            require(mappedEventMatches(produced[index], expected[index])) {
                "$id event $index was ${produced[index]} not ${Json.write(expected[index])}"
            }
            val body = SignalEvent(
                produced[index].kind,
                SAMPLE_ID,
                produced[index].occurredAt ?: SAMPLE_AT,
                produced[index].label,
                produced[index].data,
            ).bodyJson()
            for (identifier in identifiers) {
                require(!body.contains(identifier)) { "$id leaked $identifier in $body" }
            }
        }
    }

    test("T5-02", "focus and audio mapper rules from the shared mappers vectors") {
        var focusChecked = 0
        for (case in Vectors.items(Vectors.document("mappers.json"), "focus_cases")) {
            val id = case.string("id")!!
            val mapper = FocusMapper(knownMap(case))
            val produced = ArrayList<HookEvent>()
            val identifiers = ArrayList<String>()
            for (step in Vectors.items(case, "steps")) {
                when (step.string("op")) {
                    "changed" -> {
                        identifiers.add(step.string("identifier")!!)
                        produced.addAll(
                            mapper.changed(step.string("identifier"), step.string("state"), step.string("at")!!),
                        )
                    }
                    "flush" -> produced.addAll(mapper.flush(step.string("at")!!))
                    else -> error("$id has an unknown step")
                }
            }
            checkFlapCase(id, produced, Vectors.items(case, "expect"), identifiers)
            focusChecked += 1
        }
        require(focusChecked >= 8) { "expected at least 8 focus vector cases, ran $focusChecked" }

        var audioChecked = 0
        for (case in Vectors.items(Vectors.document("mappers.json"), "audio_cases")) {
            val id = case.string("id")!!
            val mapper = AudioMapper(knownMap(case))
            val produced = ArrayList<HookEvent>()
            val identifiers = ArrayList<String>()
            for (step in Vectors.items(case, "steps")) {
                when (step.string("op")) {
                    "connected" -> {
                        identifiers.add(step.string("identifier")!!)
                        produced.addAll(mapper.connected(step.string("identifier"), step.string("at")!!))
                    }
                    "disconnected" -> {
                        identifiers.add(step.string("identifier")!!)
                        mapper.disconnected(step.string("identifier"), step.string("at")!!)?.let { produced.add(it) }
                    }
                    "flush" -> produced.addAll(mapper.flush(step.string("at")!!))
                    else -> error("$id has an unknown step")
                }
            }
            checkFlapCase(id, produced, Vectors.items(case, "expect"), identifiers)
            audioChecked += 1
        }
        require(audioChecked >= 7) { "expected at least 7 audio vector cases, ran $audioChecked" }
    }

    test("T5-03", "no system mode name and no device identifier can reach a body") {
        val focus = FocusMapper(mapOf("mode-deep-work" to "work"))
        val on = focus.changed("mode-deep-work", "on", SAMPLE_AT).single()
        val focusBody = SignalEvent(on.kind, SAMPLE_ID, SAMPLE_AT, on.label, on.data).bodyJson()
        require(!focusBody.contains("mode-deep-work") && !focusBody.contains("deep")) {
            "a system mode name reached $focusBody"
        }
        val audio = AudioMapper(mapOf("bt-gym" to "gym-headphones"))
        val connected = audio.connected("bt-gym", SAMPLE_AT).single()
        val audioBody = SignalEvent(connected.kind, SAMPLE_ID, SAMPLE_AT, connected.label, connected.data).bodyJson()
        require(!audioBody.contains("bt-gym")) { "a device identifier reached $audioBody" }
        require(audioBody.contains("gym-headphones")) { "the user's label is what the event carries" }
        require(!audioBody.contains("address")) { "a device address field reached $audioBody" }

        var modeInputs = 0
        var addressInputs = 0
        for (case in Vectors.items(Vectors.document("hooks.json"), "cases")) {
            val inputs = case.get("inputs") as JsonValue.Obj
            if (inputs.has("mode_name")) modeInputs += 1
            if (inputs.has("address")) addressInputs += 1
            val hook = hookFor(case) ?: continue
            val body = SignalEvent(hook.kind, SAMPLE_ID, hook.occurredAt ?: SAMPLE_AT, hook.label, hook.data).bodyJson()
            if (inputs.has("mode_name")) {
                require(!body.contains("mode-deep-work") && !body.contains("Deep Work")) {
                    "${case.string("id")} leaked a system mode name: $body"
                }
            }
            if (inputs.has("address")) {
                require(!body.contains("bt-gym") && !body.contains("AA:BB:CC:DD:EE:FF")) {
                    "${case.string("id")} leaked a device identifier: $body"
                }
            }
        }
        require(modeInputs >= 2) { "the hooks vectors carry no mode name inputs" }
        require(addressInputs >= 2) { "the hooks vectors carry no device address inputs" }
    }

    test("T6-01", "the travel kinds build and refuse exactly as the vectors say") {
        require(SignalKind.JOURNEY_STARTED.family == "signals.travel") { "journey.started's family" }
        require(SignalKind.JOURNEY_ENDED.family == "signals.travel") { "journey.ended's family" }
        require(SignalKind.AIRPLANE_CHANGED.family == "signals.travel") { "airplane.changed's family" }
        require(!SignalKind.JOURNEY_STARTED.labelRequired) { "a journey takes no label" }
        require(SignalKind.AIRPLANE_CHANGED.dataKeys == listOf("state")) { "airplane.changed's data keys" }
        val wanted = setOf("journey.started", "journey.ended", "airplane.changed")
        var checked = 0
        for (case in Vectors.items(Vectors.document("events.json"), "cases")) {
            val body = case.get("body")
            val kind = (body as? JsonValue.Obj)?.string("kind") ?: continue
            if (kind !in wanted) continue
            checked += 1
            val id = case.string("id")
            val expect = case.get("expect") as JsonValue.Obj
            when (val result = EventBuilder.build(body)) {
                is BuildResult.Accepted -> {
                    require(expect.bool("build") == true) { "$id built, the vector says refused" }
                    require(result.event.bodyJson() == expect.string("json")) {
                        "$id built ${result.event.bodyJson()}, expected ${expect.string("json")}"
                    }
                }
                is BuildResult.Refused -> {
                    require(expect.bool("build") == false) { "$id refused ${result.field}, vector says builds" }
                    require(result.field == expect.string("refuse")) {
                        "$id refused ${result.field}, expected ${expect.string("refuse")}"
                    }
                }
            }
        }
        require(checked >= 17) { "expected at least 17 travel vector cases, ran $checked" }
    }

    test("T6-02", "journey rules from the shared mappers vectors") {
        var checked = 0
        for (case in Vectors.items(Vectors.document("mappers.json"), "journey_cases")) {
            val id = case.string("id")!!
            val mapper = JourneyMapper()
            val produced = ArrayList<HookEvent>()
            val inputs = ArrayList<String>()
            for (step in Vectors.items(case, "steps")) {
                val at = step.string("at")!!
                step.string("activity")?.let { inputs.add(it) }
                step.string("confidence")?.let { inputs.add(it) }
                when (step.string("op")) {
                    "entered" -> produced.addAll(mapper.entered(at))
                    "exited" -> produced.addAll(mapper.exited(at))
                    "sample" -> produced.addAll(
                        mapper.sample(step.string("activity"), step.string("confidence"), at),
                    )
                    "flush" -> produced.addAll(mapper.flush(at))
                    else -> error("$id has an unknown step")
                }
            }
            checkFlapCase(id, produced, Vectors.items(case, "expect"), inputs)
            checked += 1
        }
        require(checked >= 12) { "expected at least 12 journey vector cases, ran $checked" }
    }

    test("T6-03", "airplane mode hold rules from the shared mappers vectors") {
        var checked = 0
        for (case in Vectors.items(Vectors.document("mappers.json"), "airplane_cases")) {
            val id = case.string("id")!!
            val mapper = AirplaneMapper()
            val produced = ArrayList<HookEvent>()
            for (step in Vectors.items(case, "steps")) {
                val at = step.string("at")!!
                when (step.string("op")) {
                    "changed" -> produced.addAll(mapper.changed(step.string("state"), at))
                    "flush" -> produced.addAll(mapper.flush(at))
                    else -> error("$id has an unknown step")
                }
            }
            checkFlapCase(id, produced, Vectors.items(case, "expect"), emptyList())
            checked += 1
        }
        require(checked >= 9) { "expected at least 9 airplane vector cases, ran $checked" }
    }

    test("T6-08", "no kind of vehicle and no platform activity name can reach a body") {
        val mapper = JourneyMapper()
        val produced = ArrayList<HookEvent>()
        produced.addAll(mapper.sample(JourneyMapper.AUTOMOTIVE, "high", "2026-12-14T09:00:00+00:00"))
        produced.addAll(mapper.exited("2026-12-14T09:05:00+00:00"))
        produced.addAll(mapper.flush("2026-12-14T09:08:00+00:00"))
        require(produced.size == 2) { "a five-minute journey makes two events, not ${produced.size}" }
        require(produced[0].kind == SignalKind.JOURNEY_STARTED && produced[0].label == null) {
            "a journey's start carries no label"
        }
        require(produced[0].data.isEmpty()) { "a journey's start carries no data" }
        require(produced[1].kind == SignalKind.JOURNEY_ENDED && produced[1].data.size == 1) {
            "a journey's end carries its minutes and nothing else"
        }
        val words = listOf(
            "automotive", "in_vehicle", "vehicle", "car", "bus", "train", "tram", "bicycle", "walking", "still",
        )
        for (event in produced) {
            val body = SignalEvent(event.kind, SAMPLE_ID, event.occurredAt ?: SAMPLE_AT, event.label, event.data)
                .bodyJson()
            for (word in words) {
                require(!body.contains(word)) { "the word '$word' reached $body" }
            }
        }
        var activityInputs = 0
        for (case in Vectors.items(Vectors.document("mappers.json"), "journey_cases")) {
            for (step in Vectors.items(case, "steps")) {
                val activity = step.string("activity") ?: continue
                activityInputs += 1
                val mapperForCase = JourneyMapper()
                val bodies = ArrayList<String>()
                for (inner in Vectors.items(case, "steps")) {
                    val at = inner.string("at")!!
                    val events = when (inner.string("op")) {
                        "entered" -> mapperForCase.entered(at)
                        "exited" -> mapperForCase.exited(at)
                        "sample" -> mapperForCase.sample(
                            inner.string("activity"), inner.string("confidence"), at,
                        )
                        "flush" -> mapperForCase.flush(at)
                        else -> emptyList()
                    }
                    for (event in events) {
                        bodies.add(
                            SignalEvent(
                                event.kind, SAMPLE_ID, event.occurredAt ?: SAMPLE_AT, event.label, event.data,
                            ).bodyJson(),
                        )
                    }
                }
                for (body in bodies) {
                    require(!body.contains(activity)) { "${case.string("id")} leaked $activity into $body" }
                }
            }
        }
        require(activityInputs >= 10) { "the journey vectors carry no activity inputs" }
    }
}

fun main() {
    register()
    var failed = 0
    var passed = 0
    val started = System.nanoTime()
    for (case in CASES) {
        val failure = try {
            case.block()
            null
        } catch (thrown: Throwable) {
            thrown
        }
        if (failure == null) {
            passed += 1
            println("PASS  ${case.id}  ${case.name}")
        } else {
            failed += 1
            println("FAIL  ${case.id}  ${case.name}")
            println("      ${failure.message}")
        }
    }
    val millis = (System.nanoTime() - started) / 1_000_000
    println("$passed passed, $failed failed in the Kotlin core ($millis ms)")
    if (failed > 0) exitProcess(1)
}
