"""Add the SHA-256 of every published file of each pinned version to the
requirements files, so pip (with --require-hashes) refuses any download that
is not exactly what PyPI published. Run after changing a version:

    python3 update_hashes.py

It reads the hashes from PyPI's JSON API and keeps comments and markers.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("requirements.txt", "requirements-build.txt")
PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([0-9][^\s;\\]*)(\s*;[^\\]*)?")


def hashes(name, version):
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urllib.request.urlopen(url, timeout=30) as resp:     # fixed https address
        files = json.load(resp)["urls"]
    if not files:
        sys.exit(f"{name} {version}: no files on PyPI")
    return sorted(f["digests"]["sha256"] for f in files)


def update(path):
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("--hash="):
            continue                                    # old hashes, written again below
        match = PIN.match(line)
        if not match:
            out.append(line)
            continue
        name, version, marker = match.group(1), match.group(2), (match.group(3) or "").rstrip()
        digests = hashes(name, version)
        out.append(f"{name}=={version}{marker} \\")
        out += [f"    --hash=sha256:{d}" + (" \\" if i < len(digests) - 1 else "") for i, d in enumerate(digests)]
        print(f"{path.name}: {name}=={version}: {len(digests)} files")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    for name in FILES:
        update(HERE / name)
