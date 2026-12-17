package ai.nousresearch.hermes.mobile.signals.fake

/**
 * The fake phone, Kotlin side.
 *
 * It runs the real core: the hook mappers, the consent gate, the outbox and the sender, over real HTTP to a real
 * Hermes. Only three things are its own: where the outbox file lives, how the week is read, and the two faults it
 * injects on purpose. Every line it prints comes from the core's own decisions.
 */

import ai.nousresearch.hermes.mobile.signals.Allowed
import ai.nousresearch.hermes.mobile.signals.AirplaneMapper
import ai.nousresearch.hermes.mobile.signals.AudioMapper
import ai.nousresearch.hermes.mobile.signals.Clock
import ai.nousresearch.hermes.mobile.signals.Consent
import ai.nousresearch.hermes.mobile.signals.Counters
import ai.nousresearch.hermes.mobile.signals.DayMapper
import ai.nousresearch.hermes.mobile.signals.DriveMapper
import ai.nousresearch.hermes.mobile.signals.EventBuilder
import ai.nousresearch.hermes.mobile.signals.FocusMapper
import ai.nousresearch.hermes.mobile.signals.HealthMapper
import ai.nousresearch.hermes.mobile.signals.HookEvent
import ai.nousresearch.hermes.mobile.signals.HttpFunction
import ai.nousresearch.hermes.mobile.signals.Json
import ai.nousresearch.hermes.mobile.signals.JsonValue
import ai.nousresearch.hermes.mobile.signals.JourneyMapper
import ai.nousresearch.hermes.mobile.signals.MealMapper
import ai.nousresearch.hermes.mobile.signals.NetworkMapper
import ai.nousresearch.hermes.mobile.signals.Outbox
import ai.nousresearch.hermes.mobile.signals.OutboxStorage
import ai.nousresearch.hermes.mobile.signals.PowerMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import ai.nousresearch.hermes.mobile.signals.Sender
import ai.nousresearch.hermes.mobile.signals.SignalEvent
import ai.nousresearch.hermes.mobile.signals.SignalKind
import ai.nousresearch.hermes.mobile.signals.SignalRequest
import ai.nousresearch.hermes.mobile.signals.SignalResponse
import ai.nousresearch.hermes.mobile.signals.TapMapper
import java.io.File
import java.net.HttpURLConnection
import java.net.URI

/** The outbox on disk: the phone's own storage, written as the same bodies the sender puts on the wire. */
class FileOutbox(private val file: File) : OutboxStorage {
    override fun load(): List<SignalEvent> {
        if (!file.isFile) return emptyList()
        val items = (Json.parse(file.readText()) as JsonValue.Arr).items
        val events = ArrayList<SignalEvent>()
        for (item in items) {
            val built = EventBuilder.build(item)
            if (built is ai.nousresearch.hermes.mobile.signals.BuildResult.Accepted) events.add(built.event)
        }
        return events
    }

    override fun save(events: List<SignalEvent>) {
        file.writeText(Json.write(JsonValue.Arr(events.map { it.body() })))
    }
}

class SystemClock : Clock {
    override fun nowMillis(): Long = System.currentTimeMillis()
}

/** A fixed clock for the run: the week is scripted, so the phone's own time is the week's, not today's. */
class ScriptedClock(var now: Long) : Clock {
    override fun nowMillis(): Long = now
}

private fun hookFor(item: JsonValue.Obj): HookEvent? {
    val inputs = item.get("inputs") as JsonValue.Obj
    return when (item.string("hook")) {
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
        else -> null
    }
}

class Options(args: Array<String>) {
    val values = HashMap<String, String>()

    init {
        var index = 0
        while (index + 1 < args.size) {
            values[args[index].removePrefix("--")] = args[index + 1]
            index += 2
        }
    }

    fun get(key: String): String = values[key] ?: error("missing --$key")
    fun getOr(key: String, fallback: String): String = values[key] ?: fallback
}

