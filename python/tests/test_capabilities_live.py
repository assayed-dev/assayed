"""A read-only smoke test against the live site. Skipped unless ASSAYED_LIVE=1.

It makes plain GET requests for public files and checks the same properties
the offline tests check: posture allows the read, the list comes back as
served with its notices, every credential unwraps, and (with the extra
installed) every signature matches the published development key.
"""

import json
import os
import unittest

from assayed.capabilities import DEFAULT_BASE_URL, HttpFetcher, CapabilityReader

LIVE = os.environ.get("ASSAYED_LIVE") == "1"


@unittest.skipUnless(LIVE, "set ASSAYED_LIVE=1 to read the live site")
class LiveSmokeTest(unittest.TestCase):
    def test_live_read(self):
        fetcher = HttpFetcher()
        reader = CapabilityReader(DEFAULT_BASE_URL, fetch=fetcher)
        posture = reader.posture()
        rail_list = reader.rails()
        # Python's default urllib User-Agent is refused (HTTP 403) at the site's edge,
        # so the comparison copy is fetched with a separate fetcher (fresh cache).
        served = json.loads(HttpFetcher()(DEFAULT_BASE_URL + "capabilities/index.json"))
        self.assertEqual([r.rail_id for r in rail_list.rails], [r["railId"] for r in served["rails"]])
        records = reader.capabilities()
        self.assertEqual(len(records), len(rail_list.rails))
        lines = [f"posture {posture.regulatory_posture}; live {list(posture.surfaces_live)}"]
        lines.append(f"rails as served: {[r.rail_id for r in rail_list.rails]}")
        try:
            import cryptography  # noqa: F401
        except ImportError:
            lines.append("signature check skipped: extra not installed")
        else:
            checks = [reader.check_signature(r) for r in records]
            self.assertTrue(all(c.signature_valid for c in checks))
            self.assertTrue(all(c.production_key is False for c in checks))
            lines.append(f"signatures valid against the published key: {sum(c.signature_valid for c in checks)} of {len(checks)}")
            lines.append(f"key note: {checks[0].key_note}")
        lines.append(f"conditional requests answered 304: {fetcher.not_modified}")
        print("\n".join(lines))


if __name__ == "__main__":
    unittest.main()
