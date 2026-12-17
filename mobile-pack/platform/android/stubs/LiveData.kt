// Stub. https://developer.android.com/reference/kotlin/androidx/lifecycle/LiveData
package androidx.lifecycle

// https://developer.android.com/reference/kotlin/androidx/lifecycle/LiveData
abstract class LiveData<T> {
    // https://developer.android.com/reference/kotlin/androidx/lifecycle/LiveData#observeForever(androidx.lifecycle.Observer)
    abstract fun observeForever(observer: Observer<in T>)
}

// https://developer.android.com/reference/kotlin/androidx/lifecycle/Observer
fun interface Observer<T> {
    // https://developer.android.com/reference/kotlin/androidx/lifecycle/Observer#onChanged(T)
    fun onChanged(value: T)
}
