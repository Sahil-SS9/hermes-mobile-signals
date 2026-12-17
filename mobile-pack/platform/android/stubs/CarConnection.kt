// Stub. https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection
package androidx.car.app.connection

import android.content.Context
import androidx.lifecycle.LiveData

// https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection
class CarConnection(context: Context) {
    // https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection#getType()
    val type: LiveData<Int> = throw UnsupportedOperationException("stub")

    companion object {
        // https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection#CONNECTION_TYPE_NOT_CONNECTED
        const val CONNECTION_TYPE_NOT_CONNECTED = 0

        // https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection#CONNECTION_TYPE_NATIVE
        const val CONNECTION_TYPE_NATIVE = 1

        // https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection#CONNECTION_TYPE_PROJECTION
        const val CONNECTION_TYPE_PROJECTION = 2
    }
}
