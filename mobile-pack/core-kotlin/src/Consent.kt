package ai.nousresearch.hermes.mobile.signals

/**
 * The families the last registration said are on, and the features this build can do at all. A family needs both.
 */
class Consent(granted: Collection<String>, features: Collection<String>) {
    private val grants = granted.toMutableSet()
    private val capabilities = features.toMutableSet()

    fun allows(kind: SignalKind): Boolean = kind.family in grants && kind.feature in capabilities

    fun revoke(family: String) {
        grants.remove(family)
        capabilities.remove(family)
    }

    fun granted(): List<String> = grants.sorted()

    fun features(): List<String> = capabilities.sorted()
}
