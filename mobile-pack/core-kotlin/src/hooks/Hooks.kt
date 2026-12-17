package ai.nousresearch.hermes.mobile.signals

/**
 * The platform hooks as mappers: what the platform reports in, the event to record out,
 * or nothing. No platform imports here: the glue that receives the callback is under mobile-pack/platform/, and it
 * does nothing but call one of these and then [Recorder.record].
 *
 * Every case in vectors/hooks.json is one of these calls, and the Swift core answers all of them the same way.
 */

/** What a hook decided to record: the kind, the platform's label if the kind takes one, and the data values. */
class HookEvent(
    val kind: SignalKind,
    val label: String? = null,
    val data: List<Pair<String, JsonValue>> = emptyList(),
    val occurredAt: String? = null,
) {
    override fun toString(): String = "${kind.wire} label=$label data=$data"
}

private fun minuteData(minutes: Int): List<Pair<String, JsonValue>> = listOf("minutes" to numOf(minutes.toLong()))

/** The charger. Android reports it as a broadcast; iOS only as a Shortcuts automation, so it names the direction. */
object PowerMapper {
    const val CONNECTED = "android.intent.action.ACTION_POWER_CONNECTED"
    const val DISCONNECTED = "android.intent.action.ACTION_POWER_DISCONNECTED"

    /**
     * [level] is the battery percentage and [plugged] the plug type: the platform reports both, and neither is in
     * the contract, so neither reaches the event. An action this plugin does not answer returns null.
     */
    fun fromAction(action: String, level: Double? = null, plugged: String? = null): HookEvent? = when (action) {
        CONNECTED -> HookEvent(SignalKind.POWER_CONNECTED)
        DISCONNECTED -> HookEvent(SignalKind.POWER_DISCONNECTED)
        else -> null
    }

    /** iOS: the automation says which way the charger went. */
    fun fromShortcut(direction: String): HookEvent? = when (direction) {
        "connected" -> HookEvent(SignalKind.POWER_CONNECTED)
        "disconnected" -> HookEvent(SignalKind.POWER_DISCONNECTED)
        else -> null
    }
}

/**
 * The start of the day. Android has no such event: the app registers for the first unlock of its own local day and
 * calls [fromUnlock] with whether this was that one. iOS has an alarm automation, which is a different source, and
 * the contract's `source` says which it was.
 */
object DayMapper {
    fun fromUnlock(firstOfDay: Boolean): HookEvent? =
        if (firstOfDay) {
            HookEvent(SignalKind.DAY_STARTED, data = listOf("source" to stringOf("unlock")))
        } else {
            null
        }

    fun fromAlarm(alarmStopped: Boolean): HookEvent? =
        if (alarmStopped) {
            HookEvent(SignalKind.DAY_STARTED, data = listOf("source" to stringOf("alarm")))
        } else {
            null
        }
}

/**
 * A health record the poll found. Android polls Health Connect's changes token; iOS uses an anchored query. Either
 * way the platform reports a record type and a duration, and only the two types the contract has become events.
 */
object HealthMapper {
    const val SLEEP = "sleep.session"
    const val WORKOUT = "exercise.session"

    fun fromRecord(recordType: String, minutes: Int?, activity: String? = null): HookEvent? = when (recordType) {
        SLEEP -> if (minutes == null) null else HookEvent(SignalKind.SLEEP_ENDED, data = minuteData(minutes))
        WORKOUT -> when {
            minutes == null -> null
            activity == null -> null
            else -> HookEvent(
                SignalKind.WORKOUT_ENDED,
                data = listOf("activity" to stringOf(activity)) + minuteData(minutes),
            )
        }
        else -> null
    }
}

/** Driving: the car's own connection tells the phone before anything else does, on both platforms. */
object DriveMapper {
    fun fromCarConnection(connected: Boolean): HookEvent =
        if (connected) HookEvent(SignalKind.DRIVE_STARTED) else HookEvent(SignalKind.DRIVE_ENDED)
}

/** A tap the user set up: a tile or widget on Android, an App Intent or Control on iOS, and for a tag the record
 * the user wrote, never the tag's serial. A label the contract would refuse is a tap that records nothing.
 */
object TapMapper {
    fun fromTile(label: String?): HookEvent? = checkin(label)

