import json
import unittest

from assayed import __version__
from assayed.capabilities import (
    SURFACE_CAPABILITIES,
    HttpFetcher,
    SourceFormatError,
    CapabilityReader,
    PostureRefusal,
)
from capability_server import FIXTURES, CapabilityTestServer

LIVE_POSTURE = json.loads((FIXTURES / "posture.json").read_text(encoding="utf-8"))


def posture_with(**changes):
    document = json.loads(json.dumps(LIVE_POSTURE))
    document.update(changes)
    return json.dumps(document).encode("utf-8")


class PostureGateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = CapabilityTestServer().start()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.server.overrides.clear()
        self.server.requests.clear()
        self.reader = CapabilityReader(self.server.base_url)

    def test_live_posture_is_read_as_published(self):
        posture = self.reader.posture()
        self.assertEqual(posture.regulatory_posture, "OFFLINE_TESTNET_ONLY")
        self.assertIn(SURFACE_CAPABILITIES, posture.surfaces_live)
        self.assertIn("scored_query", posture.surfaces_inert)
        self.assertEqual(posture.raw, LIVE_POSTURE)

    def test_a_live_surface_is_allowed(self):
        self.reader._require(SURFACE_CAPABILITIES)

    def test_a_gated_surface_is_refused(self):
        with self.assertRaises(PostureRefusal):
            self.reader._require("scored_query")

    def test_an_unlisted_surface_is_refused(self):
        with self.assertRaises(PostureRefusal):
            self.reader._require("not_a_surface")

    # Negative controls: each changes the served posture and must refuse.

    def test_capabilities_moved_to_inert_is_refused(self):
        live = [s for s in LIVE_POSTURE["surfaces_live"] if s != SURFACE_CAPABILITIES]
        inert = dict(LIVE_POSTURE["surfaces_inert"], **{SURFACE_CAPABILITIES: "gated"})
        self.server.overrides["posture.json"] = posture_with(surfaces_live=live, surfaces_inert=inert)
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_capabilities_missing_from_live_is_refused(self):
        live = [s for s in LIVE_POSTURE["surfaces_live"] if s != SURFACE_CAPABILITIES]
        self.server.overrides["posture.json"] = posture_with(surfaces_live=live)
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    # The posture's name is not a reason to refuse: a renamed value and a new gate are read through, the
    # value is returned as published, and the surface lists still decide.

    def test_a_renamed_posture_value_is_read_through(self):
        self.server.overrides["posture.json"] = posture_with(regulatory_posture="SOMETHING_NEW")
        self.reader._require(SURFACE_CAPABILITIES)
        self.assertEqual(self.reader.posture().regulatory_posture, "SOMETHING_NEW")

    def test_a_new_gate_closed_or_open_is_read_through(self):
        for state in ("closed", "open"):
            with self.subTest(state=state):
                self.server.overrides["posture.json"] = posture_with(gates=dict(LIVE_POSTURE["gates"], G_NEW=state))
                self.reader._require(SURFACE_CAPABILITIES)

    def test_a_renamed_posture_value_does_not_lift_a_gated_surface(self):
        live = [s for s in LIVE_POSTURE["surfaces_live"] if s != SURFACE_CAPABILITIES]
        inert = dict(LIVE_POSTURE["surfaces_inert"], **{SURFACE_CAPABILITIES: "gated"})
        self.server.overrides["posture.json"] = posture_with(regulatory_posture="SOMETHING_NEW", surfaces_live=live, surfaces_inert=inert)
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_capabilities_listed_live_and_inert_is_refused(self):
        inert = dict(LIVE_POSTURE["surfaces_inert"], **{SURFACE_CAPABILITIES: "gated"})
        self.server.overrides["posture.json"] = posture_with(surfaces_inert=inert)
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    # Every other refusal, one test each.

    def test_posture_not_an_object_is_refused(self):
        self.server.overrides["posture.json"] = b"[]"
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_posture_without_a_value_is_refused(self):
        document = dict(LIVE_POSTURE)
        del document["regulatory_posture"]
        self.server.overrides["posture.json"] = json.dumps(document).encode("utf-8")
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_posture_value_not_a_string_is_refused(self):
        self.server.overrides["posture.json"] = posture_with(regulatory_posture=1)
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_surfaces_live_not_a_list_of_names_is_refused(self):
        for value in ("tier2_capabilities", [SURFACE_CAPABILITIES, 1]):
            with self.subTest(value=value):
                self.server.overrides["posture.json"] = posture_with(surfaces_live=value)
                with self.assertRaises(PostureRefusal):
                    self.reader._require(SURFACE_CAPABILITIES)

    def test_surfaces_inert_not_an_object_is_refused(self):
        self.server.overrides["posture.json"] = posture_with(surfaces_inert=["scored_query"])
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_garbled_posture_is_refused(self):
        self.server.overrides["posture.json"] = b"{not json"
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_posture_without_surfaces_live_is_refused(self):
        document = dict(LIVE_POSTURE)
        del document["surfaces_live"]
        self.server.overrides["posture.json"] = json.dumps(document).encode("utf-8")
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_missing_posture_file_is_refused(self):
        self.server.overrides["posture.json"] = None
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    def test_missing_index_is_refused(self):
        self.server.overrides["index.json"] = None
        with self.assertRaises(PostureRefusal):
            self.reader._require(SURFACE_CAPABILITIES)

    # Transport.

    def test_second_read_is_a_conditional_request(self):
        fetcher = HttpFetcher()
        reader = CapabilityReader(self.server.base_url, fetch=fetcher)
        reader.posture()
        reader.posture()
        posture_requests = [r for r in self.server.requests if r["path"] == "posture.json"]
        self.assertIsNone(posture_requests[0]["if_none_match"])
        self.assertIsNotNone(posture_requests[1]["if_none_match"])
        self.assertGreaterEqual(fetcher.not_modified, 1)

    def test_user_agent_names_only_the_package(self):
        self.reader.posture()
        agents = {r["user_agent"] for r in self.server.requests}
        self.assertEqual(agents, {f"assayed/{__version__}"})

    def test_paths_outside_the_site_are_refused(self):
        for path in ("/etc/passwd", "../index.json", "https://example.org/x.json"):
            with self.assertRaises(SourceFormatError):
                self.reader._url(path)

    def test_plain_http_is_refused_except_locally(self):
        with self.assertRaises(ValueError):
            CapabilityReader("http://data.assayed.dev/")


if __name__ == "__main__":
    unittest.main()
