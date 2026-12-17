package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.FocusMapper
import ai.nousresearch.hermes.mobile.signals.HookEvent
import ai.nousresearch.hermes.mobile.signals.Recorder
import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter

/**
 * The focus observer. Android has no per-mode broadcast: the system broadcasts
 * `ACTION_INTERRUPTION_FILTER_CHANGED` when its interruption filter changes, and `getCurrentInterruptionFilter()`
 * says what it is now. The filter is the key into the user's list of modes they chose to share; the label is the
 * only thing that reaches an event.
 *
 * The docs say the broadcast is only sent to receivers registered at runtime, and from Android 10 only to packages
 * granted Do Not Disturb access: a manifest receiver never sees it, and a receiver registered by a stopped process
 * sees nothing while the process is not alive. Whether the app is alive is the app's problem, not this file's.
 *
 * https://developer.android.com/reference/android/app/NotificationManager#ACTION_INTERRUPTION_FILTER_CHANGED
 * https://developer.android.com/reference/android/app/NotificationManager#getCurrentInterruptionFilter()
 * https://developer.android.com/reference/android/app/NotificationManager#isNotificationPolicyAccessGranted()
 * https://developer.android.com/reference/android/content/Context#registerReceiver(android.content.BroadcastReceiver,%20android.content.IntentFilter)
 */
class FocusHook(
    private val recorder: Recorder,
    private val now: () -> String,
    private val newId: () -> String,
    private val mapper: FocusMapper,
    private val context: Context,
) {
    private var receiver: BroadcastReceiver? = null

    fun start() {
        val notifications = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        val broadcast = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                if (intent?.getAction() != NotificationManager.ACTION_INTERRUPTION_FILTER_CHANGED) return
                val identifier = when (notifications.getCurrentInterruptionFilter()) {
                    NotificationManager.INTERRUPTION_FILTER_ALL -> ALL
                    NotificationManager.INTERRUPTION_FILTER_PRIORITY -> PRIORITY
                    NotificationManager.INTERRUPTION_FILTER_NONE -> NONE
                    NotificationManager.INTERRUPTION_FILTER_ALARMS -> ALARMS
                    else -> return
                }
                // The normal filter is a mode turned off; anything else is a mode the user chose to share, on.
                val state = if (identifier == ALL) "off" else "on"
                for (hook in mapper.changed(identifier, state, now())) record(hook)
            }
        }
        context.registerReceiver(broadcast, IntentFilter(NotificationManager.ACTION_INTERRUPTION_FILTER_CHANGED))
        receiver = broadcast
    }

    fun stop() {
        val broadcast = receiver ?: return
        context.unregisterReceiver(broadcast)
        receiver = null
    }

    /**
     * Ask for the state once, for a process that has just started: a broadcast that arrived while it was not alive
     * was never delivered. The app's own startup calls this after the user has granted Do Not Disturb access.
     */
    fun current() {
        val notifications = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        if (!notifications.isNotificationPolicyAccessGranted()) return
        val identifier = when (notifications.getCurrentInterruptionFilter()) {
            NotificationManager.INTERRUPTION_FILTER_ALL -> ALL
            NotificationManager.INTERRUPTION_FILTER_PRIORITY -> PRIORITY
            NotificationManager.INTERRUPTION_FILTER_NONE -> NONE
            NotificationManager.INTERRUPTION_FILTER_ALARMS -> ALARMS
            else -> return
        }
        val state = if (identifier == ALL) "off" else "on"
        for (hook in mapper.changed(identifier, state, now())) record(hook)
    }

    private fun record(hook: HookEvent) {
        recorder.record(hook, newId(), hook.occurredAt ?: now())
    }

    companion object {
        /** The keys the user's own list of modes is kept by: the interruption filter, never a system mode name. */
        const val ALL = "interruption.all"
        const val PRIORITY = "interruption.priority"
        const val NONE = "interruption.none"
        const val ALARMS = "interruption.alarms"
    }
}
