"""The agent lookups: plain functions in the reader that return JSON-ready records.

``list_rails`` and ``get_rail_capabilities`` are what a tool layer (the Airflow
provider's hook now, other channels later) hands to a model, so each record
is complete on its own:

- every record carries the published notice whole, under "notice";
- the rail list keeps the served order and gives each rail's railId and
  displayName only;
- one rail's record holds every published entry as served (the subject, with
  its notice moved to "notice", nothing else changed);
- a rail id the data does not list gives a "rail_not_listed" record naming the
  listed ids in served order, not an exception, because a tool layer may call
  with generated or mistyped arguments;
- the posture gate still refuses both lookups, on every path (fail closed).

The records use the published files' key names, so the Python and JavaScript
readers return the same JSON for the same files.
"""

import inspect
import json
import unittest

from assayed.capabilities import (
    ATTRIBUTION,
    CapabilityReader,
    PostureRefusal,
    SourceFormatError,
    get_rail_capabilities,
    list_rails,
)
from capability_server import FIXTURES, CapabilityTestServer
from test_capabilities_records import decoded_subject
from test_capabilities_intent_free import verdict_keys
from test_capabilities_wording import first_paragraph, wording_violations

SERVED_LIST = json.loads((FIXTURES / "capabilities" / "index.json").read_text(encoding="utf-8"))
SERVED_ORDER = [rail["railId"] for rail in SERVED_LIST["rails"]]
LIVE_POSTURE = json.loads((FIXTURES / "posture.json").read_text(encoding="utf-8"))
NOT_LISTED = "The published capability data lists no rail with this railId."


