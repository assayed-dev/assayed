# Capability-data fixtures

Unmodified copies of files served by https://data.assayed.dev/ , kept so the tests run offline against the exact shape the reader is written to. `MANIFEST.json` gives each file's URL, retrieval time, SHA-256 and ETag; `test_fixtures.py` checks the copies still match it.

These are the files as served on 22 December 2026, in the order served. The site's index names the capability credential's schema at https://everydayai.link/schema/contract/1.0/capability ; that file is the shared contract's, not the site's, so it is not copied here: `MANIFEST.json` lists it under `notCopied` with its hash, and `test_fixtures.py` checks that hash against the pinned contract copy in `../contract-1.0/`. The site holds the current version, and a correction made there is not reflected here until the copies are refreshed.

These files are the work of Everyday AI Ltd and are not under this package's licence: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), attribute Everyday AI Ltd; words quoted from a rail's or an operator's own documents remain theirs. The capability credentials are signed with a development key and say so ("dev-key signed (ES256/P-256), non-production").

To refresh them, run `python tools/capture_fixtures.py` from the `python/` directory and review the diff of `MANIFEST.json`.
