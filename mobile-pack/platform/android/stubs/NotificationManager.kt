// Stub. https://developer.android.com/reference/android/app/NotificationManager
package android.app

// https://developer.android.com/reference/android/app/NotificationManager
abstract class NotificationManager {
    // https://developer.android.com/reference/android/app/NotificationManager#getCurrentInterruptionFilter()
    abstract fun getCurrentInterruptionFilter(): Int

    // https://developer.android.com/reference/android/app/NotificationManager#isNotificationPolicyAccessGranted()
    abstract fun isNotificationPolicyAccessGranted(): Boolean

    companion object {
        // https://developer.android.com/reference/android/app/NotificationManager#ACTION_INTERRUPTION_FILTER_CHANGED
        const val ACTION_INTERRUPTION_FILTER_CHANGED = "android.app.action.INTERRUPTION_FILTER_CHANGED"

        // https://developer.android.com/reference/android/app/NotificationManager#INTERRUPTION_FILTER_ALL
        const val INTERRUPTION_FILTER_ALL = 1

        // https://developer.android.com/reference/android/app/NotificationManager#INTERRUPTION_FILTER_PRIORITY
        const val INTERRUPTION_FILTER_PRIORITY = 2

        // https://developer.android.com/reference/android/app/NotificationManager#INTERRUPTION_FILTER_NONE
        const val INTERRUPTION_FILTER_NONE = 3

        // https://developer.android.com/reference/android/app/NotificationManager#INTERRUPTION_FILTER_ALARMS
        const val INTERRUPTION_FILTER_ALARMS = 4
    }
}
