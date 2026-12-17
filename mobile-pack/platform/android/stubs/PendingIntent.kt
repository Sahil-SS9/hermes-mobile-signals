// Stub. https://developer.android.com/reference/android/app/PendingIntent
package android.app

import android.content.Context
import android.content.Intent

// https://developer.android.com/reference/android/app/PendingIntent
abstract class PendingIntent {
    companion object {
        // https://developer.android.com/reference/android/app/PendingIntent#getBroadcast(android.content.Context,%20int,%20android.content.Intent,%20int)
        fun getBroadcast(context: Context, requestCode: Int, intent: Intent, flags: Int): PendingIntent =
            throw UnsupportedOperationException("stub")

        // https://developer.android.com/reference/android/app/PendingIntent#FLAG_UPDATE_CURRENT
        const val FLAG_UPDATE_CURRENT = 134217728

        // https://developer.android.com/reference/android/app/PendingIntent#FLAG_IMMUTABLE
        const val FLAG_IMMUTABLE = 67108864
    }
}
