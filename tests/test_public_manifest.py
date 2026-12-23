"""public-manifest.toml, default-deny in both directions.

Every file git tracks in this repository must appear in public-manifest.toml with
a known reason tag, and every entry there must be a tracked file. A tracked file
with no declared reason fails, so nothing is public without a stated reason for
being public. Standard library only (Python 3.11 or later).

Run from the repository root: python3 -m unittest discover -s tests
"""

import subprocess
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "public-manifest.toml"


def manifest():
    with MANIFEST.open("rb") as f:
        return tomllib.load(f)


def tracked():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return {name for name in out.decode("utf-8").split("\0") if name}


class PublicManifestTest(unittest.TestCase):
    def test_the_manifest_declares_its_reasons_and_files(self):
        data = manifest()
        self.assertEqual(set(data["reasons"]), {"R0", "R1", "R2", "R3"})
        self.assertTrue(data["files"])

    def test_every_tracked_file_has_a_reason(self):
        missing = sorted(tracked() - set(manifest()["files"]))
        self.assertEqual(missing, [], "tracked files with no declared reason (default-deny)")

    def test_every_manifest_entry_is_a_tracked_file(self):
        stale = sorted(set(manifest()["files"]) - tracked())
        self.assertEqual(stale, [], "manifest entries with no tracked file")

    def test_every_tag_is_a_declared_reason(self):
        data = manifest()
        bad = {name: tag for name, tag in data["files"].items() if tag not in data["reasons"]}
        self.assertEqual(bad, {})


if __name__ == "__main__":
    unittest.main()