    fun fromTag(label: String?): HookEvent? {
        if (label == null || !EventBuilder.validLabel(label)) return null
        return HookEvent(SignalKind.TAG_TAPPED, label = label)
    }

    private fun checkin(label: String?): HookEvent? {
        if (label == null || !EventBuilder.validLabel(label)) return null
        return HookEvent(SignalKind.CHECKIN_TAPPED, label = label)
    }
}

/**
 * A meal record. The platform reports one record at a time, with the meal type, the record's start time and any
 * energy, and may include a food name: [foodName] is accepted so the caller can pass the raw platform record and is
 * never read into an event. Records are grouped when [MealMapper.flush] is called: one event per (local date, named
 * meal) and one per 60-minute window for `unknown`; `occurred_at` is the earliest record's start, and
 * `kcal_today` is the whole day's energy rounded down, or null when no record that day carried energy.
 */
class MealRecord(
    val meal: String?,
    val occurredAt: String,
    val kilocalories: Double?,
    val foodName: String? = null,
)

class MealMapper {
    private data class Pending(val meal: String, val occurredAt: String, val millis: Long, val kilocalories: Double?)

    private val pending = ArrayList<Pending>()
    private val sentMeals = HashSet<String>()
    private val dayEnergy = HashMap<String, Double>()
    private val dayHasEnergy = HashSet<String>()
    private val unknownWindows = ArrayList<Long>()

    /** A single record mapped without grouping, for the hook vectors. */
    fun fromRecord(meal: String?, kcalToday: Int? = null, foodName: String? = null): HookEvent? {
        val normalized = meal?.takeIf { it in Allowed.MEALS } ?: return null
        return HookEvent(SignalKind.MEAL_LOGGED, data = mealData(normalized, kcalToday?.toLong()))
    }

    fun add(meal: String?, occurredAt: String, kilocalories: Double?, foodName: String? = null) {
        val normalized = meal?.takeIf { it in Allowed.MEALS } ?: return
        val millis = Time.parseRfc3339(occurredAt) ?: return
        pending.add(Pending(normalized, occurredAt, millis, kilocalories))
    }

    fun add(record: MealRecord) = add(record.meal, record.occurredAt, record.kilocalories, record.foodName)

    fun flush(): List<HookEvent> {
        if (pending.isEmpty()) return emptyList()
        val sorted = pending.sortedWith(compareBy<Pending> { it.millis })
        for (record in sorted) {
            val date = localDate(record.occurredAt)
            val kcal = record.kilocalories
            if (kcal != null) {
                dayEnergy[date] = (dayEnergy[date] ?: 0.0) + kcal
                dayHasEnergy.add(date)
            }
        }
        val events = ArrayList<HookEvent>()
        for (record in sorted) {
            val date = localDate(record.occurredAt)
            if (record.meal == "unknown") {
                val inWindow = unknownWindows.any { record.millis >= it && record.millis < it + 3600_000L }
                if (inWindow) continue
                unknownWindows.add(record.millis)
                events.add(
                    HookEvent(
                        SignalKind.MEAL_LOGGED,
                        data = mealData("unknown", kcalToday(date)),
                        occurredAt = record.occurredAt,
                    ),
                )
                continue
            }
            val key = "$date|${record.meal}"
            if (!sentMeals.add(key)) continue
            events.add(
                HookEvent(
                    SignalKind.MEAL_LOGGED,
                    data = mealData(record.meal, kcalToday(date)),
                    occurredAt = record.occurredAt,
                ),
            )
        }
        pending.clear()
        return events
    }

    private fun localDate(occurredAt: String): String = occurredAt.take(10)

    private fun kcalToday(date: String): Long? {
        if (date !in dayHasEnergy) return null
        val total = dayEnergy[date] ?: 0.0
        return kotlin.math.floor(total).toLong().coerceIn(0L, 20000L)
    }

    private fun mealData(meal: String, kcalToday: Long?): List<Pair<String, JsonValue>> = listOf(
        "meal" to stringOf(meal),
        "kcal_today" to (kcalToday?.let { numOf(it) } ?: JsonValue.Null),
    )
}

