// Stub. The Activity Recognition Transition API lives in Google Play services; the guide at developer.android.com
// documents every class and constant below:
// https://developer.android.com/develop/sensors-and-location/location/transitions
package com.google.android.gms.location

import android.app.PendingIntent
import android.content.Context
import com.google.android.gms.tasks.Task

// https://developer.android.com/develop/sensors-and-location/location/transitions
class DetectedActivity private constructor() {
    companion object {
        // https://developer.android.com/develop/sensors-and-location/location/transitions
        const val IN_VEHICLE = 0
    }
}

// https://developer.android.com/develop/sensors-and-location/location/transitions
class ActivityTransition private constructor() {
    // https://developer.android.com/develop/sensors-and-location/location/transitions
    class Builder {
        // https://developer.android.com/develop/sensors-and-location/location/transitions
        fun setActivityType(activityType: Int): Builder = this

        // https://developer.android.com/develop/sensors-and-location/location/transitions
        fun setActivityTransition(transition: Int): Builder = this

        // https://developer.android.com/develop/sensors-and-location/location/transitions
        fun build(): ActivityTransition = ActivityTransition()
    }

    companion object {
        // https://developer.android.com/develop/sensors-and-location/location/transitions
        const val ACTIVITY_TRANSITION_ENTER = 0

        // https://developer.android.com/develop/sensors-and-location/location/transitions
        const val ACTIVITY_TRANSITION_EXIT = 1
    }
}

// https://developer.android.com/develop/sensors-and-location/location/transitions
class ActivityTransitionRequest(val transitions: List<ActivityTransition>)

// https://developer.android.com/develop/sensors-and-location/location/transitions
class ActivityTransitionEvent(
    private val activityType: Int,
    private val transitionType: Int,
    private val elapsedRealTimeNanos: Long,
) {
    // https://developer.android.com/develop/sensors-and-location/location/transitions
    fun getActivityType(): Int = activityType

    // https://developer.android.com/develop/sensors-and-location/location/transitions
    fun getTransitionType(): Int = transitionType

    // https://developer.android.com/develop/sensors-and-location/location/transitions
    fun getElapsedRealTimeNanos(): Long = elapsedRealTimeNanos
}

// https://developer.android.com/develop/sensors-and-location/location/transitions
class ActivityTransitionResult(val transitionEvents: List<ActivityTransitionEvent>) {
    companion object {
        // https://developer.android.com/develop/sensors-and-location/location/transitions
        fun hasResult(intent: android.content.Intent?): Boolean = false

        // https://developer.android.com/develop/sensors-and-location/location/transitions
        fun extractResult(intent: android.content.Intent?): ActivityTransitionResult? = null
    }
}

// https://developer.android.com/develop/sensors-and-location/location/transitions
object ActivityRecognition {
    // https://developer.android.com/develop/sensors-and-location/location/transitions
    fun getClient(context: Context): ActivityRecognitionClient = throw UnsupportedOperationException("stub")
}

// https://developer.android.com/develop/sensors-and-location/location/transitions
class ActivityRecognitionClient {
    // https://developer.android.com/develop/sensors-and-location/location/transitions
    fun requestActivityTransitionUpdates(
        request: ActivityTransitionRequest,
        pendingIntent: PendingIntent,
    ): Task<Unit> = throw UnsupportedOperationException("stub")

    // https://developer.android.com/develop/sensors-and-location/location/transitions
    fun removeActivityTransitionUpdates(pendingIntent: PendingIntent): Task<Unit> =
        throw UnsupportedOperationException("stub")
}
