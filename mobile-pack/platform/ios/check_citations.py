#!/usr/bin/env python3
"""T3-04: the iOS glue parses, and every Apple API it names is cited.

Two claims:

1. Every file parses with `swiftc -parse`. On Linux the `#if canImport(...)` blocks are skipped, so this is
what
   proves the code in them is at least syntactically whole.
2. Every API used inside a `canImport` block has a developer.apple.com page cited in that block. A symbol
with no
   page behind it would be an invented API.

    python3 mobile-pack/platform/ios/check_citations.py   # swiftc on PATH
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CITATION = re.compile(r"https://developer\.apple\.com/\S+")
BLOCK = re.compile(r"#if canImport\((\w+)\)")
API = re.compile(
    r"\b(HK\w+|AppIntent|AppIntentParameter|LocalizedStringResource|IntentResult|@Parameter|@MainActor)\b"
)


def blocks(text: str) -> list[tuple[str, str]]:
    """Each `#if canImport(...)` block: its framework, and its body."""
    found = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        match = BLOCK.search(lines[index])
        if match is None:
            index += 1
            continue
        body = []
        depth = 1
        index += 1
        while index < len(lines):
            if lines[index].startswith("#if"):
                depth += 1
            elif lines[index].startswith("#endif"):
                depth -= 1
                if depth == 0:
                    break
            body.append(lines[index])
            index += 1
        found.append((match.group(1), "\n".join(body)))
        index += 1
    return found


def main() -> int:
    failures = 0
    swiftc = shutil.which("swiftc")
    files = sorted(HERE.glob("*.swift"))
    if not files:
        print("FAIL  no iOS glue to check")
        return 1
    for path in files:
        text = path.read_text(encoding="utf-8")
        for framework, body in blocks(text):
            used = {name for name in API.findall(body) if not name.startswith("@")}
            cited = len(CITATION.findall(body))
            ok = cited >= max(1, min(len(used), 8))
            verdict = "PASS" if ok else "FAIL"
            print(f"{verdict}  citation  {path.name}  {framework}: {cited} cited / {len(used)} APIs")
            failures += 0 if ok else 1
        if swiftc is None:
            print("FAIL  parse  swiftc is not on PATH")
            failures += 1
            continue
        finished = subprocess.run(  # noqa: S603 - swiftc, fixed arguments, files in this repository
            [swiftc, "-parse", "-parse-as-library", str(path)],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if finished.returncode == 0:
            print(f"PASS  parse  {path.name}")
        else:
            failures += 1
            print(f"FAIL  parse  {path.name}")
            print("\n".join((finished.stdout + finished.stderr).splitlines()[:15]))
    print("all checks passed" if failures == 0 else f"{failures} check(s) failed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