/**
 * The user's known networks, by the phone's own identifier, and the 60-second hold on a loss. The identifier is an
 * input only: every event carries the user's label, and nothing else. A lost network that rejoins within 60 seconds
 * sends neither event; a loss still held after 60 seconds is sent by [flush].
 */
class NetworkMapper(private val known: Map<String, String> = emptyMap()) {
    private data class HeldLost(val label: String, val at: String, val millis: Long)

    private val heldLost = LinkedHashMap<String, HeldLost>()

    /** iOS: the automation passes the user's label directly; there is no identifier on that platform. */
    fun fromLabel(label: String?, connected: Boolean): HookEvent? {
        if (label == null || !EventBuilder.validLabel(label)) return null
        val kind = if (connected) SignalKind.NETWORK_JOINED else SignalKind.NETWORK_LOST
        return HookEvent(kind, label = label)
    }

    fun joined(identifier: String?, at: String): List<HookEvent> {
        val label = identifier?.let { known[it] } ?: return emptyList()
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        val events = ArrayList<HookEvent>()
        val held = heldLost.remove(label)
        if (held != null) {
            if (millis - held.millis <= 60_000L) return emptyList()
            events.add(HookEvent(SignalKind.NETWORK_LOST, label = label, occurredAt = held.at))
        }
        events.add(HookEvent(SignalKind.NETWORK_JOINED, label = label, occurredAt = at))
        return events
    }

    fun lost(identifier: String?, at: String): HookEvent? {
        val label = identifier?.let { known[it] } ?: return null
        val millis = Time.parseRfc3339(at) ?: return null
        if (!heldLost.containsKey(label)) heldLost[label] = HeldLost(label, at, millis)
        return null
    }

    fun flush(at: String): List<HookEvent> {
        val now = Time.parseRfc3339(at) ?: return emptyList()
        val due = heldLost.values.filter { now - it.millis > 60_000L }
            .sortedWith(compareBy<HeldLost> { it.millis }.thenBy { it.label })
        for (entry in due) heldLost.remove(entry.label)
        return due.map { HookEvent(SignalKind.NETWORK_LOST, label = it.label, occurredAt = it.at) }
    }
}

/**
 * The user's focus modes, by the system's own name for each, and the 60-second hold on a mode turning off. The
 * system's name is an input only: every event carries the user's label, and nothing else. An off that returns
 * within 60 seconds sends neither event (the same rule as a network loss); an off still held after 60 seconds is
 * sent by [flush], and a later return with no flush in between sends the off and then the on.
 */
class FocusMapper(private val known: Map<String, String> = emptyMap()) {
    private data class HeldOff(val label: String, val at: String, val millis: Long)

    private val heldOff = LinkedHashMap<String, HeldOff>()

    /** iOS: the Focus filter passes the user's label directly; there is no system name on that platform. */
    fun fromLabel(label: String?, state: String?): HookEvent? {
        if (label == null || !EventBuilder.validLabel(label)) return null
        if (state == null || state !in Allowed.STATES) return null
        return HookEvent(SignalKind.FOCUS_CHANGED, label = label, data = focusData(state))
    }

    fun changed(identifier: String?, state: String?, at: String): List<HookEvent> {
        val label = identifier?.let { known[it] } ?: return emptyList()
        if (state == null || state !in Allowed.STATES) return emptyList()
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        if (state == "off") {
            if (!heldOff.containsKey(label)) heldOff[label] = HeldOff(label, at, millis)
            return emptyList()
        }
        val events = ArrayList<HookEvent>()
        val held = heldOff.remove(label)
        if (held != null) {
            if (millis - held.millis <= 60_000L) return emptyList()
            events.add(HookEvent(SignalKind.FOCUS_CHANGED, label = label, data = focusData("off"), occurredAt = held.at))
        }
        events.add(HookEvent(SignalKind.FOCUS_CHANGED, label = label, data = focusData("on"), occurredAt = at))
        return events
    }

    fun flush(at: String): List<HookEvent> {
        val now = Time.parseRfc3339(at) ?: return emptyList()
        val due = heldOff.values.filter { now - it.millis > 60_000L }
            .sortedWith(compareBy<HeldOff> { it.millis }.thenBy { it.label })
        for (entry in due) heldOff.remove(entry.label)
        return due.map {
            HookEvent(SignalKind.FOCUS_CHANGED, label = it.label, data = focusData("off"), occurredAt = it.at)
        }
    }

