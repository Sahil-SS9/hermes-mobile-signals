// Stub. https://developer.android.com/reference/android/provider/Settings.Global
package android.provider

import android.content.ContentResolver

// https://developer.android.com/reference/android/provider/Settings
class Settings private constructor() {
    // https://developer.android.com/reference/android/provider/Settings.Global
    object Global {
        // https://developer.android.com/reference/android/provider/Settings.Global#AIRPLANE_MODE_ON
        const val AIRPLANE_MODE_ON = "airplane_mode_on"

        // https://developer.android.com/reference/android/provider/Settings.Global#getInt(android.content.ContentResolver,%20java.lang.String,%20int)
        fun getInt(resolver: ContentResolver, name: String, def: Int): Int = def
    }
}
