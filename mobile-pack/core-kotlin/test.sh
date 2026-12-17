#!/bin/sh
# Build and run the Kotlin core's tests with kotlinc alone: no Gradle, no dependencies, nothing downloaded.
#
#   cd mobile-pack/core-kotlin && ./test.sh   (kotlinc on PATH)
#
# The shared vectors are read from ../vectors. TMPDIR is passed to the JVM so the one test that copies the
# vectors writes its copy there and not under /tmp.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
cd "$here"

if ! command -v kotlinc >/dev/null 2>&1; then
    echo "kotlinc is not on PATH. Put it there first." >&2
    exit 1
fi

scratch=${TMPDIR:-$(pwd)/build}
mkdir -p "$scratch"
work=$(mktemp -d "$scratch/kotlin-core.XXXXXX")
trap 'echo "build directory: $work"' EXIT

echo "kotlinc: $(kotlinc -version 2>&1 | head -1)"
kotlinc src/*.kt src/hooks/*.kt tests/*.kt -include-runtime -d "$work/core-tests.jar"

vectors=${PHONE_SIGNALS_VECTORS:-$here/../vectors}
PHONE_SIGNALS_VECTORS="$vectors" exec java -Djava.io.tmpdir="$scratch" -jar "$work/core-tests.jar"
