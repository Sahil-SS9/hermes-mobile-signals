// Stub. https://developer.android.com/reference/kotlin/androidx/health/connect/client/response/ChangesResponse
package androidx.health.connect.client.response

import androidx.health.connect.client.changes.Change

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/response/ChangesResponse
class ChangesResponse(
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/response/ChangesResponse#getChanges()
    val changes: List<Change>,
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/response/ChangesResponse#getNextChangesToken()
    val nextChangesToken: String,
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/response/ChangesResponse#getHasMore()
    val hasMore: Boolean,
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/response/ChangesResponse#getChangesTokenExpired()
    val changesTokenExpired: Boolean,
)
