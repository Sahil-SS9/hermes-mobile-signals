#!/usr/bin/env python3
"""T3-03: the Android glue compiles against the stubs, and every stub signature carries a citation.

Two claims, both checked here:

1. Every declaration in ``stubs/`` has a developer.android.com page cited beside it. The stubs exist only to
type the
   glue, so a signature with no page behind it would be an invented API.
2. ``stubs/`` + ``glue/`` + the real core compile with ``kotlinc``. That is the whole point of the stubs: the
glue
   is not allowed to be merely plausible.

    python3 mobile-pack/platform/android/check_stubs.py   # kotlinc on PATH
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parents[1]
CITATION = re.compile(r"https://developer\.android\.com/\S+")
DECLARATION = re.compile(r"^\s*(abstract class|class|const val|constructor|open fun|abstract fun|fun)\b")


def declarations(path: Path) -> tuple[int, int]:
    """How many declarations this file has, and how many citations."""
    found = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if DECLARATION.match(line):
            found += 1
    return found, len(CITATION.findall(path.read_text(encoding="utf-8")))


def main() -> int:
    failures = 0
    for path in sorted((HERE / "stubs").rglob("*.kt")):
        found, cited = declarations(path)
        ok = cited >= found and found > 0
        verdict = "PASS" if ok else "FAIL"
        print(f"{verdict}  citation  {path.relative_to(HERE)}  {cited} cited / {found} declarations")
        failures += 0 if ok else 1

    for path in sorted((HERE / "glue").rglob("*.kt")):
        cited = len(CITATION.findall(path.read_text(encoding="utf-8")))
        ok = cited > 0
        print(f"{'PASS' if ok else 'FAIL'}  citation  {path.relative_to(HERE)}  {cited} cited")
        failures += 0 if ok else 1

    kotlinc = shutil.which("kotlinc")
    if kotlinc is None:
        print("FAIL  compile  kotlinc is not on PATH")
        return 1
    with tempfile.TemporaryDirectory(prefix="android-glue-") as work:
        sources = (
            sorted((PACK / "core-kotlin" / "src").glob("*.kt"))
            + sorted((PACK / "core-kotlin" / "src" / "hooks").glob("*.kt"))
            + sorted((HERE / "stubs").rglob("*.kt"))
            + sorted((HERE / "glue").rglob("*.kt"))
        )
        finished = subprocess.run(  # noqa: S603 - kotlinc, fixed arguments, files in this repository
            [kotlinc, *[str(item) for item in sources], "-include-runtime", "-d", f"{work}/glue.jar"],
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if finished.returncode == 0:
            print(f"PASS  compile  {len(sources)} files compiled against the stubs")
        else:
            failures += 1
            print("FAIL  compile  the glue does not type against the stubs")
            print("\n".join((finished.stdout + finished.stderr).splitlines()[:20]))
    print(f"{'all checks passed' if failures == 0 else str(failures) + ' check(s) failed'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
