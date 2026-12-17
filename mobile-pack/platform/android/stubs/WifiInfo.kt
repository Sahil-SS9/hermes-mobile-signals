// Stub. https://developer.android.com/reference/android/net/wifi/WifiInfo
package android.net.wifi

import android.net.TransportInfo

// https://developer.android.com/reference/android/net/wifi/WifiInfo
abstract class WifiInfo : TransportInfo {
    // https://developer.android.com/reference/android/net/wifi/WifiInfo#getSSID()
    abstract val ssid: String?
}
