# Changelog

## 0.1.0 (2026-12-23)

First release.

- Connection type `assayed`, `AssayedHook`, `AssayedReadCapabilitiesOperator`, `AssayedCapabilitiesChangeSensor`, and the two read-only lookups `AssayedHook.list_rails` and `AssayedHook.get_rail_capabilities`, which Airflow's AI provider can offer to an agent as tools.
- Three example pipelines: a nightly load, a change watch, and an agent task using the two lookups (needs the `ai` extra).
- Requires Apache Airflow 3.4.1 or later and Python 3.11 or later. Run on Apache Airflow 3.4.1 (task SDK 1.4.1) with apache-airflow-providers-common-ai 1.3.0, on Python 3.12.3; not run on Python 3.11 or on an earlier Airflow.
- Depends on `assayed>=0.1.0,<0.2.0`: the reader is below version 1.0 and may change its interface in a minor release, so this provider takes reader 0.1 only and a new provider release follows a new reader minor release.
- Licence Apache-2.0.
