package ai.nousresearch.hermes.mobile.signals

/**
 * Everything the core dropped or sent, by name, so the settings screen can say why a signal stopped arriving
 * without a log (APP-CONTRACT-SIGNALS.md section 8.4).
 */
class Counters {
    private val values = LinkedHashMap<String, Int>()

    init {
        for (key in KEYS) values[key] = 0
    }

    fun add(key: String, by: Int = 1) {
        values[key] = (values[key] ?: 0) + by
    }

    fun of(key: String): Int = values[key] ?: 0

    fun snapshot(): Map<String, Int> = LinkedHashMap(values)

    fun asJson(): JsonValue.Obj = JsonValue.Obj(KEYS.map { key -> key to numOf(of(key).toLong()) })

    companion object {
        val KEYS = listOf(
            "accepted",
            "duplicate",
            "rejected",
            "grantDropped",
            "rateLimited",
            "droppedOld",
            "droppedFull",
            "pairingRefused",
            "failed",
            "held",
            "notRecordedNoGrant",
            "recorded",
        )
    }
}
