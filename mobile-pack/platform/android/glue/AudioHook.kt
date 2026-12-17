package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.AudioMapper
import ai.nousresearch.hermes.mobile.signals.HookEvent
import ai.nousresearch.hermes.mobile.signals.Recorder
import android.content.Context
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager

/**
 * The audio-device observer. An `AudioDeviceCallback` on the audio manager says when a
 * device that can play audio is added or removed. The device's address is the key into the user's known list and
 * never becomes an event; the label is the only thing sent. Only Bluetooth outputs are looked at, because those
 * are the devices the user's list names.
 *
 * The address is read through `AudioDeviceInfo.getAddress()`. The reference page for that method does not itself
 * name a permission; the Bluetooth permissions guide makes `BLUETOOTH_CONNECT` (a runtime permission in the
 * "Nearby devices" group, Android 12 and later) the permission for talking to already-paired Bluetooth devices.
 * NOTES.md records what the store will ask about that.
 *
 * https://developer.android.com/reference/android/media/AudioManager#registerAudioDeviceCallback(android.media.AudioDeviceCallback,%20android.os.Handler)
 * https://developer.android.com/reference/android/media/AudioDeviceCallback#onAudioDevicesAdded(android.media.AudioDeviceInfo[])
 * https://developer.android.com/reference/android/media/AudioDeviceCallback#onAudioDevicesRemoved(android.media.AudioDeviceInfo[])
 * https://developer.android.com/reference/android/media/AudioDeviceInfo#getAddress()
 * https://developer.android.com/reference/android/media/AudioDeviceInfo#getType()
 * https://developer.android.com/reference/android/media/AudioManager#unregisterAudioDeviceCallback(android.media.AudioDeviceCallback)
 */
class AudioHook(
    private val recorder: Recorder,
    private val now: () -> String,
    private val newId: () -> String,
    private val mapper: AudioMapper,
    private val context: Context,
) {
    private var manager: AudioManager? = null
    private var callback: AudioDeviceCallback? = null

    fun start() {
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        val deviceCallback = object : AudioDeviceCallback() {
            override fun onAudioDevicesAdded(addedDevices: Array<AudioDeviceInfo>) {
                for (device in addedDevices) {
                    val identifier = bluetoothAddress(device) ?: continue
                    for (hook in mapper.connected(identifier, now())) record(hook)
                }
            }

            override fun onAudioDevicesRemoved(removedDevices: Array<AudioDeviceInfo>) {
                for (device in removedDevices) {
                    val identifier = bluetoothAddress(device) ?: continue
                    mapper.disconnected(identifier, now())
                }
            }
        }
        // A null handler means the callback runs on the main thread's looper.
        audio.registerAudioDeviceCallback(deviceCallback, null)
        manager = audio
        callback = deviceCallback
    }

    fun stop() {
        val deviceCallback = callback ?: return
        manager?.unregisterAudioDeviceCallback(deviceCallback)
        callback = null
    }

    /** Call periodically so a held disconnect is sent after its sixty seconds. */
    fun tick() {
        for (hook in mapper.flush(now())) record(hook)
    }

    /** The address of a Bluetooth output, or null for any other device. It is a key, never a payload. */
    private fun bluetoothAddress(device: AudioDeviceInfo): String? {
        if (!device.isSink()) return null
        when (device.getType()) {
            AudioDeviceInfo.TYPE_BLUETOOTH_A2DP,
            AudioDeviceInfo.TYPE_BLUETOOTH_SCO,
            AudioDeviceInfo.TYPE_BLE_HEADSET,
            -> {
                val address = device.getAddress()
                return if (address.isEmpty()) null else address
            }
            else -> return null
        }
    }

    private fun record(hook: HookEvent) {
        recorder.record(hook, newId(), hook.occurredAt ?: now())
    }
}
