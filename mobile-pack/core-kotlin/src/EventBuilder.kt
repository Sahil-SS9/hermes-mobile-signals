package ai.nousresearch.hermes.mobile.signals

/** Either the event, or the name of the field to blame (APP-CONTRACT-SIGNALS.md section 8.2). */
sealed class BuildResult {
    class Accepted(val event: SignalEvent) : BuildResult()

    class Refused(val field: String) : BuildResult()
}

object EventBuilder {
    private val BODY_KEYS = listOf("kind", "event_id", "occurred_at", "label", "data")

    fun build(body: JsonValue?): BuildResult {
        val keys = body as? JsonValue.Obj ?: return BuildResult.Refused("body")
        for (key in BODY_KEYS) {
            if (!keys.has(key)) return BuildResult.Refused(key)
        }
        val kind = SignalKind.fromWire(keys.string("kind") ?: "") ?: return BuildResult.Refused("kind")
        for (key in keys.keys().sorted()) {
            if (key !in BODY_KEYS) return BuildResult.Refused(key)
        }
        val eventId = keys.get("event_id") as? JsonValue.Str ?: return BuildResult.Refused("event_id")
        if (!validUuid4(eventId.value)) return BuildResult.Refused("event_id")
        val occurredAt = keys.get("occurred_at") as? JsonValue.Str ?: return BuildResult.Refused("occurred_at")
        if (Time.parseRfc3339(occurredAt.value) == null) return BuildResult.Refused("occurred_at")
        val labelValue = keys.get("label")
        val label: String? = when {
            kind.labelRequired -> {
                val text = (labelValue as? JsonValue.Str)?.value ?: return BuildResult.Refused("label")
                if (!validLabel(text)) return BuildResult.Refused("label")
                text
            }
            labelValue is JsonValue.Null -> null
            else -> return BuildResult.Refused("label")
        }
        val data = keys.get("data") as? JsonValue.Obj ?: return BuildResult.Refused("data")
        for (key in data.keys().sorted()) {
            if (key !in kind.dataKeys) return BuildResult.Refused("data.$key")
        }
        for (key in kind.dataKeys) {
            if (!data.has(key)) return BuildResult.Refused("data.$key")
        }
        validateData(kind, data)?.let { return BuildResult.Refused(it) }
        return BuildResult.Accepted(
            SignalEvent(
                kind = kind,
                eventId = eventId.value,
                occurredAt = occurredAt.value,
                label = label,
                data = kind.dataKeys.map { key -> key to data.get(key)!! },
            ),
        )
    }

    private fun validateData(kind: SignalKind, data: JsonValue.Obj): String? = when (kind) {
        SignalKind.DAY_STARTED -> {
            val source = data.string("source")
            if (source == null || source !in Allowed.SOURCES) "data.source" else null
        }
        SignalKind.SLEEP_ENDED -> {
            val minutes = data.integer("minutes")
            if (minutes == null || minutes < 0 || minutes > 1440) "data.minutes" else null
        }
        SignalKind.WORKOUT_ENDED -> {
            val activity = data.string("activity")
            when {
                activity == null || activity !in Allowed.ACTIVITIES -> "data.activity"
                else -> {
                    val minutes = data.integer("minutes")
                    if (minutes == null || minutes < 1 || minutes > 600) "data.minutes" else null
                }
            }
        }
        SignalKind.MEAL_LOGGED -> {
            val meal = data.string("meal")
            when {
                meal == null || meal !in Allowed.MEALS -> "data.meal"
                else -> {
                    val kcal = data.get("kcal_today")
                    when {
                        kcal is JsonValue.Null -> null
                        else -> {
                            val value = kcal?.let { (it as? JsonValue.Num)?.integerOrNull() }
                            if (value == null || value < 0 || value > 20000) "data.kcal_today" else null
                        }
                    }
                }
            }
        }
        SignalKind.FOCUS_CHANGED -> {
            val state = data.string("state")
            if (state == null || state !in Allowed.STATES) "data.state" else null
        }
        SignalKind.JOURNEY_ENDED -> {
            val minutes = data.integer("minutes")
            if (minutes == null || minutes < 5 || minutes > 1440) "data.minutes" else null
        }
        SignalKind.AIRPLANE_CHANGED -> {
            val state = data.string("state")
            if (state == null || state !in Allowed.STATES) "data.state" else null
        }
        else -> null
    }

    fun validUuid4(text: String): Boolean {
        if (text.length != 36) return false
        if (text[8] != '-' || text[13] != '-' || text[18] != '-' || text[23] != '-') return false
        for (index in text.indices) {
            if (index in intArrayOf(8, 13, 18, 23)) continue
            if (text[index] !in '0'..'9' && text[index] !in 'a'..'f') return false
        }
        return text[14] == '4' && text[19] in "89ab"
    }

    fun validLabel(text: String): Boolean {
        if (text.isEmpty() || text.length > 32) return false
        val first = text[0]
        if (first !in 'a'..'z' && first !in '0'..'9') return false
        return text.all { it in 'a'..'z' || it in '0'..'9' || it == '-' }
    }
}
