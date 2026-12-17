package ai.nousresearch.hermes.mobile.signals

/** The phone's own clock, injected so a test can stand anywhere in time. */
fun interface Clock {
    fun nowMillis(): Long
}

/** The one request the core makes, as bytes, so a test can compare them exactly. */
class SignalRequest(
    val method: String,
    val path: String,
    val headers: Map<String, String>,
    val body: String,
)

/** What came back: an HTTP status, the parsed body when there was one, and a Retry-After when the host sent one. */
class SignalResponse(
    val status: Int,
    val body: JsonValue? = null,
    val retryAfterSeconds: Long? = null,
)

fun interface HttpFunction {
    fun send(request: SignalRequest): SignalResponse
}

/** One send, as the sender saw it: what went, when, what came back and what the outbox did about it. */
class SendOutcome(
    val eventId: String,
    val atMillis: Long,
    val status: Int,
    val action: Action,
)

/**
 * The sender (APP-CONTRACT-SIGNALS.md sections 5, 7 and 8): one request at a time, in the order things happened,
 * with the ladder and its jitter between failures, and every answer applied to the outbox.
 */
class Sender(
    private val outbox: Outbox,
    private val consent: Consent,
    private val http: HttpFunction,
    private val clock: Clock,
    seed: ULong,
    private val counters: Counters,
    private val deviceId: String = "phone",
    private val token: String = "",
) {
    private val generator = SplitMix64(seed)
    private var sending = false
    private var online = true

    var failures: Int = 0
        private set

    var nextAttemptMillis: Long = clock.nowMillis()
        private set

    var paused: Boolean = false
        private set

    /** Records an event, and tries at once rather than waiting out whatever backoff was running. */
    fun record(event: SignalEvent): Boolean {
        val recorded = outbox.record(event)
        if (recorded && !paused) nextAttemptMillis = clock.nowMillis()
        return recorded
    }

    /**
     * Sends until there is nothing more to send right now. Returns at once when paused, when there is no network,
     * or when a send is already in flight: that last rule is what stops two sends overlapping when an event is
     * recorded from inside an HTTP call.
     */
    fun pump(): List<SendOutcome> {
        if (paused || !online || sending) return emptyList()
        val outcomes = ArrayList<SendOutcome>()
        sending = true
        try {
            var steps = 0
            while (true) {
                if (steps++ >= PUMP_LIMIT) throw IllegalStateException("a pump did not settle")
                outbox.sweep()
                val now = clock.nowMillis()
                if (now < nextAttemptMillis) break
                val head = outbox.nextSendable() ?: break
                val response = try {
                    http.send(request(head.event))
                } catch (failure: Exception) {
                    SignalResponse(Answers.NO_NETWORK)
                }
                val action = apply(head, response, now)
                outcomes.add(SendOutcome(head.event.eventId, now, response.status, action))
                if (paused) break
                if (clock.nowMillis() < nextAttemptMillis) break
            }
        } finally {
            sending = false
        }
        return outcomes
    }

    private fun apply(head: Queued, response: SignalResponse, now: Long): Action {
        val action = Answers.decide(response.status, response.body, response.retryAfterSeconds, head.event.kind)
        when (action) {
            Action.DELETE -> {
                outbox.remove(head)
                counters.add("accepted")
                succeed(now)
            }
            Action.DELETE_DUPLICATE -> {
                outbox.remove(head)
                counters.add("duplicate")
                succeed(now)
            }
            Action.DELETE_REJECTED -> {
                outbox.remove(head)
                counters.add("rejected")
                succeed(now)
            }
            Action.DELETE_FAMILY -> {
                val family = head.event.kind.family
                counters.add("grantDropped", outbox.removeFamily(family))
                consent.revoke(family)
                succeed(now)
            }
            Action.STOP_PAIRING -> {
                paused = true
                counters.add("pairingRefused")
            }
            Action.HOLD -> {
                outbox.hold(head)
                counters.add("held")
                nextAttemptMillis = now
            }
            Action.RETRY_AFTER -> {
                failures += 1
                val wait = response.retryAfterSeconds
                nextAttemptMillis = if (wait == null) now + Backoff.delayMillis(generator, failures) else now + wait * 1000
            }
            Action.RETRY_BACKOFF -> {
                failures += 1
                counters.add("failed")
                nextAttemptMillis = now + Backoff.delayMillis(generator, failures)
            }
        }
        return action
    }

    private fun succeed(now: Long) {
        failures = 0
        nextAttemptMillis = now
    }

    private fun request(event: SignalEvent): SignalRequest = SignalRequest(
        method = "POST",
        path = "/devices/$deviceId/events",
        headers = mapOf(
            "X-Hermes-Mobile-Device-Token" to token,
            "Content-Type" to "application/json",
        ),
        body = event.bodyJson(),
    )

    /** The phone has a network again (or has lost it). Coming back tries at once, without resetting the ladder. */
    fun setOnline(onlineNow: Boolean) {
        online = onlineNow
        if (onlineNow && !paused) nextAttemptMillis = clock.nowMillis()
    }

    fun onForeground() {
        if (!paused) nextAttemptMillis = clock.nowMillis()
    }

    fun onNewEvent() {
        if (!paused) nextAttemptMillis = clock.nowMillis()
    }

    /** The place a held event belongs to has been confirmed, so that event may go now. */
    fun onPlaceConfirmed() {
        outbox.releaseHolds()
        if (!paused) nextAttemptMillis = clock.nowMillis()
    }

    /** The user paired the phone again after a refused token. */
    fun resumeAfterPairing() {
        paused = false
        failures = 0
        nextAttemptMillis = clock.nowMillis()
    }

    companion object {
        const val PUMP_LIMIT = 1000
    }
}