    private fun focusData(state: String): List<Pair<String, JsonValue>> = listOf("state" to stringOf(state))
}

/**
 * The user's known audio devices, by the phone's own identifier for each, and the 60-second hold on a disconnect.
 * The identifier, such as a Bluetooth address, is an input only: every event carries the user's label. The hold
 * is the network rule with different names: a disconnect that returns within 60 seconds sends neither event, a
 * disconnect still held after 60 seconds is sent by [flush], and a later return with no flush sends both, in order.
 */
class AudioMapper(private val known: Map<String, String> = emptyMap()) {
    private data class HeldDisconnect(val label: String, val at: String, val millis: Long)

    private val held = LinkedHashMap<String, HeldDisconnect>()

    /** iOS: the automation passes the user's label directly; the app never sees the device's identifier. */
    fun fromLabel(label: String?, connected: Boolean?): HookEvent? {
        if (label == null || !EventBuilder.validLabel(label)) return null
        if (connected == null) return null
        val kind = if (connected) SignalKind.AUDIO_CONNECTED else SignalKind.AUDIO_DISCONNECTED
        return HookEvent(kind, label = label)
    }

    fun connected(identifier: String?, at: String): List<HookEvent> {
        val label = identifier?.let { known[it] } ?: return emptyList()
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        val events = ArrayList<HookEvent>()
        val heldDisconnect = held.remove(label)
        if (heldDisconnect != null) {
            if (millis - heldDisconnect.millis <= 60_000L) return emptyList()
            events.add(
                HookEvent(SignalKind.AUDIO_DISCONNECTED, label = label, occurredAt = heldDisconnect.at),
            )
        }
        events.add(HookEvent(SignalKind.AUDIO_CONNECTED, label = label, occurredAt = at))
        return events
    }

    fun disconnected(identifier: String?, at: String): HookEvent? {
        val label = identifier?.let { known[it] } ?: return null
        val millis = Time.parseRfc3339(at) ?: return null
        if (!held.containsKey(label)) held[label] = HeldDisconnect(label, at, millis)
        return null
    }

    fun flush(at: String): List<HookEvent> {
        val now = Time.parseRfc3339(at) ?: return emptyList()
        val due = held.values.filter { now - it.millis > 60_000L }
            .sortedWith(compareBy<HeldDisconnect> { it.millis }.thenBy { it.label })
        for (entry in due) held.remove(entry.label)
        return due.map { HookEvent(SignalKind.AUDIO_DISCONNECTED, label = it.label, occurredAt = it.at) }
    }
}

/**
 * Time in a vehicle: a car, a bus, a train or a tram, all the same to the phone. The platform's own activity name
 * is an input only, and no event ever says what kind of vehicle it was. A segment counts once it reaches five
 * minutes; a stop of under three minutes joins one journey and three minutes or longer ends it. `journey.started`
 * carries the segment's true start and `journey.ended` its length in whole minutes, rounded down, 5 to 1440.
 *
 * Android reports a vehicle enter and exit (the Activity Recognition Transition API); iOS reports CMMotionActivity
 * samples, which is what [sample] takes. A sample the platform is unsure of changes nothing.
 */
class JourneyMapper {
    companion object {
        const val IN_VEHICLE = "in_vehicle"
        const val AUTOMOTIVE = "automotive"
        const val FIVE_MINUTES = 300_000L
        const val STOP_JOIN = 180_000L
    }

    private var active = false
    private var startAt: String? = null
    private var startMillis = 0L
    private var started = false
    private var stopAt: String? = null
    private var stopMillis = 0L

    /** iOS: one Core Motion activity sample. A low-confidence sample says nothing, so it changes nothing. */
    fun sample(activity: String?, confidence: String?, at: String): List<HookEvent> {
        if (confidence == "low") return emptyList()
        if (activity == IN_VEHICLE || activity == AUTOMOTIVE) return entered(at)
        return exited(at)
    }

