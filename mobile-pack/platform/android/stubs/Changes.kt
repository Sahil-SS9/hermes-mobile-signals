// Stub. https://developer.android.com/reference/kotlin/androidx/health/connect/client/changes/package-summary
package androidx.health.connect.client.changes

import androidx.health.connect.client.records.Record

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/changes/Change
interface Change

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/changes/UpsertionChange
class UpsertionChange(
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/changes/UpsertionChange#getRecord()
    val record: Record,
) : Change
