# Fixtures

## `signals-events.json`

Copied unchanged from the mobile pack's shared test vectors:

| | |
|---|---|
| source | `mobile-pack/vectors/events.json` in the phone signals pack, a separate repository |
| sha256 | `c8b243946bdf1671b41a6a490268e3124b5cf3813529784c22b3efa8a28163b5` |
| cases | 108: 32 bodies the cores build, 76 they refuse with a field |

The pack's Kotlin and Swift cores build or refuse each of these bodies, with the same field named as the
culprit; `tests/test_phone_signals.py` sends them to this plugin's events route and expects the same split.
That is what shows the phone and the host agree rather than merely both being written.

Regenerate only by copying the file from the pack again and updating the hash above; the test
`test_the_shared_vectors_are_the_ones_the_phone_was_tested_against` fails if the copy and the note disagree.