    /** The vehicle segment entered at [at]. */
    fun entered(at: String): List<HookEvent> {
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        val stop = stopAt
        if (stop != null) {
            if (millis - stopMillis < STOP_JOIN) {
                stopAt = null
                active = true
                return maybeStart(at)
            }
            val events = ArrayList(finish())
            begin(at, millis)
            return events
        }
        if (active) return emptyList()
        begin(at, millis)
        return emptyList()
    }

    /** The vehicle segment exited at [at]. The journey is held for three minutes in case the vehicle resumes. */
    fun exited(at: String): List<HookEvent> {
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        if (!active) return emptyList()
        active = false
        stopAt = at
        stopMillis = millis
        return maybeStart(at)
    }

    /** [at] is the moment the app asked: a journey that has reached five minutes starts, and a stop ends. */
    fun flush(at: String): List<HookEvent> {
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        val events = ArrayList<HookEvent>()
        if (active && !started && millis - startMillis >= FIVE_MINUTES) {
            started = true
            events.add(HookEvent(SignalKind.JOURNEY_STARTED, occurredAt = startAt))
        }
        if (!active && stopAt != null && millis - stopMillis >= STOP_JOIN) {
            events.addAll(finish())
        }
        return events
    }

    private fun begin(at: String, millis: Long) {
        active = true
        startAt = at
        startMillis = millis
        started = false
        stopAt = null
    }

    private fun maybeStart(at: String): List<HookEvent> {
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        if (!started && millis - startMillis >= FIVE_MINUTES) {
            started = true
            return listOf(HookEvent(SignalKind.JOURNEY_STARTED, occurredAt = startAt))
        }
        return emptyList()
    }

    private fun finish(): List<HookEvent> {
        val events = ArrayList<HookEvent>()
        val stop = stopAt
        if (!started && stopMillis - startMillis >= FIVE_MINUTES) {
            started = true
            events.add(HookEvent(SignalKind.JOURNEY_STARTED, occurredAt = startAt))
        }
        if (started && stop != null) {
            val minutes = ((stopMillis - startMillis) / 60_000L).coerceIn(5L, 1440L).toInt()
            events.add(HookEvent(SignalKind.JOURNEY_ENDED, data = minuteData(minutes), occurredAt = stop))
        }
        active = false
        startAt = null
        started = false
        stopAt = null
        return events
    }
}

/**
 * Airplane mode, held for five minutes. An `on` is held: if it turns `off` within five minutes neither is sent; an
 * `on` still held after five minutes is sent (by [flush]) at the time it was turned on; an `off` with no flush in
 * between sends both, in order; an `off` with nothing held is sent straight away.
 */
class AirplaneMapper {
    companion object {
        const val HOLD_MILLIS = 300_000L
    }

    private var onAt: String? = null
    private var onMillis = 0L

    fun changed(state: String?, at: String): List<HookEvent> {
        if (state != "on" && state != "off") return emptyList()
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        if (state == "on") {
            if (onAt == null) {
                onAt = at
                onMillis = millis
            }
            return emptyList()
        }
        val held = onAt
        if (held == null) return listOf(event("off", at))
        onAt = null
        if (millis - onMillis <= HOLD_MILLIS) return emptyList()
        return listOf(event("on", held), event("off", at))
    }

    fun flush(at: String): List<HookEvent> {
        val millis = Time.parseRfc3339(at) ?: return emptyList()
        val held = onAt ?: return emptyList()
        if (millis - onMillis <= HOLD_MILLIS) return emptyList()
        onAt = null
        return listOf(event("on", held))
    }

    private fun event(state: String, at: String): HookEvent =
        HookEvent(SignalKind.AIRPLANE_CHANGED, data = listOf("state" to stringOf(state)), occurredAt = at)
}

/**
 * Recording one hook's event: the consent gate first, then the outbox with its own rules (contract section 6 and 7).
 * No hook may bypass this, which is what T3-02 holds: a family the user has not granted is never recorded, whatever
 * the platform reported.
 */
class Recorder(
    private val consent: Consent,
    private val outbox: Outbox,
    private val counters: Counters,
) {
    fun record(hook: HookEvent, eventId: String, occurredAt: String): Boolean {
        if (!consent.allows(hook.kind)) {
            counters.add("notRecordedNoGrant")
            return false
        }
        return outbox.record(SignalEvent(hook.kind, eventId, occurredAt, hook.label, hook.data))
    }
}
