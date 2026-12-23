import hashlib
import json
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "capability-data"
PIN = Path(__file__).resolve().parent / "fixtures" / "contract-1.0"
CONTRACT = "https://everydayai.link/schema/contract/1.0/"


class FixtureIntegrityTest(unittest.TestCase):
    def test_every_file_matches_its_manifest_hash(self):
        manifest = json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["files"])
        for entry in manifest["files"]:
            body = (FIXTURES / entry["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(body).hexdigest(), entry["sha256"], entry["path"])

    def test_manifest_lists_every_fixture_file(self):
        manifest = json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
        listed = {entry["path"] for entry in manifest["files"]}
        on_disk = {
            p.relative_to(FIXTURES).as_posix()
            for p in FIXTURES.rglob("*")
            if p.is_file() and p.name not in ("MANIFEST.json", "README.md")
        }
        self.assertEqual(listed, on_disk)

    def test_each_file_read_and_not_copied_is_the_pinned_contract_schema(self):
        manifest = json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["notCopied"])
        for entry in manifest["notCopied"]:
            self.assertTrue(entry["url"].startswith(CONTRACT), entry["url"])
            pinned = PIN / "src" / "1.0" / (entry["url"][len(CONTRACT):] + ".schema.json")
            self.assertEqual(hashlib.sha256(pinned.read_bytes()).hexdigest(), entry["sha256"], entry["url"])


if __name__ == "__main__":
    unittest.main()
