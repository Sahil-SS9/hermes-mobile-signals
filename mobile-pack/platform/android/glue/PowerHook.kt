package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.PowerMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * The charger, as Android reports it: a manifest receiver for the two power broadcasts.
 *
 * The platform reports the battery level and the plug type with the broadcast; the contract has neither, so the
 * mapper is given them and the event leaves them out. Manifest registration is what lets the app hear this while
 * it is not running, which is the whole reason this hook is worth having.
 *
 * https://developer.android.com/reference/android/content/Intent#ACTION_POWER_CONNECTED
 * https://developer.android.com/reference/android/content/BroadcastReceiver
 */
class PowerHook(private val recorder: Recorder, private val now: () -> String, private val newId: () -> String) {
    fun onReceive(intent: Intent?) {
        val action = intent?.getAction() ?: return
        val event = PowerMapper.fromAction(action, null, null) ?: return
        recorder.record(event, newId(), now())
    }
}

/** The receiver the manifest declares. It holds a hook and nothing else. */
class PowerReceiver(
    private val hook: PowerHook,
) : BroadcastReceiver() {
    // https://developer.android.com/reference/android/content/BroadcastReceiver#onReceive(android.content.Context,%20android.content.Intent)
    override fun onReceive(context: Context?, intent: Intent?) {
        hook.onReceive(intent)
    }
}
