package ai.nousresearch.hermes.mobile.signals

/**
 * One event, in the shape the host is sent. The body is built here and nowhere else, so both cores send the same
 * bytes: five keys in the contract's order, and for a kind with data, its keys in the order the table lists them.
 */
class SignalEvent(
    val kind: SignalKind,
    val eventId: String,
    val occurredAt: String,
    val label: String?,
    val data: List<Pair<String, JsonValue>>,
) {
    fun dataValue(key: String): JsonValue? {
        for (entry in data) {
            if (entry.first == key) return entry.second
        }
        return null
    }

    fun dataInteger(key: String): Long? = (dataValue(key) as? JsonValue.Num)?.integerOrNull()

    fun dataString(key: String): String? = (dataValue(key) as? JsonValue.Str)?.value

    /** The body as a value, in the contract's order. */
    fun body(): JsonValue.Obj = obj(
        "kind" to stringOf(kind.wire),
        "event_id" to stringOf(eventId),
        "occurred_at" to stringOf(occurredAt),
        "label" to (label?.let { stringOf(it) } ?: JsonValue.Null),
        "data" to JsonValue.Obj(kind.dataKeys.map { key -> key to (dataValue(key) ?: JsonValue.Null) }),
    )

    /** The body as the bytes that go on the wire. */
    fun bodyJson(): String = Json.write(body())

    /** When the system reported it, for ordering the outbox. */
    fun occurredAtMillis(): Long = Time.parseRfc3339(occurredAt) ?: 0L

    override fun toString(): String = bodyJson()
}
