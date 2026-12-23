"""Test set-up for the provider: a fresh Airflow home and database for every test session.

AIRFLOW_HOME, the metadata database and the DAGs folder are all set here, before Airflow is
imported, to a temporary directory made for this session; the database is created and migrated
at the start of the session and the directory is removed at the end. So the suite passes from
an empty home, on any machine or in CI, and never reads or changes a real Airflow installation's
database, even if one is named in the environment.
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLE_DAGS = HERE.parent / "src" / "assayed_airflow" / "example_dags"
TEST_HOME = Path(tempfile.mkdtemp(prefix="assayed-airflow-test-home-"))

os.environ["AIRFLOW_HOME"] = str(TEST_HOME)
os.environ["AIRFLOW__DATABASE__SQL_ALCHEMY_CONN"] = f"sqlite:///{TEST_HOME / 'airflow.db'}"
os.environ["AIRFLOW__CORE__DAGS_FOLDER"] = str(EXAMPLE_DAGS)
os.environ["AIRFLOW__CORE__LOAD_EXAMPLES"] = "False"

# Reuse the reader's local test server, its fixtures and its test helpers.
sys.path.insert(0, str(HERE.parent.parent / "python" / "tests"))


def pytest_sessionstart(session):
    from airflow.utils.db import initdb

    initdb()


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(TEST_HOME, ignore_errors=True)
