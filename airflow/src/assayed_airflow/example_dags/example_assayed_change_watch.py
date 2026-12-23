"""Example: wait for the published capability data to change, then log it.

Pass the fingerprint from your last load as the ``baseline_fingerprint``
parameter; with none, the sensor succeeds at once and records the current one.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow.sdk import DAG, Param, task

from assayed_airflow.sensors.assayed import AssayedCapabilitiesChangeSensor

with DAG(
    dag_id="example_assayed_change_watch",
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    params={"baseline_fingerprint": Param("", type="string")},
    tags=["example", "assayed"],
) as dag:
    watch = AssayedCapabilitiesChangeSensor(
        task_id="wait_for_change",
        baseline_fingerprint="{{ params.baseline_fingerprint }}",
        mode="reschedule",
        poke_interval=timedelta(hours=1),
        timeout=timedelta(days=1),
    )

    @task
    def log_change(new_fingerprint):
        print(f"The published capability data now has fingerprint {new_fingerprint}")

    log_change(watch.output)
