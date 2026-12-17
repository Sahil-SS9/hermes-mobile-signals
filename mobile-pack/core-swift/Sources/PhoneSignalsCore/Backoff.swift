/// The backoff ladder and its jitter (APP-CONTRACT-SIGNALS.md section 8.3). Whole numbers only, from a 64-bit
/// generator seeded per sender, so this core, the Kotlin core and the Python checker all wait the same time.
public struct SplitMix64 {
    private var state: UInt64

    public init(seed: UInt64) {
        state = seed
    }

    public mutating func next() -> UInt64 {
        state = state &+ 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return z ^ (z >> 31)
    }
}

public enum Backoff {
    public static let ladderSeconds: [Int64] = [30, 60, 120, 300, 900, 1800, 3600]

    public static func baseSeconds(_ failures: Int) -> Int64 {
        ladderSeconds[min(max(failures, 1), ladderSeconds.count) - 1]
    }

    public static func delayMillis(_ generator: inout SplitMix64, failures: Int) -> Int64 {
        let baseMillis = baseSeconds(failures) * 1000
        let permille = (UInt64(200) &* (generator.next() >> 11)) >> 53
        return baseMillis + (baseMillis * Int64(permille)) / 1000
    }

    /// The wait before failure number `failures`, for a sender seeded with `seed` that has failed every time.
    public static func delayForFailure(seed: UInt64, failures: Int) -> Int64 {
        var generator = SplitMix64(seed: seed)
        var delay: Int64 = 0
        for step in 1...max(failures, 1) {
            delay = delayMillis(&generator, failures: step)
        }
        return delay
    }
}
