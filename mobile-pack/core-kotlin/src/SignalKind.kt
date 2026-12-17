package ai.nousresearch.hermes.mobile.signals

/**
 * The eleven kinds of the first set (APP-CONTRACT-SIGNALS.md section 4), each with the family it belongs to and
 * the data keys it is allowed to carry. A kind that is not in this table cannot be built at all.
 */
enum class SignalKind(
    val wire: String,
    val family: String,
    val feature: String,
    val labelRequired: Boolean,
    val dataKeys: List<String>,
) {
    POWER_CONNECTED("power.connected", "signals.power", "signals.power", false, emptyList()),
    POWER_DISCONNECTED("power.disconnected", "signals.power", "signals.power", false, emptyList()),
    DAY_STARTED("day.started", "signals.rhythm", "signals.rhythm", false, listOf("source")),
    SLEEP_ENDED("sleep.ended", "signals.health", "signals.health", false, listOf("minutes")),
    WORKOUT_ENDED("workout.ended", "signals.health", "signals.health", false, listOf("activity", "minutes")),
    MEAL_LOGGED("meal.logged", "signals.food", "signals.food", false, listOf("meal", "kcal_today")),
    NETWORK_JOINED("network.joined", "signals.network", "signals.network", true, emptyList()),
    NETWORK_LOST("network.lost", "signals.network", "signals.network", true, emptyList()),
    FOCUS_CHANGED("focus.changed", "signals.focus", "signals.focus", true, listOf("state")),
    AUDIO_CONNECTED("audio.connected", "signals.devices", "signals.devices", true, emptyList()),
    AUDIO_DISCONNECTED("audio.disconnected", "signals.devices", "signals.devices", true, emptyList()),
    JOURNEY_STARTED("journey.started", "signals.travel", "signals.travel", false, emptyList()),
    JOURNEY_ENDED("journey.ended", "signals.travel", "signals.travel", false, listOf("minutes")),
    AIRPLANE_CHANGED("airplane.changed", "signals.travel", "signals.travel", false, listOf("state")),
    DRIVE_STARTED("drive.started", "signals.driving", "signals.driving", false, emptyList()),
    DRIVE_ENDED("drive.ended", "signals.driving", "signals.driving", false, emptyList()),
    CHECKIN_TAPPED("checkin.tapped", "signals.taps", "signals.taps", true, emptyList()),
    TAG_TAPPED("tag.tapped", "signals.taps", "signals.taps", true, emptyList()),
    PLACE_ARRIVED("place.arrived", "location.geofence", "geofences", true, emptyList()),
    PLACE_LEFT("place.left", "location.geofence", "geofences", true, emptyList()),
    ;

    companion object {
        private val byWire: Map<String, SignalKind> = entries.associateBy { it.wire }

        fun fromWire(wire: String): SignalKind? = byWire[wire]
    }
}

/** The activities a workout may name, the sources a day may start from, and the states a focus mode has. */
object Allowed {
    val ACTIVITIES = listOf("run", "walk", "cycle", "swim", "strength", "hiit", "yoga", "other")
    val SOURCES = listOf("unlock", "alarm")
    val MEALS = listOf("breakfast", "lunch", "dinner", "snack", "unknown")
    val STATES = listOf("on", "off")
}
