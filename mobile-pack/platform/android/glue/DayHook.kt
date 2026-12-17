package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.DayMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter

/**
 * The start of the day, as Android can know it: there is no "day started" broadcast, so the app registers for the
 * user-present broadcast at runtime and keeps its own note of whether this is the first one since local midnight.
 * That note is the only state this hook has, and it is the app's, not this file's.
 *
 * https://developer.android.com/reference/android/content/Intent#ACTION_USER_PRESENT
 * https://developer.android.com/reference/android/content/Context#registerReceiver(android.content.BroadcastReceiver,%20android.content.IntentFilter)
 */
class DayHook(private val recorder: Recorder, private val now: () -> String, private val newId: () -> String) {
    fun register(context: Context) {
        context.registerReceiver(DayReceiver(this), IntentFilter(Intent.ACTION_USER_PRESENT))
    }

    fun onUnlock(firstOfDay: Boolean) {
        val event = DayMapper.fromUnlock(firstOfDay) ?: return
        recorder.record(event, newId(), now())
    }
}

class DayReceiver(
    private val hook: DayHook,
) : BroadcastReceiver() {
    override fun onReceive(context: Context?, intent: Intent?) {
        if (intent?.getAction() != Intent.ACTION_USER_PRESENT) return
        hook.onUnlock(FirstUnlockTracker.isFirstToday())
    }
}

/** The app's own note of the first unlock of the local day; a real app keeps this in its preferences. */
object FirstUnlockTracker {
    fun isFirstToday(): Boolean = false
}
