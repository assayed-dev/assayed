import json
import os
import unittest
from unittest import mock

from assayed.capabilities import DEFAULT_BASE_URL, CapabilityReader

import assayed_airflow
from assayed_airflow.hooks.assayed import AssayedHook


class ProviderInfoTest(unittest.TestCase):
    def test_metadata_has_the_required_fields_and_the_connection_type(self):
        info = assayed_airflow.get_provider_info()
        self.assertTrue(info["name"] and info["description"])
        self.assertEqual(info["connection-types"][0]["connection-type"], "assayed")
        self.assertEqual(info["connection-types"][0]["hook-class-name"], "assayed_airflow.hooks.assayed.AssayedHook")

    def test_both_descriptions_are_the_purpose_sentence(self):
        sentence = (
            "The Assayed provider brings into Airflow a structured reading of how each agent payment "
            "method works, and of what happens when a payment on it goes wrong."
        )
        self.assertEqual(assayed_airflow.get_provider_info()["description"], sentence)
        try:
            import tomllib
        except ImportError:  # Python 3.10
            self.skipTest("tomllib needs Python 3.11")
        import pathlib

        pyproject = tomllib.loads((pathlib.Path(__file__).resolve().parent.parent / "pyproject.toml").read_text())
        self.assertEqual(pyproject["project"]["description"], sentence)

    def test_metadata_validates_against_airflow_schema(self):
        import pathlib

        import airflow
        import jsonschema

        schema = json.loads((pathlib.Path(airflow.__file__).parent / "provider_info.schema.json").read_text())
        jsonschema.validate(assayed_airflow.get_provider_info(), schema)


class HookTest(unittest.TestCase):
    def test_without_a_connection_the_public_site_is_read(self):
        self.assertEqual(AssayedHook().base_url(), DEFAULT_BASE_URL)
        self.assertIsInstance(AssayedHook().get_conn(), CapabilityReader)

    def test_a_connection_extra_sets_the_base_url(self):
        conn = json.dumps({"conn_type": "assayed", "extra": {"base_url": "http://127.0.0.1:8080/"}})
        with mock.patch.dict(os.environ, {"AIRFLOW_CONN_MY_SITE": conn}):
            self.assertEqual(AssayedHook("my_site").base_url(), "http://127.0.0.1:8080/")

    def test_a_missing_named_connection_is_an_error(self):
        from airflow.sdk.exceptions import AirflowNotFoundException

        with self.assertRaises(AirflowNotFoundException):
            AssayedHook("no_such_connection").base_url()


class TestHomeTest(unittest.TestCase):
    """The suite runs in its own fresh Airflow home and database (tests/conftest.py), never another's."""

    def test_the_suite_runs_in_a_fresh_temporary_home_with_its_own_database(self):
        import tempfile
        from pathlib import Path

        from airflow.configuration import conf

        home = Path(os.environ["AIRFLOW_HOME"])
        self.assertTrue(home.name.startswith("assayed-airflow-test-home-"), home)
        self.assertEqual(home.parent, Path(tempfile.gettempdir()))
        self.assertEqual(conf.get("database", "sql_alchemy_conn"), f"sqlite:///{home / 'airflow.db'}")
        self.assertTrue((home / "airflow.db").is_file())


class ConnectionTypeTest(unittest.TestCase):
    """The renamed connection type sits beside Airflow's Oracle database provider without a clash.

    Needs apache-airflow-providers-oracle (tests/requirements-test.txt); skipped without it.
    """

    @classmethod
    def setUpClass(cls):
        try:
            import airflow.providers.oracle  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("apache-airflow-providers-oracle is not installed")
        from airflow.providers_manager import ProvidersManager

        cls.hooks = ProvidersManager().hooks

    def test_both_connection_types_are_registered_to_their_own_hooks(self):
        self.assertEqual(self.hooks["assayed"].hook_class_name, "assayed_airflow.hooks.assayed.AssayedHook")
        self.assertEqual(self.hooks["oracle"].hook_class_name, "airflow.providers.oracle.hooks.oracle.OracleHook")

    def test_the_old_connection_type_is_not_registered(self):
        self.assertNotIn("assayed_oracle", self.hooks)


class UserAgentTest(unittest.TestCase):
    """Every request the provider makes carries exactly this User-Agent."""

    def test_requests_carry_the_reader_label_then_the_provider_label(self):
        import assayed
        from capability_server import CapabilityTestServer

        server = CapabilityTestServer().start()
        try:
            conn = json.dumps({"conn_type": "assayed", "extra": {"base_url": server.base_url}})
            with mock.patch.dict(os.environ, {"AIRFLOW_CONN_ASSAYED_DEFAULT": conn}):
                AssayedHook().get_conn().rails()
            agents = {request["user_agent"] for request in server.requests}
        finally:
            server.stop()
        expected = f"assayed/{assayed.__version__} airflow-provider-assayed/{assayed_airflow.__version__}"
        self.assertEqual(expected, "assayed/0.1.0 airflow-provider-assayed/0.1.0")
        self.assertEqual(agents, {expected})


if __name__ == "__main__":
    unittest.main()
