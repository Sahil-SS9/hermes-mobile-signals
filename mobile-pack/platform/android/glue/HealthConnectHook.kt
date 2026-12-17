package ai.nousresearch.hermes.mobile.platform.android

import ai.nousresearch.hermes.mobile.signals.HealthMapper
import ai.nousresearch.hermes.mobile.signals.HookEvent
import ai.nousresearch.hermes.mobile.signals.MealMapper
import ai.nousresearch.hermes.mobile.signals.Recorder
import ai.nousresearch.hermes.mobile.signals.Time
import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.changes.UpsertionChange
import androidx.health.connect.client.records.ExerciseSessionRecord
import androidx.health.connect.client.records.MealType
import androidx.health.connect.client.records.NutritionRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.request.ChangesTokenRequest
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ListenableWorker
import androidx.work.PeriodicWorkRequest
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.time.Duration
import java.util.concurrent.TimeUnit
import kotlin.reflect.KClass

/**
 * The Health Connect changes poller: a WorkManager periodic worker calls
 * [HealthConnectClient.getChanges] with the token the last poll left, hands every new sleep or exercise record to
 * [HealthMapper], and records what it maps through [Recorder]. Health Connect has no push, so a session is reported
 * on the next run, not when it ends.
 *
 * https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient
 * https://developer.android.com/reference/kotlin/androidx/work/WorkManager
 * https://developer.android.com/reference/kotlin/androidx/work/CoroutineWorker
 */
interface ChangesTokenStore {
    var token: String?
}

class HealthConnectHook(
    private val recorder: Recorder,
    private val now: () -> String,
    private val newId: () -> String,
    private val client: HealthConnectClient,
    private val tokens: ChangesTokenStore,
) {
    private val meals = MealMapper()

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient#getChangesToken(androidx.health.connect.client.request.ChangesTokenRequest)
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/HealthConnectClient#getChanges(java.lang.String)
    suspend fun poll() {
        val types = setOf<KClass<out Record>>(
            SleepSessionRecord::class,
            ExerciseSessionRecord::class,
            NutritionRecord::class,
        )
        val token = tokens.token ?: client.getChangesToken(ChangesTokenRequest(recordTypes = types))
        var response = client.getChanges(token)
        while (true) {
            for (change in response.changes) {
                if (change !is UpsertionChange) continue
                val record = change.record
                if (record is NutritionRecord) {
                    // The record's name is deliberately not read: only its meal type, start and energy become an event.
                    meals.add(
                        mealName(record.mealType),
                        Time.formatRfc3339(record.startTime.toEpochMilli()),
                        record.energy?.inKilocalories,
                    )
                    continue
                }
                val event = eventFor(record) ?: continue
                recorder.record(event, newId(), now())
            }
            if (!response.hasMore) break
            response = client.getChanges(response.nextChangesToken)
        }
        for (event in meals.flush()) {
            recorder.record(event, newId(), event.occurredAt ?: now())
        }
        tokens.token = if (response.changesTokenExpired) null else response.nextChangesToken
    }

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType
    private fun mealName(mealType: Int): String = when (mealType) {
        MealType.MEAL_TYPE_BREAKFAST -> "breakfast"
        MealType.MEAL_TYPE_LUNCH -> "lunch"
        MealType.MEAL_TYPE_DINNER -> "dinner"
        MealType.MEAL_TYPE_SNACK -> "snack"
        else -> "unknown"
    }

    private fun eventFor(record: Record): HookEvent? = when (record) {
        is SleepSessionRecord -> HealthMapper.fromRecord(HealthMapper.SLEEP, minutes(record.startTime, record.endTime))
        is ExerciseSessionRecord -> HealthMapper.fromRecord(
            HealthMapper.WORKOUT,
            minutes(record.startTime, record.endTime),
            activity(record.exerciseType),
        )
        else -> null
    }

    private fun minutes(start: java.time.Instant, end: java.time.Instant): Int =
        Duration.between(start, end).toMinutes().toInt().coerceAtLeast(0)

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord
    private fun activity(type: Int): String = when (type) {
        ExerciseSessionRecord.EXERCISE_TYPE_RUNNING, ExerciseSessionRecord.EXERCISE_TYPE_RUNNING_TREADMILL -> "run"
        ExerciseSessionRecord.EXERCISE_TYPE_WALKING -> "walk"
        ExerciseSessionRecord.EXERCISE_TYPE_BIKING, ExerciseSessionRecord.EXERCISE_TYPE_BIKING_STATIONARY -> "cycle"
        ExerciseSessionRecord.EXERCISE_TYPE_SWIMMING_POOL,
        ExerciseSessionRecord.EXERCISE_TYPE_SWIMMING_OPEN_WATER,
        -> "swim"
        ExerciseSessionRecord.EXERCISE_TYPE_STRENGTH_TRAINING,
        ExerciseSessionRecord.EXERCISE_TYPE_WEIGHTLIFTING,
        -> "strength"
        ExerciseSessionRecord.EXERCISE_TYPE_HIGH_INTENSITY_INTERVAL_TRAINING -> "hiit"
        ExerciseSessionRecord.EXERCISE_TYPE_YOGA -> "yoga"
        else -> "other"
    }
}

/** What the worker needs from the app. The app sets the recorder, clock and token store once it has them. */
object HealthConnectRuntime {
    lateinit var recorder: Recorder
    var now: () -> String = { "" }
    var newId: () -> String = { "" }
    var tokens: ChangesTokenStore = object : ChangesTokenStore {
        override var token: String? = null
    }
}

class HealthConnectWorker(appContext: Context, params: WorkerParameters) : CoroutineWorker(appContext, params) {
    override suspend fun doWork(): ListenableWorker.Result {
        val hook = HealthConnectHook(
            HealthConnectRuntime.recorder,
            HealthConnectRuntime.now,
            HealthConnectRuntime.newId,
            HealthConnectClient.getOrCreate(applicationContext),
            HealthConnectRuntime.tokens,
        )
        return try {
            hook.poll()
            ListenableWorker.Result.success()
        } catch (failure: Exception) {
            ListenableWorker.Result.retry()
        }
    }
}

/** Schedule the poll. WorkManager's minimum periodic interval is 15 minutes. */
fun scheduleHealthConnectPoll(context: Context) {
    val request = PeriodicWorkRequest.Builder(HealthConnectWorker::class.java, 15, TimeUnit.MINUTES).build()
    WorkManager.getInstance(context).enqueueUniquePeriodicWork(
        "hermes-health-connect",
        ExistingPeriodicWorkPolicy.KEEP,
        request,
    )
}
