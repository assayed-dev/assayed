import base64
import json
import unittest

from assayed.capabilities import (
    ATTRIBUTION,
    SURFACE_CAPABILITIES,
    CapabilityReadError,
    SourceFormatError,
    CapabilityReader,
    PostureRefusal,
)
from capability_server import FIXTURES, CapabilityTestServer

SERVED_LIST = json.loads((FIXTURES / "capabilities" / "index.json").read_text(encoding="utf-8"))
SERVED_ORDER = [rail["railId"] for rail in SERVED_LIST["rails"]]


def decoded_subject(rail_id):
    envelope = json.loads((FIXTURES / "capabilities" / f"{rail_id}.vc.json").read_text(encoding="utf-8"))
    payload = envelope["id"].split(",", 1)[1].split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["credentialSubject"]


class CapabilitiesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = CapabilityTestServer().start()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.server.overrides.clear()
        self.reader = CapabilityReader(self.server.base_url)

    def test_rails_come_back_in_the_served_order(self):
        rail_list = self.reader.rails()
        self.assertEqual([r.rail_id for r in rail_list.rails], SERVED_ORDER)
        self.assertEqual(len(rail_list.rails), 6)

    def test_the_old_module_name_is_gone(self):
        # The rename away from "oracle" keeps no alias: nothing carrying the old name was released.
        import importlib

        with self.assertRaises(ModuleNotFoundError):
            importlib.import_module("assayed.oracle")

    def test_the_reader_exposes_no_rail_name(self):
        # railName is not part of the public list from contract version 1.0, so the reader
        # neither requires it nor offers it. railId and displayName stay.
        import dataclasses

        from assayed.capabilities import CapabilityRecord, RailEntry

        for cls in (RailEntry, CapabilityRecord):
            self.assertNotIn("rail_name", {field.name for field in dataclasses.fields(cls)}, cls.__name__)

    def test_a_list_without_rail_names_is_read(self):
        stripped = dict(SERVED_LIST, rails=[{k: v for k, v in r.items() if k != "railName"} for r in SERVED_LIST["rails"]])
        self.server.overrides["capabilities/index.json"] = json.dumps(stripped).encode("utf-8")
        self.assertEqual([r.rail_id for r in self.reader.rails().rails], SERVED_ORDER)
        self.assertEqual(self.reader.capability(SERVED_ORDER[0]).rail_id, SERVED_ORDER[0])

    def test_a_reordered_list_is_returned_as_served_never_sorted(self):
        reordered = dict(SERVED_LIST, rails=list(reversed(SERVED_LIST["rails"])))
        self.server.overrides["capabilities/index.json"] = json.dumps(reordered).encode("utf-8")
        rail_list = self.reader.rails()
        self.assertEqual([r.rail_id for r in rail_list.rails], list(reversed(SERVED_ORDER)))

    def test_the_list_carries_the_published_notice_verbatim(self):
        rail_list = self.reader.rails()
        self.assertEqual(rail_list.notice, SERVED_LIST["notice"])
        self.assertEqual(
            rail_list.notice["fixedOrderingStatement"],
            "Rails are listed alphabetically by rail name. That ordering is fixed and carries no performance meaning.",
        )
        self.assertIn("non-production", rail_list.signing_note)
        self.assertEqual(rail_list.attribution, ATTRIBUTION)

    def test_every_record_is_the_published_subject_with_its_notices(self):
        records = self.reader.capabilities()
        self.assertEqual([r.rail_id for r in records], SERVED_ORDER)
        for record in records:
            self.assertEqual(dict(record.subject), decoded_subject(record.rail_id))
            self.assertIn("notice", record.subject)
            self.assertEqual(record.list_notice, SERVED_LIST["notice"])
            self.assertIn("non-production", record.signing_note)
            self.assertEqual(record.issuer, SERVED_LIST["issuer"])
            self.assertIn("RailCapabilityCredential", record.credential_types)
            self.assertTrue(record.source_url.endswith(f"capabilities/{record.rail_id}.vc.json"))

    def test_one_rail_by_its_listed_id(self):
        record = self.reader.capability(SERVED_ORDER[-1])
        self.assertEqual(record.rail_id, SERVED_ORDER[-1])

    def test_an_unlisted_rail_id_is_an_error(self):
        with self.assertRaises(CapabilityReadError):
            self.reader.capability("R99")

    def test_reads_are_refused_when_the_posture_gates_capabilities(self):
        posture = json.loads((FIXTURES / "posture.json").read_text(encoding="utf-8"))
        posture["surfaces_live"] = [s for s in posture["surfaces_live"] if s != SURFACE_CAPABILITIES]
        self.server.overrides["posture.json"] = json.dumps(posture).encode("utf-8")
        with self.assertRaises(PostureRefusal):
            self.reader.rails()
        with self.assertRaises(PostureRefusal):
            self.reader.capabilities()

    def test_a_credential_for_another_rail_is_rejected(self):
        first, second = SERVED_ORDER[0], SERVED_ORDER[1]
        self.server.overrides[f"capabilities/{first}.vc.json"] = (
            FIXTURES / "capabilities" / f"{second}.vc.json"
        ).read_bytes()
        with self.assertRaises(SourceFormatError):
            self.reader.capability(first)

    def test_a_credential_that_is_not_enveloped_is_rejected(self):
        self.server.overrides[f"capabilities/{SERVED_ORDER[0]}.vc.json"] = b'{"type": "Something"}'
        with self.assertRaises(SourceFormatError):
            self.reader.capability(SERVED_ORDER[0])


if __name__ == "__main__":
    unittest.main()
