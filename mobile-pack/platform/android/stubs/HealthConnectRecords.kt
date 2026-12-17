// Stub. Only the record types and exercise constants the glue reads.
package androidx.health.connect.client.records

import java.time.Instant

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/Record
interface Record

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/SleepSessionRecord
abstract class SleepSessionRecord : Record {
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/SleepSessionRecord#getStartTime()
    abstract val startTime: Instant

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/SleepSessionRecord#getEndTime()
    abstract val endTime: Instant
}

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord
abstract class ExerciseSessionRecord : Record {
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#getStartTime()
    abstract val startTime: Instant

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#getEndTime()
    abstract val endTime: Instant

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#getExerciseType()
    abstract val exerciseType: Int

    companion object {
        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_BIKING()
        const val EXERCISE_TYPE_BIKING = 8

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_BIKING_STATIONARY()
        const val EXERCISE_TYPE_BIKING_STATIONARY = 9

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_HIGH_INTENSITY_INTERVAL_TRAINING()
        const val EXERCISE_TYPE_HIGH_INTENSITY_INTERVAL_TRAINING = 36

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_RUNNING()
        const val EXERCISE_TYPE_RUNNING = 56

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_RUNNING_TREADMILL()
        const val EXERCISE_TYPE_RUNNING_TREADMILL = 57

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_STRENGTH_TRAINING()
        const val EXERCISE_TYPE_STRENGTH_TRAINING = 70

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_SWIMMING_OPEN_WATER()
        const val EXERCISE_TYPE_SWIMMING_OPEN_WATER = 73

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_SWIMMING_POOL()
        const val EXERCISE_TYPE_SWIMMING_POOL = 74

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_WALKING()
        const val EXERCISE_TYPE_WALKING = 79

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_WEIGHTLIFTING()
        const val EXERCISE_TYPE_WEIGHTLIFTING = 81

        // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord#EXERCISE_TYPE_YOGA()
        const val EXERCISE_TYPE_YOGA = 83
    }
}
