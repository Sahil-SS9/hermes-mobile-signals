package ai.nousresearch.hermes.mobile.signals

/** Where the outbox lives between runs. The platform supplies its own; this is the one the tests use. */
interface OutboxStorage {
    fun load(): List<SignalEvent>

    fun save(events: List<SignalEvent>)
}

class InMemoryOutboxStorage : OutboxStorage {
    private var events: List<SignalEvent> = emptyList()

    override fun load(): List<SignalEvent> = events

    override fun save(events: List<SignalEvent>) {
        this.events = events
    }
}

class SenderConfig(
    val outboxLimit: Int = OUTBOX_LIMIT,
    val rateLimits: Map<String, Int> = DEFAULT_RATE_LIMITS,
) {
    companion object {
        const val OUTBOX_LIMIT = 500
        const val OLD_EVENT_MILLIS = 7L * 86400L * 1000L
        const val RATE_WINDOW_MILLIS = 3600L * 1000L
        val DEFAULT_RATE_LIMITS: Map<String, Int> = mapOf(
            "power.connected" to 30,
            "power.disconnected" to 30,
            "drive.started" to 20,
            "drive.ended" to 20,
            "checkin.tapped" to 60,
            "tag.tapped" to 60,
            "day.started" to 10,
            "sleep.ended" to 10,
            "workout.ended" to 10,
            "meal.logged" to 10,
            "network.joined" to 20,
            "network.lost" to 20,
            "focus.changed" to 20,
            "audio.connected" to 20,
            "audio.disconnected" to 20,
            "journey.started" to 20,
            "journey.ended" to 20,
            "airplane.changed" to 20,
            "place.arrived" to 10,
            "place.left" to 10,
        )
    }
}

/** One event waiting to be sent, and whether a place the host has not confirmed is holding it back. */
class Queued(val event: SignalEvent, val occurredMillis: Long) {
    var held: Boolean = false
}

/**
 * The queue and its rules (APP-CONTRACT-SIGNALS.md sections 6 and 7): nothing is recorded for a family the user
 * has not granted, nothing older than a week is kept, the noisiest kind gives way when the queue is full, and
 * every drop is counted.
 */
class Outbox(
    private val storage: OutboxStorage,
    private val consent: Consent,
    private val clock: Clock,
    private val counters: Counters,
    val config: SenderConfig = SenderConfig(),
) {
    private val queue = ArrayList<Queued>()
    private val recordedTimes = HashMap<String, MutableList<Long>>()

    init {
        for (event in storage.load()) queue.add(Queued(event, event.occurredAtMillis()))
        sort()
    }

    fun events(): List<Queued> = queue

    fun size(): Int = queue.size

    fun record(event: SignalEvent): Boolean {
        if (!consent.allows(event.kind)) {
            counters.add("notRecordedNoGrant")
            return false
        }
        sweep()
        val occurredMillis = event.occurredAtMillis()
        if (occurredMillis < clock.nowMillis() - SenderConfig.OLD_EVENT_MILLIS) {
            counters.add("droppedOld")
            return false
        }
        val times = recordedTimes.getOrPut(event.kind.wire) { ArrayList() }
        val cutoff = clock.nowMillis() - SenderConfig.RATE_WINDOW_MILLIS
        times.removeAll { it <= cutoff }
        val limit = config.rateLimits[event.kind.wire] ?: 10
        if (times.size >= limit) {
            counters.add("rateLimited")
            return false
        }
        if (queue.size >= config.outboxLimit) dropNoisiest()
        queue.add(Queued(event, occurredMillis))
        sort()
        times.add(clock.nowMillis())
        counters.add("recorded")
        persist()
        return true
    }

    /** Drops what is too old to send, counting each one. Runs before anything is sent and whenever an event arrives. */
    fun sweep() {
        val cutoff = clock.nowMillis() - SenderConfig.OLD_EVENT_MILLIS
        val kept = ArrayList<Queued>(queue.size)
        var dropped = 0
        for (queued in queue) {
            if (queued.occurredMillis < cutoff) {
                dropped++
            } else {
                kept.add(queued)
            }
        }
        if (dropped > 0) {
            counters.add("droppedOld", dropped)
            queue.clear()
            queue.addAll(kept)
            persist()
        }
    }

    /** The oldest event that is not held back, or null when everything waiting is. */
    fun nextSendable(): Queued? {
        for (queued in queue) {
            if (!queued.held) return queued
        }
        return null
    }

    fun remove(queued: Queued) {
        queue.removeAll { it === queued }
        persist()
    }

    fun hold(queued: Queued) {
        queued.held = true
    }

    fun releaseHolds() {
        for (queued in queue) queued.held = false
    }

    /** How many events of this family were queued: what a refused grant takes away. */
    fun removeFamily(family: String): Int {
        val before = queue.size
        queue.removeAll { it.event.kind.family == family }
        val removed = before - queue.size
        if (removed > 0) persist()
        return removed
    }

    private fun dropNoisiest() {
        val counts = LinkedHashMap<String, Int>()
        val oldest = LinkedHashMap<String, Long>()
        for (queued in queue) {
            val kind = queued.event.kind.wire
            counts[kind] = (counts[kind] ?: 0) + 1
            if (!oldest.containsKey(kind)) oldest[kind] = queued.occurredMillis
        }
        val noisiest = counts.keys.sortedWith(
            compareByDescending<String> { counts[it] ?: 0 }
                .thenBy { oldest[it] ?: 0L }
                .thenBy { it },
        ).first()
        val victim = queue.first { it.event.kind.wire == noisiest }
        queue.remove(victim)
        counters.add("droppedFull")
    }

    private fun sort() {
        queue.sortWith(compareBy({ it.occurredMillis }, { it.event.eventId }))
    }

    private fun persist() {
        storage.save(queue.map { it.event })
    }
}
