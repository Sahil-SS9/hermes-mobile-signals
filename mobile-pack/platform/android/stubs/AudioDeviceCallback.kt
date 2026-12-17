// Stub. https://developer.android.com/reference/android/media/AudioDeviceCallback
package android.media

// https://developer.android.com/reference/android/media/AudioDeviceCallback
abstract class AudioDeviceCallback {
    // https://developer.android.com/reference/android/media/AudioDeviceCallback#onAudioDevicesAdded(android.media.AudioDeviceInfo[])
    open fun onAudioDevicesAdded(addedDevices: Array<AudioDeviceInfo>) {}

    // https://developer.android.com/reference/android/media/AudioDeviceCallback#onAudioDevicesRemoved(android.media.AudioDeviceInfo[])
    open fun onAudioDevicesRemoved(removedDevices: Array<AudioDeviceInfo>) {}
}
