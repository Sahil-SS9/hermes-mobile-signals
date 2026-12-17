// Stub. https://developer.android.com/reference/android/media/AudioManager
package android.media

import android.os.Handler

// https://developer.android.com/reference/android/media/AudioManager
abstract class AudioManager {
    // https://developer.android.com/reference/android/media/AudioManager#registerAudioDeviceCallback(android.media.AudioDeviceCallback,%20android.os.Handler)
    abstract fun registerAudioDeviceCallback(callback: AudioDeviceCallback?, handler: Handler?)

    // https://developer.android.com/reference/android/media/AudioManager#unregisterAudioDeviceCallback(android.media.AudioDeviceCallback)
    abstract fun unregisterAudioDeviceCallback(callback: AudioDeviceCallback?)

    // https://developer.android.com/reference/android/media/AudioManager#getDevices(int)
    abstract fun getDevices(flags: Int): Array<AudioDeviceInfo>

    companion object {
        // https://developer.android.com/reference/android/media/AudioManager#GET_DEVICES_OUTPUTS
        const val GET_DEVICES_OUTPUTS = 2
    }
}
