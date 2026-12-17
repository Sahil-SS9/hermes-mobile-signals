package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.DriveMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import androidx.car.app.connection.CarConnection
import androidx.lifecycle.Observer

/**
 * The car connection observer: [CarConnection]'s LiveData reports the current connection
 * type; only a change between connected and not connected is a drive start or end, never the first value the
 * LiveData hands over while the app is starting.
 *
 * https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection
 * https://developer.android.com/reference/kotlin/androidx/lifecycle/LiveData
 */
class DriveHook(
    private val recorder: Recorder,
    private val now: () -> String,
    private val newId: () -> String,
    private val connection: CarConnection,
) {
    private var lastType: Int? = null

    // https://developer.android.com/reference/kotlin/androidx/lifecycle/LiveData#observeForever(androidx.lifecycle.Observer)
    fun observe() {
        connection.type.observeForever(object : Observer<Int> {
            // https://developer.android.com/reference/kotlin/androidx/lifecycle/Observer#onChanged(T)
            override fun onChanged(value: Int) {
                onConnectionType(value)
            }
        })
    }

    // https://developer.android.com/reference/kotlin/androidx/car/app/connection/CarConnection#getType()
    private fun onConnectionType(type: Int) {
        val previous = lastType
        lastType = type
        if (previous == type) return
        val connected = type != CarConnection.CONNECTION_TYPE_NOT_CONNECTED
        if (previous == null && !connected) return
        val event = DriveMapper.fromCarConnection(connected)
        recorder.record(event, newId(), now())
    }
}
