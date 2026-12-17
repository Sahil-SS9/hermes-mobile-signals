package ai.nousresearch.hermes.mobile.signals

/** What the outbox does with one answer (APP-CONTRACT-SIGNALS.md section 5). */
enum class Action(val wire: String) {
    DELETE("delete"),
    DELETE_DUPLICATE("delete_duplicate"),
    DELETE_REJECTED("delete_rejected"),
    DELETE_FAMILY("delete_family"),
    STOP_PAIRING("stop_pairing"),
    HOLD("hold"),
    RETRY_AFTER("retry_after"),
    RETRY_BACKOFF("retry_backoff"),
}

object Answers {
    const val NO_NETWORK = 0

    fun decide(status: Int, body: JsonValue?, retryAfterSeconds: Long?, kind: SignalKind): Action {
        when (status) {
            200 -> {
                val answer = body as? JsonValue.Obj ?: return Action.RETRY_BACKOFF
                return when (answer.string("status")) {
                    "accepted" ->
                        if (answer.bool("duplicate") == true) Action.DELETE_DUPLICATE else Action.DELETE
                    "duplicate" -> Action.DELETE_DUPLICATE
                    else -> Action.RETRY_BACKOFF
                }
            }
            422 -> return Action.DELETE_REJECTED
            403 -> return Action.DELETE_FAMILY
            401 -> return Action.STOP_PAIRING
            409 -> {
                val reason = (body as? JsonValue.Obj)?.string("reason")
                val aPlace = kind.wire.startsWith("place.")
                return if (aPlace && reason == "not_confirmed") Action.HOLD else Action.RETRY_BACKOFF
            }
            429 -> return if (retryAfterSeconds != null) Action.RETRY_AFTER else Action.RETRY_BACKOFF
            else -> return Action.RETRY_BACKOFF
        }
    }
}