class LookupTest(unittest.TestCase):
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

    def gate_capabilities(self):
        posture = dict(LIVE_POSTURE, surfaces_live=[s for s in LIVE_POSTURE["surfaces_live"] if s != "tier2_capabilities"])
        self.server.overrides["posture.json"] = json.dumps(posture).encode("utf-8")

    # The rail list.

    def test_list_rails_keeps_the_served_order_with_id_key_and_display_name_only(self):
        record = list_rails(self.reader)
        self.assertEqual(record["kind"], "rail_list")
        self.assertEqual(
            record["rails"],
            [{"railId": rail["railId"], "railKey": rail.get("railKey"), "displayName": rail["displayName"]} for rail in SERVED_LIST["rails"]],
        )
        # The data as served on 22 December 2026 carries a railKey for every rail; each comes back as served.
        self.assertTrue(all(isinstance(rail["railKey"], str) and rail["railKey"] for rail in record["rails"]))

    def test_list_rails_returns_a_null_rail_key_where_the_list_carries_none(self):
        stripped = dict(SERVED_LIST, rails=[{k: v for k, v in rail.items() if k != "railKey"} for rail in SERVED_LIST["rails"]])
        self.server.overrides["capabilities/index.json"] = json.dumps(stripped).encode("utf-8")
        self.assertEqual([rail["railKey"] for rail in list_rails(self.reader)["rails"]], [None] * len(SERVED_LIST["rails"]))

    def test_list_rails_carries_the_notice_whole_with_its_source(self):
        record = list_rails(self.reader)
        self.assertEqual(record["notice"], SERVED_LIST["notice"])
        self.assertEqual(record["source"], self.server.base_url + "capabilities/index.json")
        self.assertEqual(record["attribution"], ATTRIBUTION)

    def test_a_reordered_list_is_returned_as_served_never_sorted(self):
        reordered = dict(SERVED_LIST, rails=list(reversed(SERVED_LIST["rails"])))
        self.server.overrides["capabilities/index.json"] = json.dumps(reordered).encode("utf-8")
        self.assertEqual([r["railId"] for r in list_rails(self.reader)["rails"]], list(reversed(SERVED_ORDER)))

    # One rail.

    def test_one_rail_holds_every_published_entry_and_the_notice_whole(self):
        for rail_id in SERVED_ORDER:
            with self.subTest(rail_id=rail_id):
                record = get_rail_capabilities(self.reader, rail_id)
                subject = decoded_subject(rail_id)
                self.assertEqual(record["kind"], "rail_capabilities")
                self.assertEqual(record["railId"], rail_id)
                self.assertEqual(record["displayName"], subject["displayName"])
                self.assertEqual(record["notice"], subject["notice"])
                self.assertNotIn("notice", record["entries"])
                self.assertEqual(dict(record["entries"], notice=record["notice"]), subject)  # nothing lost or changed
                self.assertEqual(record["source"], f"{self.server.base_url}capabilities/{rail_id}.vc.json")
                self.assertEqual(record["attribution"], ATTRIBUTION)
                self.assertIn("validFrom", record)

    def test_one_rail_reads_the_list_once(self):
        get_rail_capabilities(self.reader, SERVED_ORDER[0])
        paths = [request["path"] for request in self.server.requests]
        self.assertEqual(paths.count("capabilities/index.json"), 1)

    def test_an_unlisted_rail_id_gives_a_not_listed_record_not_an_error(self):
        for given in ("R99", "a", "r1", "", " R1", "../posture"):
            with self.subTest(given=given):
                record = get_rail_capabilities(self.reader, given)
                self.assertEqual(record["kind"], "rail_not_listed")
                self.assertEqual(record["railId"], given)
                self.assertEqual(record["statement"], NOT_LISTED)
                self.assertEqual(record["listedRailIds"], SERVED_ORDER)
                self.assertEqual(record["notice"], SERVED_LIST["notice"])
                self.assertEqual(record["source"], self.server.base_url + "capabilities/index.json")

    def test_a_rail_id_that_is_not_a_string_is_not_listed(self):
        record = get_rail_capabilities(self.reader, 1)
        self.assertEqual((record["kind"], record["railId"]), ("rail_not_listed", "1"))

    # Every record.

    def test_records_are_json_ready(self):
        for record in (
            list_rails(self.reader),
            get_rail_capabilities(self.reader, SERVED_ORDER[0]),
            get_rail_capabilities(self.reader, "R99"),
        ):
            self.assertEqual(json.loads(json.dumps(record)), record)

    def test_no_record_carries_a_verdict(self):
        self.assertEqual(verdict_keys(list_rails(self.reader), "list_rails"), [])
        for rail_id in SERVED_ORDER + ["R99"]:
            self.assertEqual(verdict_keys(get_rail_capabilities(self.reader, rail_id), rail_id), [])

    def test_the_not_listed_statement_follows_the_wording_rules(self):
        self.assertEqual(wording_violations(NOT_LISTED), [])

    def test_the_descriptions_follow_the_wording_rules(self):
        for function in (list_rails, get_rail_capabilities):
            with self.subTest(function=function.__name__):
                doc = inspect.getdoc(function)
                self.assertEqual(wording_violations(doc), [])
                self.assertEqual(wording_violations(first_paragraph(doc), description=True), [])

    # Fail closed.

    def test_a_list_without_its_notice_is_refused_not_returned_bare(self):
        bare = {k: v for k, v in SERVED_LIST.items() if k != "notice"}
        self.server.overrides["capabilities/index.json"] = json.dumps(bare).encode("utf-8")
        with self.assertRaises(SourceFormatError):
            list_rails(self.reader)
        with self.assertRaises(SourceFormatError):
            get_rail_capabilities(self.reader, "R99")


    def test_both_lookups_refuse_when_the_posture_gates_capabilities(self):
        self.gate_capabilities()
        with self.assertRaises(PostureRefusal):
            list_rails(self.reader)
        with self.assertRaises(PostureRefusal):
            get_rail_capabilities(self.reader, SERVED_ORDER[0])
        with self.assertRaises(PostureRefusal):  # the not-listed path names no rails while gated
            get_rail_capabilities(self.reader, "R99")

    def test_both_lookups_refuse_without_a_posture(self):
        self.server.overrides["posture.json"] = None
        with self.assertRaises(PostureRefusal):
            list_rails(self.reader)
        with self.assertRaises(PostureRefusal):
            get_rail_capabilities(self.reader, "R99")


if __name__ == "__main__":
    unittest.main()
