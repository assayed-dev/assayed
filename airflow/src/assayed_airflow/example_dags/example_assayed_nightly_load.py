"""Example: load the published capability data into a local SQLite file every night,
and note in the task log whether it changed since the previous load.

Rows are stored in the order the list is served, with the notices and
the attribution beside the data.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from airflow.sdk import DAG, Param, task

from assayed_airflow.operators.assayed import AssayedReadCapabilitiesOperator, fingerprint

with DAG(
    dag_id="example_assayed_nightly_load",
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    params={"sqlite_path": Param("/tmp/assayed.sqlite", type="string")},
    tags=["example", "assayed"],
) as dag:
    load = AssayedReadCapabilitiesOperator(task_id="read_capabilities")

    @task
    def store(rows, params=None, run_id=None):
        """Append this load to the SQLite file and return its fingerprint."""
        current = fingerprint(rows)
        with sqlite3.connect(params["sqlite_path"]) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS loads (run_id TEXT, loaded_at TEXT, fingerprint TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS rail_capabilities ("
                " run_id TEXT, list_position INTEGER, rail_id TEXT, display_name TEXT,"
                " subject_json TEXT, list_notice_json TEXT, signing_note TEXT,"
                " source_url TEXT, attribution TEXT, retrieved_at TEXT)"
            )
            previous = db.execute("SELECT fingerprint FROM loads ORDER BY rowid DESC LIMIT 1").fetchone()
            db.execute(
                "INSERT INTO loads VALUES (?, ?, ?)",
                (run_id, rows[0]["retrieved_at"] if rows else None, current),
            )
            db.executemany(
                "INSERT INTO rail_capabilities VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        run_id,
                        row["list_position"],
                        row["rail_id"],
                        row["display_name"],
                        json.dumps(row["subject"], ensure_ascii=False),
                        json.dumps(row["list_notice"], ensure_ascii=False),
                        row["signing_note"],
                        row["source_url"],
                        row["attribution"],
                        row["retrieved_at"],
                    )
                    for row in rows
                ],
            )
        return {"fingerprint": current, "previous": previous[0] if previous else None}

    @task
    def report_change(result):
        """Write to the task log whether the published data changed since the previous load."""
        if result["previous"] is None:
            print(f"First load; fingerprint {result['fingerprint']}")
        elif result["previous"] != result["fingerprint"]:
            print(f"The published capability data changed since the previous load: {result['fingerprint']}")
        else:
            print("Unchanged since the previous load.")
        return result["fingerprint"]

    report_change(store(load.output))
