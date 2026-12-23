# Changelog

## 0.1.0 (2026-12-23)

- Licence: Apache-2.0 from this version. Version 0.0.1 was released under the MIT licence and stays so.
- New module `assayed.capabilities`: a read-only reader for the capability data that Everyday AI Ltd publishes on payment methods for software agents. It returns the data as served, in the order served, with the publisher's notices attached; it checks the publisher's posture file before every read; and it can check a record's signature with the optional extra `assayed[verify]`.
- New functions `list_rails` and `get_rail_capabilities` in `assayed.capabilities`, which return the same data as JSON-ready records for use as tools.
- Requires Python 3.11 or later. Version 0.0.1 allowed Python 3.9.

## 0.0.1 (2026-10-17)

- `wilson_interval`: Wilson score intervals for measured success rates, with no dependencies.
