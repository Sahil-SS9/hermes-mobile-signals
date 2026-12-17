// Stub. https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/NutritionRecord
package androidx.health.connect.client.records

import androidx.health.connect.client.units.Energy
import java.time.Instant

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/NutritionRecord
abstract class NutritionRecord : Record {
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/NutritionRecord#getStartTime()
    abstract val startTime: Instant

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/NutritionRecord#getEndTime()
    abstract val endTime: Instant

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/NutritionRecord#getMealType()
    abstract val mealType: Int

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/NutritionRecord#getEnergy()
    abstract val energy: Energy?
}

// https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType
object MealType {
    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType#MEAL_TYPE_UNKNOWN
    const val MEAL_TYPE_UNKNOWN = 0

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType#MEAL_TYPE_BREAKFAST
    const val MEAL_TYPE_BREAKFAST = 1

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType#MEAL_TYPE_LUNCH
    const val MEAL_TYPE_LUNCH = 2

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType#MEAL_TYPE_DINNER
    const val MEAL_TYPE_DINNER = 3

    // https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType#MEAL_TYPE_SNACK
    const val MEAL_TYPE_SNACK = 4
}
