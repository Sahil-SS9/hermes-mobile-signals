package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.JourneyMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import ai.nousresearch.hermes.mobile.signals.Time
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import com.google.android.gms.location.ActivityRecognition
import com.google.android.gms.location.ActivityRecognitionClient
import com.google.android.gms.location.ActivityTransition
import com.google.android.gms.location.ActivityTransitionRequest
import com.google.android.gms.location.ActivityTransitionResult
import com.google.android.gms.location.DetectedActivity

/**
 * Journeys. The Activity Recognition Transition API says when the user enters and leaves
 * a vehicle, and says nothing about what kind of vehicle it was: the phone cannot tell a car from a bus, a train or
 * a tram, and the contract forbids it from claiming to. The activity type is compared with the same constant and
 * never becomes part of an event.
 *
 * The API needs the `ACTIVITY_RECOGNITION` runtime permission on Android 10 and later (and the
 * `com.google.android.gms.permission.ACTIVITY_RECOGNITION` manifest permission on older versions). NOTES.md records
 * the store question that raises, which is much smaller than background location's.
 *
 * The callback is a broadcast the app's own PendingIntent names, so a manifest receiver is allowed for it. Each
 * event carries the elapsed real time since boot, which [wallClock] turns into the phone's wall clock: the journey's
 * true times are what the contract asks for.
 *
 * https://developer.android.com/develop/sensors-and-location/location/transitions
 * https://developer.android.com/reference/android/app/PendingIntent#getBroadcast(android.content.Context,%20int,%20android.content.Intent,%20int)
 * https://developer.android.com/reference/android/os/SystemClock#elapsedRealtimeNanos()
 * https://developer.android.com/reference/android/Manifest.permission#ACTIVITY_RECOGNITION
 */
class JourneyHook(
    private val recorder: Recorder,
    private val now: () -> String,
    private val newId: () -> String,
) {
    private val mapper = JourneyMapper()

    /** The two transitions to watch: into a vehicle, and out of it. */
    fun request(): ActivityTransitionRequest = ActivityTransitionRequest(
        listOf(
            ActivityTransition.Builder()
                .setActivityType(DetectedActivity.IN_VEHICLE)
                .setActivityTransition(ActivityTransition.ACTIVITY_TRANSITION_ENTER)
                .build(),
            ActivityTransition.Builder()
                .setActivityType(DetectedActivity.IN_VEHICLE)
                .setActivityTransition(ActivityTransition.ACTIVITY_TRANSITION_EXIT)
                .build(),
        ),
    )

    /**
     * The PendingIntent the platform answers on. It names this app's own receiver, so the manifest can declare that
     * receiver for it.
     *
     * https://developer.android.com/reference/android/content/Intent#Intent(android.content.Context,%20java.lang.Class%3C%3F%3E)
     * https://developer.android.com/reference/android/app/PendingIntent#FLAG_IMMUTABLE
     * https://developer.android.com/reference/android/app/PendingIntent#FLAG_UPDATE_CURRENT
     */
    fun pendingIntent(context: Context): PendingIntent = PendingIntent.getBroadcast(
        context,
        0,
        Intent(context, JourneyReceiver::class.java),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    /** Subscribe to the transitions. The caller has already asked for the runtime permission. */
    fun start(context: Context) {
        val client: ActivityRecognitionClient = ActivityRecognition.getClient(context)
        client.requestActivityTransitionUpdates(request(), pendingIntent(context))
    }

    fun stop(context: Context) {
        ActivityRecognition.getClient(context).removeActivityTransitionUpdates(pendingIntent(context))
    }

    /** One callback: the events arrive in the order they happened. */
    fun onReceive(intent: Intent?) {
        if (intent == null || !ActivityTransitionResult.hasResult(intent)) return
        val result = ActivityTransitionResult.extractResult(intent) ?: return
        for (event in result.transitionEvents) {
            val at = wallClock(event.getElapsedRealTimeNanos()) ?: now()
            val hooks = if (event.getTransitionType() == ActivityTransition.ACTIVITY_TRANSITION_ENTER) {
                mapper.entered(at)
            } else {
                mapper.exited(at)
            }
            for (hook in hooks) recorder.record(hook, newId(), hook.occurredAt ?: at)
        }
    }

    /** Call periodically so a journey that has reached five minutes starts, and a stop ends. */
    fun tick() {
        for (hook in mapper.flush(now())) recorder.record(hook, newId(), hook.occurredAt ?: now())
    }

    /**
     * The transition's time is elapsed real time since boot; the contract wants the phone's wall clock. The
     * difference between the two clocks now is the offset, so the event keeps the time it actually happened.
     */
    private fun wallClock(elapsedRealTimeNanos: Long): String? {
        val elapsedNow = SystemClock.elapsedRealtimeNanos()
        val wallNow = Time.parseRfc3339(now()) ?: return null
        val millis = wallNow - (elapsedNow - elapsedRealTimeNanos) / 1_000_000L
        return Time.formatRfc3339(millis)
    }
}

/** The receiver the manifest declares for the Transition API's PendingIntent. It holds a hook and nothing else. */
class JourneyReceiver(
    private val hook: JourneyHook,
) : BroadcastReceiver() {
    // https://developer.android.com/reference/android/content/BroadcastReceiver#onReceive(android.content.Context,%20android.content.Intent)
    override fun onReceive(context: Context?, intent: Intent?) {
        hook.onReceive(intent)
    }
}
