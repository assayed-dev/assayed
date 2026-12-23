"""Offline tests of the operator, the sensor and the example pipelines, against the
local fixture server, run through Airflow's own dag.test()."""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from capability_server import FIXTURES, CapabilityTestServer
from test_capabilities_intent_free import intent_parameters, public_callables, verdict_keys

from assayed.capabilities import CapabilityReader

EXAMPLE_DAGS = Path(__file__).resolve().parent.parent / "src" / "assayed_airflow" / "example_dags"
SERVED = json.loads((FIXTURES / "capabilities" / "index.json").read_text(encoding="utf-8"))
SERVED_ORDER = [rail["railId"] for rail in SERVED["rails"]]


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = CapabilityTestServer().start()
        conn = json.dumps({"conn_type": "assayed", "extra": {"base_url": cls.server.base_url}})
        cls.env = mock.patch.dict(
            os.environ,
            {"AIRFLOW_CONN_ASSAYED_DEFAULT": conn, "AIRFLOW__CORE__DAGS_FOLDER": str(EXAMPLE_DAGS)},
        )
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.server.stop()

    def setUp(self):
        self.server.overrides.clear()

    def run_nightly(self, sqlite_path):
        from assayed_airflow.example_dags.example_assayed_nightly_load import dag

        return dag.test(run_conf={"sqlite_path": sqlite_path})

    def test_nightly_load_stores_rows_in_served_order_and_reports_changes(self):
        path = tempfile.mktemp(suffix=".sqlite")
        self.assertEqual(self.run_nightly(path).state, "success")
        self.assertEqual(self.run_nightly(path).state, "success")
        notice = dict(SERVED["notice"], evenHandedStatement=SERVED["notice"]["evenHandedStatement"] + " (changed)")
        self.server.overrides["capabilities/index.json"] = json.dumps(dict(SERVED, notice=notice)).encode("utf-8")
        self.assertEqual(self.run_nightly(path).state, "success")
        with sqlite3.connect(path) as db:
            runs = [row[0] for row in db.execute("SELECT run_id FROM loads ORDER BY rowid")]
            fingerprints = [row[0] for row in db.execute("SELECT fingerprint FROM loads ORDER BY rowid")]
            first = db.execute(
                "SELECT rail_id, list_notice_json, attribution FROM rail_capabilities WHERE run_id = ? ORDER BY list_position",
                (runs[0],),
            ).fetchall()
        self.assertEqual([row[0] for row in first], SERVED_ORDER)
        self.assertTrue(all(json.loads(row[1]) == SERVED["notice"] for row in first))
        self.assertTrue(all("Everyday AI Ltd" in row[2] for row in first))
        self.assertEqual(fingerprints[0], fingerprints[1])  # unchanged files, same fingerprint
        self.assertNotEqual(fingerprints[1], fingerprints[2])  # a changed notice is a change

    def test_nightly_load_fails_when_the_posture_gates_capabilities(self):
        posture = json.loads((FIXTURES / "posture.json").read_text(encoding="utf-8"))
        posture["surfaces_live"] = [s for s in posture["surfaces_live"] if s != "tier2_capabilities"]
        self.server.overrides["posture.json"] = json.dumps(posture).encode("utf-8")
        path = tempfile.mktemp(suffix=".sqlite")
        self.assertEqual(self.run_nightly(path).state, "failed")
        self.assertFalse(Path(path).exists())  # nothing was stored

    def test_change_watch_succeeds_at_once_without_a_baseline(self):
        from assayed_airflow.example_dags.example_assayed_change_watch import dag

        self.assertEqual(dag.test(run_conf={"baseline_fingerprint": ""}).state, "success")

    def test_sensor_waits_while_unchanged_and_fires_on_a_change(self):
        from assayed_airflow.operators.assayed import fingerprint, read_rows
        from assayed_airflow.sensors.assayed import AssayedCapabilitiesChangeSensor

        current = fingerprint(read_rows(CapabilityReader(self.server.base_url)))
        sensor = AssayedCapabilitiesChangeSensor(task_id="watch", baseline_fingerprint=current)
        self.assertFalse(sensor.poke({}).is_done)
        reordered = dict(SERVED, rails=list(reversed(SERVED["rails"])))
        self.server.overrides["capabilities/index.json"] = json.dumps(reordered).encode("utf-8")
        result = sensor.poke({})
        self.assertTrue(result.is_done)
        self.assertNotEqual(result.xcom_value, current)

    def test_operator_rows_with_signature_checks_never_claim_a_production_key(self):
        from assayed_airflow.operators.assayed import read_rows

        rows = read_rows(CapabilityReader(self.server.base_url), check_signatures=True)
        self.assertEqual([row["rail_id"] for row in rows], SERVED_ORDER)
        self.assertTrue(all(row["signature_valid"] for row in rows))
        self.assertTrue(all(row["production_key"] is False for row in rows))

    def test_provider_is_intent_free(self):
        from assayed_airflow.hooks import assayed as hooks
        from assayed_airflow.operators import assayed as operators
        from assayed_airflow.operators.assayed import read_rows
        from assayed_airflow.sensors import assayed as sensors

        for module in (hooks, operators, sensors):
            callables = list(public_callables(module))
            self.assertTrue(callables, module.__name__)
            self.assertEqual(intent_parameters(callables), [], module.__name__)
        rows = read_rows(CapabilityReader(self.server.base_url), check_signatures=True)
        self.assertEqual(verdict_keys(rows, "rows"), [])


if __name__ == "__main__":
    unittest.main()
