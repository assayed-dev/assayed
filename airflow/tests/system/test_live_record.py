"""The provider's system test: the provider against the live published record. Skipped unless ASSAYED_LIVE=1.

It reads the capability data at https://data.assayed.dev/ through the provider's own hook and runs two of
the example pipelines through Airflow's own dag.test(). It is read only: plain GET requests for public
files, with no credentials and no secrets. It checks that the publisher's posture allows the read, that
the list comes back with its notice, that every listed rail has a record whose signature matches the key
the site publishes, that both agent lookups answer for every listed rail, and that the nightly load
stores one row for each listed rail.

Every request it makes carries the provider's User-Agent with " system-test" appended, so the site does
not count this test's requests as use of the provider.

The scheduled workflow .github/workflows/live-record.yml runs it once a day. ASSAYED_SYSTEM_BASE_URL
points it at another copy of the record; negative_controls.py beside this file uses that to show the
test fails against a deliberately broken copy.
"""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from assayed.capabilities import DEFAULT_BASE_URL

LIVE = os.environ.get("ASSAYED_LIVE") == "1"
BASE_URL = os.environ.get("ASSAYED_SYSTEM_BASE_URL") or DEFAULT_BASE_URL
EXAMPLE_DAGS = Path(__file__).resolve().parents[2] / "src" / "assayed_airflow" / "example_dags"


@unittest.skipUnless(LIVE, "set ASSAYED_LIVE=1 to run the provider against the live record")
class LiveRecordSystemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        conn = json.dumps({"conn_type": "assayed", "extra": {"base_url": BASE_URL}})
        cls.env = mock.patch.dict(
            os.environ,
            {"AIRFLOW_CONN_ASSAYED_DEFAULT": conn, "AIRFLOW__CORE__DAGS_FOLDER": str(EXAMPLE_DAGS)},
        )
        cls.env.start()
        from assayed_airflow.hooks import assayed as hook_module

        cls.user_agent = mock.patch.object(hook_module, "USER_AGENT", hook_module.USER_AGENT + " system-test")
        cls.user_agent.start()

    @classmethod
    def tearDownClass(cls):
        cls.user_agent.stop()
        cls.env.stop()

    def hook(self):
        from assayed_airflow.hooks.assayed import AssayedHook

        return AssayedHook()

    def test_every_listed_rail_has_a_record_whose_signature_matches_the_published_key(self):
        reader = self.hook().get_conn()
        rail_list = reader.rails()
        self.assertGreater(len(rail_list.rails), 0, "the published list names no rail")
        records = reader.capabilities()
        self.assertEqual([r.rail_id for r in records], [e.rail_id for e in rail_list.rails])
        for record in records:
            check = reader.check_signature(record)
            self.assertTrue(check.signature_valid, f"{record.rail_id}: {check.detail}")
        print(f"{BASE_URL}: {len(records)} rails, every signature matches the published key")

    def test_both_agent_lookups_answer_for_every_listed_rail(self):
        hook = self.hook()
        listed = hook.list_rails()
        self.assertEqual(listed["kind"], "rail_list")
        self.assertTrue(listed["notice"])
        self.assertGreater(len(listed["rails"]), 0)
        for rail in listed["rails"]:
            record = hook.get_rail_capabilities(rail["railId"])
            self.assertEqual(record["kind"], "rail_capabilities", rail["railId"])
            self.assertEqual(record["railId"], rail["railId"])
            self.assertTrue(record["notice"])
            self.assertTrue(record["entries"])

    def test_the_nightly_load_stores_one_row_for_each_listed_rail(self):
        from assayed_airflow.example_dags.example_assayed_nightly_load import dag

        listed = [rail["railId"] for rail in self.hook().list_rails()["rails"]]
        path = tempfile.mktemp(suffix=".sqlite")
        try:
            self.assertEqual(dag.test(run_conf={"sqlite_path": path}).state, "success")
            with sqlite3.connect(path) as db:
                stored = [row[0] for row in db.execute("SELECT rail_id FROM rail_capabilities ORDER BY list_position")]
        finally:
            Path(path).unlink(missing_ok=True)
        self.assertEqual(stored, listed)

    def test_the_change_watch_runs_without_a_baseline(self):
        from assayed_airflow.example_dags.example_assayed_change_watch import dag

        self.assertEqual(dag.test(run_conf={"baseline_fingerprint": ""}).state, "success")


if __name__ == "__main__":
    unittest.main()
