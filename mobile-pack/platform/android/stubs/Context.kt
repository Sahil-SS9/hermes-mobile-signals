// Stub. https://developer.android.com/reference/android/content/Context
package android.content

// https://developer.android.com/reference/android/content/Context
abstract class Context {
    // https://developer.android.com/reference/android/content/Context#registerReceiver(android.content.BroadcastReceiver,%20android.content.IntentFilter)
    abstract fun registerReceiver(receiver: BroadcastReceiver?, filter: IntentFilter?): Intent?

    // https://developer.android.com/reference/android/content/Context#unregisterReceiver(android.content.BroadcastReceiver)
    abstract fun unregisterReceiver(receiver: BroadcastReceiver?)

    // https://developer.android.com/reference/android/content/Context#getSystemService(java.lang.String)
    abstract fun getSystemService(name: String): Any?

    // https://developer.android.com/reference/android/content/Context#getContentResolver()
    abstract fun getContentResolver(): ContentResolver

    companion object {
        // https://developer.android.com/reference/android/content/Context#AUDIO_SERVICE
        const val AUDIO_SERVICE = "audio"

        // https://developer.android.com/reference/android/content/Context#NOTIFICATION_SERVICE
        const val NOTIFICATION_SERVICE = "notification"
    }
}