fun main(args: Array<String>) {
    val options = Options(args)
    val week = Json.parse(File(options.get("week")).readText()) as JsonValue.Obj
    val start = ai.nousresearch.hermes.mobile.signals.Time.parseRfc3339(week.string("start")!!)!!
    val phase = options.get("phase")
    val outboxFile = File(options.get("outbox"))
    val device = options.getOr("device", "phone")
    val token = options.get("token")
    // Optional: the phone sends its device token and nothing else. A session token is the dashboard's own
    // credential for pairing, and a phone never has one; when it is given, it is passed through unchanged.
    val session = options.getOr("session", "")
    val base = options.get("url").trimEnd('/')

    val granted = (week.get("granted") as JsonValue.Arr).items.map { (it as JsonValue.Str).value }
    val features = (week.get("features") as JsonValue.Arr).items.map { (it as JsonValue.Str).value }
    val consent = Consent(granted, features)
    val counters = Counters()
    val clock = ScriptedClock(start + 7L * 86400L * 1000L) // the end of the week: nothing has aged out
    val outbox = Outbox(FileOutbox(outboxFile), consent, clock, counters)

    // The two faults, by name, so the log says which is which.
    val dropAfterStore = options.getOr("drop-after-store", "")
    val bodiesFile = options.getOr("bodies", "").let { if (it.isEmpty()) null else File(it) }
    val offline = options.getOr("offline", "false") == "true"

    val http = HttpFunction { request ->
        if (offline) throw java.io.IOException("the host is off")
        val connection = URI("$base${request.path}").toURL().openConnection() as HttpURLConnection
        connection.requestMethod = request.method
        connection.doOutput = request.body.isNotEmpty()
        connection.connectTimeout = 5000
        connection.readTimeout = 10000
        for ((name, value) in request.headers) connection.setRequestProperty(name, value)
        if (session.isNotEmpty()) connection.setRequestProperty("X-Hermes-Session-Token", session)
        bodiesFile?.appendText(request.body + "\n")
        println("REQUEST ${request.method} ${request.path} headers=device-token")
        if (connection.doOutput) connection.outputStream.use { it.write(request.body.toByteArray()) }
        val status = connection.responseCode
        val text = (if (status in 200..299) connection.inputStream else connection.errorStream)
            ?.bufferedReader()?.use { it.readText() } ?: ""
        val parsed = if (text.isBlank()) null else runCatching { Json.parse(text) }.getOrNull()
        if (dropAfterStore == request.body.substringAfter("\"event_id\":\"").substringBefore("\"")) {
            // The host stored it and the answer never arrived: the phone must retry, and the reply must be a duplicate.
            throw java.io.IOException("the answer was lost on the way back")
        }
        SignalResponse(status, parsed, connection.getHeaderField("Retry-After")?.toLongOrNull())
    }
    val sender = Sender(outbox, consent, http, clock, options.getOr("seed", "20261214").toULong(), counters, device, token)

    println("PHASE $phase (host ${if (offline) "off" else "on"}) as $device")
    var recorded = 0
    var refusedByConsent = 0
    val knownNetworks = (week.get("known_networks") as? JsonValue.Obj)?.entries?.associate { entry ->
        entry.first to (entry.second as JsonValue.Str).value
    } ?: emptyMap()
    val knownFocus = (week.get("known_focus_modes") as? JsonValue.Obj)?.entries?.associate { entry ->
        entry.first to (entry.second as JsonValue.Str).value
    } ?: emptyMap()
    val knownAudio = (week.get("known_audio_devices") as? JsonValue.Obj)?.entries?.associate { entry ->
        entry.first to (entry.second as JsonValue.Str).value
    } ?: emptyMap()
    val meals = MealMapper()
    val networks = NetworkMapper(knownNetworks)
    val focuses = FocusMapper(knownFocus)
    val audios = AudioMapper(knownAudio)
    val journeys = JourneyMapper()
    val airplanes = AirplaneMapper()
    val lostIds = HashMap<String, String>()
    val heldFocusIds = HashMap<String, String>()
    val heldAudioIds = HashMap<String, String>()
    var journeyStartId: String? = null
    var journeyExitId: String? = null
    var airplaneOnId: String? = null
    val recorder = Recorder(consent, outbox, counters)
    fun record(hook: HookEvent, eventId: String, at: String, label: String) {
        val ok = recorder.record(hook, eventId, at)
        if (ok) {
            recorded += 1
            sender.onNewEvent()
        } else {
            refusedByConsent += 1
            println("DROPPED $label ${hook.kind.wire}: the user has not shared ${hook.kind.family}")
        }
    }
    var sent = 0
    var duplicates = 0
    var refused403 = 0
    // Send what is waiting, and say what happened to each. The week does it once at the end of a phase, and once more
    // wherever it pauses, so the host can be read while the phone is still in the middle of a journey.
    fun drain() {
        for (outcome in sender.pump()) {
            println("SEND ${outcome.eventId} status=${outcome.status} action=${outcome.action.wire}")
            when (outcome.action.wire) {
                "delete" -> sent += 1
                "delete_duplicate" -> { sent += 1; duplicates += 1 }
                "delete_family" -> refused403 += 1
            }
        }
    }
    for (item in (week.get("events") as JsonValue.Arr).items) {
        val entry = item as JsonValue.Obj
        if (entry.string("phase") != null && entry.string("phase") != phase) continue
        if (!inPhase(week, phase, entry.string("id")!!)) continue
        val occurred = start + (entry.integer("offset")!! * 1000L)
        // The week moves in real time as it is scripted, or a failure's backoff would never expire and the queue
        // would stall for ever: the phone's clock follows the event it is about to record.
        if (occurred >= clock.nowMillis()) clock.now = occurred + 1000L
        val at = ai.nousresearch.hermes.mobile.signals.Time.formatRfc3339(occurred)
        val entryId = entry.string("event_id")!!
        // A loss held for sixty seconds is sent at the first callback after it is due.
        for (due in networks.flush(at)) {
            val label = due.label ?: continue
            val id = lostIds.remove(label) ?: entry.string("event_id")!!
            record(due, id, due.occurredAt ?: at, "lost-$label")
        }
        // The same for a focus mode turning off and an audio device disconnecting.
        for (due in focuses.flush(at)) {
            val label = due.label ?: continue
            val id = heldFocusIds.remove(label) ?: entry.string("event_id")!!
            record(due, id, due.occurredAt ?: at, "focus-off-$label")
        }
        for (due in audios.flush(at)) {
            val label = due.label ?: continue
            val id = heldAudioIds.remove(label) ?: entry.string("event_id")!!
            record(due, id, due.occurredAt ?: at, "audio-off-$label")
        }
        // A journey that has reached five minutes starts, and a stop of three minutes ends one; an airplane on held
        // for five minutes is sent.
        for (due in journeys.flush(at)) {
            val id = if (due.kind == SignalKind.JOURNEY_ENDED) journeyExitId ?: entryId else journeyStartId ?: entryId
            record(due, id, due.occurredAt ?: at, "journey-${due.kind.wire}")
            if (due.kind == SignalKind.JOURNEY_ENDED) {
                journeyExitId = null
                journeyStartId = null
            }
        }
        for (due in airplanes.flush(at)) {
            val id = airplaneOnId ?: entryId
            record(due, id, due.occurredAt ?: at, "airplane")
            airplaneOnId = null
        }
        when (entry.string("hook")) {
            "meal" -> {
                val inputs = entry.get("inputs") as JsonValue.Obj
                val kcal = (inputs.get("kcal") as? JsonValue.Num)?.text?.toDoubleOrNull()
                meals.add(inputs.string("meal"), at, kcal, inputs.string("food_name"))
                for (hook in meals.flush()) record(hook, entryId, hook.occurredAt ?: at, entry.string("id")!!)
            }
            "network" -> {
                val inputs = entry.get("inputs") as JsonValue.Obj
                val identifier = inputs.string("identifier")
                if (inputs.bool("connected") == true) {
                    for (hook in networks.joined(identifier, at)) {
                        val id = if (hook.kind == SignalKind.NETWORK_LOST) {
                            lostIds.remove(hook.label ?: "") ?: entryId
                        } else {
                            entryId
                        }
                        record(hook, id, hook.occurredAt ?: at, entry.string("id")!!)
                    }
                } else {
                    val label = identifier?.let { knownNetworks[it] }
                    if (label != null) lostIds[label] = entryId
                    networks.lost(identifier, at)
                }
            }
            "focus" -> {
                val inputs = entry.get("inputs") as JsonValue.Obj
                val identifier = inputs.string("identifier")
                val state = inputs.string("state")
                if (state == "off") {
                    val label = identifier?.let { knownFocus[it] }
                    if (label != null) heldFocusIds[label] = entryId
                }
                for (hook in focuses.changed(identifier, state, at)) {
                    val isOff = (hook.data.firstOrNull { it.first == "state" }?.second as? JsonValue.Str)?.value == "off"
                    val id = if (isOff) heldFocusIds.remove(hook.label ?: "") ?: entryId else entryId
                    record(hook, id, hook.occurredAt ?: at, entry.string("id")!!)
                }
            }
            "audio" -> {
                val inputs = entry.get("inputs") as JsonValue.Obj
                val identifier = inputs.string("identifier")
                if (inputs.bool("connected") == true) {
                    for (hook in audios.connected(identifier, at)) {
                        val id = if (hook.kind == SignalKind.AUDIO_DISCONNECTED) {
                            heldAudioIds.remove(hook.label ?: "") ?: entryId
                        } else {
                            entryId
                        }
                        record(hook, id, hook.occurredAt ?: at, entry.string("id")!!)
                    }
                } else {
                    val label = identifier?.let { knownAudio[it] }
                    if (label != null) heldAudioIds[label] = entryId
                    audios.disconnected(identifier, at)
                }
            }
            "journey" -> {
                val inputs = entry.get("inputs") as JsonValue.Obj
                val activity = inputs.string("activity")
                val produced = if (activity == "in_vehicle") {
                    journeyStartId = entryId
                    journeys.entered(at)
                } else {
                    journeyExitId = entryId
                    journeys.exited(at)
                }
                for (hook in produced) {
                    val id = if (hook.kind == SignalKind.JOURNEY_ENDED) {
                        journeyExitId ?: entryId
                    } else {
                        journeyStartId ?: entryId
                    }
                    record(hook, id, hook.occurredAt ?: at, entry.string("id")!!)
                    if (hook.kind == SignalKind.JOURNEY_ENDED) {
                        journeyExitId = null
                        journeyStartId = null
                    }
                }
            }
            "airplane" -> {
                val inputs = entry.get("inputs") as JsonValue.Obj
                val state = inputs.string("state")
                if (state == "on") airplaneOnId = entryId
                for (hook in airplanes.changed(state, at)) {
                    val isOn = (hook.data.firstOrNull { it.first == "state" }?.second as? JsonValue.Str)?.value == "on"
                    val id = if (isOn) airplaneOnId ?: entryId else entryId
                    record(hook, id, hook.occurredAt ?: at, entry.string("id")!!)
                    if (isOn) airplaneOnId = null
                }
            }
            "pause" -> {
                // The week stops here, with the phone mid-journey, until the run that started it has read the host.
                // Without --pause-dir the week runs straight on.
                val pauseDir = options.getOr("pause-dir", "")
                if (pauseDir.isNotEmpty()) {
                    drain()
                    val name = entry.string("name") ?: error("a pause has no name")
                    File(pauseDir, "$name.paused").writeText("paused\n")
                    println("PAUSE $name: what was waiting has been sent; waiting for the host to be read")
                    val resume = File(pauseDir, "$name.resume")
                    var waited = 0
                    while (!resume.isFile) {
                        if (waited++ > 1200) error("nobody read the host within two minutes")
                        Thread.sleep(100)
                    }
                    println("RESUME $name")
                }
            }
            else -> {
                val hook = hookFor(entry) ?: continue
                record(hook, entryId, at, entry.string("id")!!)
            }
        }
    }
    // Place crossings: recorded through the same consent gate as every other callback.
    for (item in (week.get("place_events") as JsonValue.Arr).items) {
        val entry = item as JsonValue.Obj
        if (entry.string("phase") != null && entry.string("phase") != phase) continue
        val kind = SignalKind.fromWire(entry.string("kind")!!) ?: continue
        val hook = HookEvent(kind, entry.string("label"))
        val at = ai.nousresearch.hermes.mobile.signals.Time.formatRfc3339(start + (entry.integer("offset")!! * 1000L))
        if (!recorder.record(hook, entry.string("event_id")!!, at)) {
            refusedByConsent += 1
            println("DROPPED ${entry.string("id")} ${kind.wire}: the user has not shared ${kind.family}")
        }
    }

    drain()
    val counts = counters.snapshot()
    println(
        "COUNTERS recorded=$recorded dropped_no_grant=${counts["notRecordedNoGrant"]} " +
            "accepted=${counts["accepted"]} duplicate=${counts["duplicate"]} " +
            "family_refused=${counts["pairingRefused"] ?: 0} outbox_left=${outbox.size()} " +
            "sent=$sent duplicates_seen=$duplicates refused403=$refused403 refused_by_consent=$refusedByConsent",
    )
}

/** Which events belong to which phase, from the week's own phase list. */
private fun inPhase(week: JsonValue.Obj, phase: String, eventId: String): Boolean {
    for (item in (week.get("phases") as JsonValue.Arr).items) {
        val entry = item as JsonValue.Obj
        if (entry.string("name") != phase) continue
        for (id in (entry.get("events") as JsonValue.Arr).items) {
            if ((id as JsonValue.Num).integerOrNull() == eventId.drop(1).toLong()) return true
        }
        return false
    }
    return false
}
