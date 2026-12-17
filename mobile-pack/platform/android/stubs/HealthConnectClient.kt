// Stub. https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient
package androidx.health.connect.client

import android.content.Context
import androidx.health.connect.client.request.ChangesTokenRequest
import androidx.health.connect.client.response.ChangesResponse

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient
interface HealthConnectClient {
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient#getChangesToken(androidx.health.connect.client.request.ChangesTokenRequest)
    suspend fun getChangesToken(request: ChangesTokenRequest): String

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient#getChanges(java.lang.String)
    suspend fun getChanges(changesToken: String): ChangesResponse

    companion object {
        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient#getOrCreate(android.content.Context)
        fun getOrCreate(context: Context): HealthConnectClient = throw UnsupportedOperationException("stub")
    }
}
