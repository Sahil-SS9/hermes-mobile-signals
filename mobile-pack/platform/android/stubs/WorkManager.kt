// Stub. https://developer.android.com/reference/kotlin/androidx/work/WorkManager
package androidx.work

import android.content.Context
import java.util.concurrent.TimeUnit

// https://developer.android.com/reference/kotlin/androidx/work/WorkManager
abstract class WorkManager {
    // https://developer.android.com/reference/kotlin/androidx/work/WorkManager#enqueueUniquePeriodicWork(java.lang.String,androidx.work.ExistingPeriodicWorkPolicy,androidx.work.PeriodicWorkRequest)
    abstract fun enqueueUniquePeriodicWork(
        uniqueWorkName: String,
        existingPeriodicWorkPolicy: ExistingPeriodicWorkPolicy,
        request: PeriodicWorkRequest,
    ): Operation

    companion object {
        // https://developer.android.com/reference/kotlin/androidx/work/WorkManager#getInstance(android.content.Context)
        fun getInstance(context: Context): WorkManager = throw UnsupportedOperationException("stub")
    }
}

// https://developer.android.com/reference/kotlin/androidx/work/ExistingPeriodicWorkPolicy
enum class ExistingPeriodicWorkPolicy { KEEP, REPLACE }

// https://developer.android.com/reference/kotlin/androidx/work/Operation
interface Operation

// https://developer.android.com/reference/kotlin/androidx/work/WorkerParameters
class WorkerParameters

// https://developer.android.com/reference/kotlin/androidx/work/PeriodicWorkRequest
class PeriodicWorkRequest {
    // https://developer.android.com/reference/kotlin/androidx/work/PeriodicWorkRequest.Builder
    class Builder(
        // https://developer.android.com/reference/kotlin/androidx/work/PeriodicWorkRequest.Builder#Builder(java.lang.Class,long,java.util.concurrent.TimeUnit)
        workerClass: Class<out ListenableWorker>,
        repeatInterval: Long,
        repeatIntervalTimeUnit: TimeUnit,
    ) {
        // https://developer.android.com/reference/kotlin/androidx/work/PeriodicWorkRequest.Builder#build()
        fun build(): PeriodicWorkRequest = PeriodicWorkRequest()
    }
}

// https://developer.android.com/reference/kotlin/androidx/work/ListenableWorker
abstract class ListenableWorker(
    // https://developer.android.com/reference/kotlin/androidx/work/ListenableWorker#getApplicationContext()
    val applicationContext: Context,
    // https://developer.android.com/reference/kotlin/androidx/work/ListenableWorker#ListenableWorker(android.content.Context,androidx.work.WorkerParameters)
    workerParameters: WorkerParameters,
) {
    // https://developer.android.com/reference/kotlin/androidx/work/ListenableWorker.Result
    class Result private constructor() {
        companion object {
            // https://developer.android.com/reference/kotlin/androidx/work/ListenableWorker.Result#success()
            fun success(): Result = Result()

            // https://developer.android.com/reference/kotlin/androidx/work/ListenableWorker.Result#failure()
            fun failure(): Result = Result()

            // https://developer.android.com/reference/kotlin/androidx/work/ListenableWorker.Result#retry()
            fun retry(): Result = Result()
        }
    }
}

// https://developer.android.com/reference/kotlin/androidx/work/CoroutineWorker
abstract class CoroutineWorker(
    // https://developer.android.com/reference/kotlin/androidx/work/CoroutineWorker#CoroutineWorker(android.content.Context,androidx.work.WorkerParameters)
    appContext: Context,
    workerParams: WorkerParameters,
) : ListenableWorker(appContext, workerParams) {
    // https://developer.android.com/reference/kotlin/androidx/work/CoroutineWorker#doWork()
    abstract suspend fun doWork(): ListenableWorker.Result
}
