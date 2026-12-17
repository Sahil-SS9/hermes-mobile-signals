// Stub. https://developer.android.com/reference/android/media/AudioDeviceInfo
package android.media

// https://developer.android.com/reference/android/media/AudioDeviceInfo
abstract class AudioDeviceInfo {
    // https://developer.android.com/reference/android/media/AudioDeviceInfo#getId()
    abstract fun getId(): Int

    // https://developer.android.com/reference/android/media/AudioDeviceInfo#getAddress()
    abstract fun getAddress(): String

    // https://developer.android.com/reference/android/media/AudioDeviceInfo#getType()
    abstract fun getType(): Int

    // https://developer.android.com/reference/android/media/AudioDeviceInfo#isSink()
    abstract fun isSink(): Boolean

    companion object {
        // https://developer.android.com/reference/android/media/AudioDeviceInfo#TYPE_BLUETOOTH_SCO
        const val TYPE_BLUETOOTH_SCO = 7

        // https://developer.android.com/reference/android/media/AudioDeviceInfo#TYPE_BLUETOOTH_A2DP
        const val TYPE_BLUETOOTH_A2DP = 8

        // https://developer.android.com/reference/android/media/AudioDeviceInfo#TYPE_BLE_HEADSET
        const val TYPE_BLE_HEADSET = 26
    }
}
