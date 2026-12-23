# Changelog

## 0.1.0 (2026-12-23)

- Licence: Apache-2.0 from this version. Version 0.0.1 was released under the MIT licence and stays so.
- New entry point `assayed/capabilities`: a read-only reader for the capability data that Everyday AI Ltd publishes on payment methods for software agents. It returns the data as served, in the order served, with the publisher's notices attached; it checks the publisher's posture file before every read; and it can check a record's signature with the platform's WebCrypto.
- New functions `listRails` and `getRailCapabilities` in `assayed/capabilities`, which return the same data as JSON-ready records for use as tools.
- Type declarations for the whole interface, checked against the code.

## 0.0.1 (2026-10-17)

- `wilsonInterval`: Wilson score intervals for measured success rates, with no dependencies.
