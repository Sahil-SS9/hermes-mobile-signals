package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.Recorder
import ai.nousresearch.hermes.mobile.signals.TapMapper
import android.content.Intent
import android.service.quicksettings.TileService

/**
 * A tap the user set up. The Quick Settings tile and the home-screen widget both end here, with the label the user
 * chose when they set the tile up; the label is theirs and never a device name.
 *
 * https://developer.android.com/reference/android/service/quicksettings/TileService
 * https://developer.android.com/reference/android/service/quicksettings/TileService#onClick()
 */
class CheckinHook(private val recorder: Recorder, private val now: () -> String, private val newId: () -> String) {
    fun onTile(label: String?) {
        val event = TapMapper.fromTile(label) ?: return
        recorder.record(event, newId(), now())
    }

    /**
     * An NFC tag, as the record the user wrote on it. Android hands over the tag's serial too; this hook never sees
     * it, because the label comes from the tag's own NDEF record and nothing else.
     *
     * https://developer.android.com/reference/android/content/Intent#ACTION_NDEF_DISCOVERED
     */
    fun onTag(label: String?) {
        val event = TapMapper.fromTag(label) ?: return
        recorder.record(event, newId(), now())
    }

    fun onNdef(intent: Intent?, label: String?) {
        if (intent?.getAction() != Intent.ACTION_NDEF_DISCOVERED) return
        onTag(label)
    }
}

/** The tile the user adds in Quick Settings. */
class CheckinTile(
    private val hook: CheckinHook,
    private val label: String?,
) : TileService() {
    // https://developer.android.com/reference/android/service/quicksettings/TileService#onClick()
    override fun onClick() {
        hook.onTile(label)
    }
}
