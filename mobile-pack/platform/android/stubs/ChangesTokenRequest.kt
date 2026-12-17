// Stub. https://developer.android.com/reference/kotlin/androidx/health/connect/client/request/ChangesTokenRequest
package androidx.health.connect.client.request

import androidx.health.connect.client.records.Record
import kotlin.reflect.KClass

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/request/ChangesTokenRequest
class ChangesTokenRequest(
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/request/ChangesTokenRequest#ChangesTokenRequest(kotlin.collections.Set,kotlin.collections.Set)
    val recordTypes: Set<KClass<out Record>>,
)
