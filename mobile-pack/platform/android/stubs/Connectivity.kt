// Stub. https://developer.android.com/reference/android/net/ConnectivityManager
package android.net

import android.content.Context

// https://developer.android.com/reference/android/net/Network
class Network

// https://developer.android.com/reference/android/net/TransportInfo
interface TransportInfo

// https://developer.android.com/reference/android/net/NetworkCapabilities
abstract class NetworkCapabilities {
    // https://developer.android.com/reference/android/net/NetworkCapabilities#hasTransport(int)
    abstract fun hasTransport(transportType: Int): Boolean

    // https://developer.android.com/reference/android/net/NetworkCapabilities#getTransportInfo()
    abstract val transportInfo: TransportInfo?

    companion object {
        // https://developer.android.com/reference/android/net/NetworkCapabilities#NET_CAPABILITY_INTERNET
        const val NET_CAPABILITY_INTERNET = 12

        // https://developer.android.com/reference/android/net/NetworkCapabilities#TRANSPORT_WIFI
        const val TRANSPORT_WIFI = 1
    }
}

// https://developer.android.com/reference/android/net/ConnectivityManager
abstract class ConnectivityManager {
    // https://developer.android.com/reference/android/net/ConnectivityManager#registerDefaultNetworkCallback(android.net.ConnectivityManager.NetworkCallback)
    abstract fun registerDefaultNetworkCallback(networkCallback: NetworkCallback)

    // https://developer.android.com/reference/android/net/ConnectivityManager#unregisterNetworkCallback(android.net.ConnectivityManager.NetworkCallback)
    abstract fun unregisterNetworkCallback(networkCallback: NetworkCallback)

    // https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback
    abstract class NetworkCallback {
        // https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback#NetworkCallback()
        constructor()

        // https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback#NetworkCallback(int)
        constructor(flags: Int)

        // https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback#onAvailable(android.net.Network)
        open fun onAvailable(network: Network) {}

        // https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback#onCapabilitiesChanged(android.net.Network,android.net.NetworkCapabilities)
        open fun onCapabilitiesChanged(network: Network, networkCapabilities: NetworkCapabilities) {}

        // https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback#onLost(android.net.Network)
        open fun onLost(network: Network) {}

        companion object {
            // https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback#FLAG_INCLUDE_LOCATION_INFO
            const val FLAG_INCLUDE_LOCATION_INFO = 1
        }
    }

    companion object {
        // https://developer.android.com/reference/android/content/Context#CONNECTIVITY_SERVICE
        const val CONNECTIVITY_SERVICE = "connectivity"
    }
}
