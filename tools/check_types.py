"""Checks the types in static/ with TypeScript, without a build step or npm.

The pages stay plain JavaScript. TypeScript only reads them (jsconfig.json), with the
types it can work out and the ones in /** @type */ comments, and reports what doesn't
fit: a mistyped name, a missing argument, a word where a number belongs. What the server
sends is in static/shared/types.d.ts. (It doesn't insist on checking for null.)

Usage:  uv run python tools/check_types.py
Needs Node. The first run downloads one fixed version of TypeScript to .cache/ and
checks that it's the right file.
"""

from __future__ import annotations

import base64
import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 5.9 is the last line that is one JavaScript program for every machine; 7 is a separate one for each.
VERSION = "5.9.3"
SHA512 = "jl1vZzPDinLr9eUt3J/t7V6FgNEw9QjvBPdysz9KfQDD41fQrC2Y4vKQdiaUpFT4bXlb1RHhLpp8wtm6M5TgSw=="   # from the npm registry
URL = f"https://registry.npmjs.org/typescript/-/typescript-{VERSION}.tgz"
FOLDER = ROOT / ".cache" / f"typescript-{VERSION}"


def fetch() -> Path:
    tsc = FOLDER / "package" / "lib" / "tsc.js"
    if tsc.exists():
        return tsc
    print(f"Downloading TypeScript {VERSION}...", file=sys.stderr)
    data = urllib.request.urlopen(URL, timeout=60).read()
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != SHA512:
        raise SystemExit("That isn't the TypeScript we expected. Nothing was unpacked.")
    half = FOLDER.with_suffix(".part")          # so a run cut short isn't taken for a finished one
    shutil.rmtree(half, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(half, filter="data")
    half.rename(FOLDER)
    return tsc


def main() -> int:
    node = shutil.which("node")
    if not node:
        print("Node isn't installed.", file=sys.stderr)
        return 1
    result = subprocess.run([node, str(fetch()), "-p", str(ROOT / "jsconfig.json")], cwd=ROOT).returncode
    if not result:
        print("No type errors.")
    return result


if __name__ == "__main__":
    sys.exit(main())
