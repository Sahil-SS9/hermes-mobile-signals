package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.HookEvent
import ai.nousresearch.hermes.mobile.signals.NetworkMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.wifi.WifiInfo

/**
 * The known-network observer. The callback asks for location information, which is what
 * makes the Wi-Fi identifier available; the callback and the permission are cited in NOTES.md. The identifier is
 * only a key into [NetworkMapper]'s known list and never becomes an event.
 *
 * https://developer.android.com/reference/android/net/ConnectivityManager
 * https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback
 * https://developer.android.com/reference/android/net/NetworkCapabilities#getTransportInfo()
 * https://developer.android.com/reference/android/net/wifi/WifiInfo#getSSID()
 */
class NetworkHook(
    private val recorder: Recorder,
    private val now: () -> String,
    private val newId: () -> String,
    private val mapper: NetworkMapper,
    private val context: Context,
) {
    private var manager: ConnectivityManager? = null
    private var callback: ConnectivityManager.NetworkCallback? = null
    private val seen = LinkedHashMap<Network, String>()

    fun start() {
        val connectivity = context.getSystemService(ConnectivityManager.CONNECTIVITY_SERVICE) as? ConnectivityManager
            ?: return
        val networkCallback = object : ConnectivityManager.NetworkCallback(
            ConnectivityManager.NetworkCallback.FLAG_INCLUDE_LOCATION_INFO,
        ) {
            override fun onCapabilitiesChanged(network: Network, networkCapabilities: NetworkCapabilities) {
                if (!networkCapabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return
                val wifi = networkCapabilities.transportInfo as? WifiInfo ?: return
                val identifier = wifi.ssid ?: return
                seen[network] = identifier
                for (hook in mapper.joined(identifier, now())) record(hook)
            }

            override fun onLost(network: Network) {
                val identifier = seen.remove(network) ?: return
                mapper.lost(identifier, now())
                for (event in mapper.flush(now())) record(event)
            }
        }
        connectivity.registerDefaultNetworkCallback(networkCallback)
        manager = connectivity
        callback = networkCallback
    }

    fun stop() {
        val networkCallback = callback ?: return
        manager?.unregisterNetworkCallback(networkCallback)
        callback = null
    }

    /** Call periodically so a held loss is sent after its sixty seconds; the app's own scheduler calls this. */
    fun tick() {
        for (event in mapper.flush(now())) record(event)
    }

    private fun record(hook: HookEvent) {
        recorder.record(hook, newId(), hook.occurredAt ?: now())
    }
}
