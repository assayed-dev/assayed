"""Pin the shared contract's files the reader is tested against.

Copies, unmodified, from one commit of the shared contract's own repository: the schemas of the three
shapes the reader concerns (src/1.0/capability-list.schema.json, src/1.0/capability.schema.json,
src/1.0/rail.schema.json) and their test records (cases/1.0/capability-list, cases/1.0/capability,
cases/1.0/rail), into tests/fixtures/contract-1.0/, with a MANIFEST.sha256 holding the contract
manifest's lines for exactly those files, and writes the commit into the pin's README as the line
"Source: contract commit <commit>.". Then checks every copied file against the manifest. Reads the
commit with git; otherwise standard library only.

Usage (from the python/ directory):

    python tools/pin_contract.py --repo <a clone of the contract's repository> --commit <commit>

Rerunning it and diffing the pinned MANIFEST.sha256 shows whether those files changed in the contract.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

PIN_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "contract-1.0"
SHAPES = ("capability-list", "capability", "rail")
SOURCE = re.compile(r"^Source: contract commit [0-9a-f]{40}\.$", re.MULTILINE)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout


def manifest(text: str) -> dict:
    return {name: digest for digest, name in (line.split("  ", 1) for line in text.splitlines() if line)}


def main(repo: Path, commit: str) -> int:
    full = git(repo, "rev-parse", "--verify", "--end-of-options", f"{commit}^{{commit}}").decode("ascii").strip()
    lines = manifest(git(repo, "cat-file", "blob", f"{full}:MANIFEST.sha256").decode("utf-8"))
    wanted = [f"src/1.0/{shape}.schema.json" for shape in SHAPES] + sorted(
        name for name in lines if any(name.startswith(f"cases/1.0/{shape}/") for shape in SHAPES)
    )
    readme = PIN_DIR / "README.md"
    text = readme.read_text(encoding="utf-8")
    if len(SOURCE.findall(text)) != 1:
        print(f"{readme} must hold exactly one line 'Source: contract commit <40 hex digits>.'")
        return 1
    for old in [p for p in PIN_DIR.glob("**/*") if p.is_file() and p.name != "README.md"]:
        old.unlink()
    for folder in sorted((p for p in PIN_DIR.glob("**/*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
    for name in wanted:
        target = PIN_DIR / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(git(repo, "cat-file", "blob", f"{full}:{name}"))
    (PIN_DIR / "MANIFEST.sha256").write_text("".join(f"{lines[name]}  {name}\n" for name in sorted(wanted)), encoding="utf-8")
    readme.write_text(SOURCE.sub(f"Source: contract commit {full}.", text), encoding="utf-8")
    bad = [name for name in wanted if hashlib.sha256((PIN_DIR / name).read_bytes()).hexdigest() != lines[name]]
    print(f"pinned {len(wanted)} files and the manifest from contract commit {full}; {len(bad)} not matching the manifest")
    return 1 if bad else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, help="a clone of the contract's repository")
    parser.add_argument("--commit", required=True, help="the contract commit to pin")
    arguments = parser.parse_args()
    sys.exit(main(Path(arguments.repo), arguments.commit))
