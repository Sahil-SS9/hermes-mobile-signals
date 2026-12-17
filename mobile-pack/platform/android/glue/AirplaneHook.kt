package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.AirplaneMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.provider.Settings

/**
 * Airplane mode. The system broadcasts `ACTION_AIRPLANE_MODE_CHANGED` when the user
 * switches airplane mode on or off, and `Settings.Global.AIRPLANE_MODE_ON` is the setting the broadcast reflects:
 * the broadcast says *when* and the setting says *what*, so this reads the setting and never trusts an extra.
 *
 * The docs do not exempt `ACTION_AIRPLANE_MODE_CHANGED` from the Android 8.0 rule that a manifest-declared receiver
 * cannot hear implicit broadcasts, so this receiver is registered at runtime, the way the focus hook's is: it hears
 * a change only while the app's process is alive. Whether the app is alive is the app's problem, not this file's.
 *
 * https://developer.android.com/reference/android/content/Intent#ACTION_AIRPLANE_MODE_CHANGED
 * https://developer.android.com/reference/android/provider/Settings.Global#AIRPLANE_MODE_ON
 * https://developer.android.com/reference/android/provider/Settings.Global#getInt(android.content.ContentResolver,%20java.lang.String,%20int)
 * https://developer.android.com/develop/background-work/background-tasks/broadcasts/broadcast-exceptions
 */
class AirplaneHook(
    private val recorder: Recorder,
    private val now: () -> String,
    private val newId: () -> String,
) {
    private val mapper = AirplaneMapper()
    private var receiver: BroadcastReceiver? = null

    fun start(context: Context) {
        if (receiver != null) return
        val broadcast = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                if (intent?.getAction() != Intent.ACTION_AIRPLANE_MODE_CHANGED) return
                if (context != null) changed(context)
            }
        }
        context.registerReceiver(broadcast, IntentFilter(Intent.ACTION_AIRPLANE_MODE_CHANGED))
        receiver = broadcast
    }

    fun stop(context: Context) {
        val broadcast = receiver ?: return
        context.unregisterReceiver(broadcast)
        receiver = null
    }

    /** Call periodically so an `on` still held after five minutes is sent. */
    fun tick() {
        for (hook in mapper.flush(now())) recorder.record(hook, newId(), hook.occurredAt ?: now())
    }

    private fun changed(context: Context) {
        val on = Settings.Global.getInt(context.getContentResolver(), Settings.Global.AIRPLANE_MODE_ON, 0) != 0
        val state = if (on) "on" else "off"
        for (hook in mapper.changed(state, now())) recorder.record(hook, newId(), hook.occurredAt ?: now())
    }
}
