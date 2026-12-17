// Stub. Only what the glue uses, never shipped: it exists so kotlinc can type the glue against the real signatures.
package android.content

// https://developer.android.com/reference/android/content/Intent
open class Intent {
    // https://developer.android.com/reference/android/content/Intent#Intent()
    constructor()

    // https://developer.android.com/reference/android/content/Intent#Intent(android.content.Context,%20java.lang.Class%3C%3F%3E)
    constructor(context: Context?, cls: Class<*>?) : this()

    // https://developer.android.com/reference/android/content/Intent#getAction()
    open fun getAction(): String? = null

    companion object {
        // https://developer.android.com/reference/android/content/Intent#ACTION_POWER_CONNECTED
        const val ACTION_POWER_CONNECTED = "android.intent.action.ACTION_POWER_CONNECTED"

        // https://developer.android.com/reference/android/content/Intent#ACTION_POWER_DISCONNECTED
        const val ACTION_POWER_DISCONNECTED = "android.intent.action.ACTION_POWER_DISCONNECTED"

        // https://developer.android.com/reference/android/content/Intent#ACTION_USER_PRESENT
        const val ACTION_USER_PRESENT = "android.intent.action.USER_PRESENT"

        // https://developer.android.com/reference/android/content/Intent#ACTION_NDEF_DISCOVERED
        const val ACTION_NDEF_DISCOVERED = "android.nfc.action.NDEF_DISCOVERED"

        // https://developer.android.com/reference/android/content/Intent#ACTION_AIRPLANE_MODE_CHANGED
        const val ACTION_AIRPLANE_MODE_CHANGED = "android.intent.action.AIRPLANE_MODE"
    }
}
