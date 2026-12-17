package ai.nousresearch.hermes.mobile.signals

/**
 * The backoff ladder and its jitter (APP-CONTRACT-SIGNALS.md section 8.3). Whole numbers only, from a 64-bit
 * generator seeded per sender, so this core, the Swift core and the Python checker all wait the same time.
 */
class SplitMix64(seed: ULong) {
    private var state: ULong = seed

    fun next(): ULong {
        state += 0x9E3779B97F4A7C15uL
        var z = state
        z = (z xor (z shr 30)) * 0xBF58476D1CE4E5B9uL
        z = (z xor (z shr 27)) * 0x94D049BB133111EBuL
        return z xor (z shr 31)
    }
}

object Backoff {
    val LADDER_SECONDS = listOf(30L, 60L, 120L, 300L, 900L, 1800L, 3600L)

    fun baseSeconds(failures: Int): Long = LADDER_SECONDS[failures.coerceIn(1, LADDER_SECONDS.size) - 1]

    fun delayMillis(generator: SplitMix64, failures: Int): Long {
        val baseMillis = baseSeconds(failures) * 1000
        val permille = (200uL * (generator.next() shr 11)) shr 53
        return baseMillis + (baseMillis * permille.toLong()) / 1000
    }

    /** The wait before failure number [failures], for a sender seeded with [seed] that has failed every time. */
    fun delayForFailure(seed: ULong, failures: Int): Long {
        val generator = SplitMix64(seed)
        var delay = 0L
        for (step in 1..failures) delay = delayMillis(generator, step)
        return delay
    }
}
