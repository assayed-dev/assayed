# Assayed

Assayed reads the capability data that Everyday AI Ltd publishes on payment methods for software agents (a payment method an agent can pay over is called a rail here): for each rail, what its own documents say under the same headings, each statement with its sources and the date they were read, and "pending" where a heading is not yet documented. The packages return that data as it is served, in the order it is served, with the publisher's notices attached.

They make no payment and hold no money or keys. They do not rank or score payment methods, and they do not recommend one.

## Start here

| You are writing | Install | Then read |
|---|---|---|
| Python | `pip install assayed` | [python/README.md](python/README.md) |
| JavaScript or TypeScript (Node 18 or later) | `npm install assayed` | [js/README.md](js/README.md) |
| An Apache Airflow pipeline | `pip install airflow-provider-assayed` (imported as `assayed_airflow`) | [airflow/README.md](airflow/README.md) |

```python
from assayed.capabilities import CapabilityReader

reader = CapabilityReader()
for record in reader.capabilities():  # every rail, in the order served
    cell = record.subject["finalityModelClass"]
    print(record.display_name, cell["value"], cell["provenance"]["label"])
```

The JavaScript form is in [js/README.md](js/README.md). The Python and JavaScript packages also carry Wilson score intervals for measured rates, the function the first release (0.0.1) published.

## What to expect

- The data is published at https://data.assayed.dev/ with its own notices. The publisher states the order in these words: "Rails are listed alphabetically by rail name. That ordering is fixed and carries no performance meaning."
- Before every read the reader fetches the publisher's posture file and reads only what it lists as live; otherwise it raises `PostureRefusal` and reads nothing.
- At this release, the publisher signs its credentials with a development key and says so. A matching signature shows only that a file has not changed since it was signed.
- Everything is read from one publisher's site. The tests use copies of the published files (`python/tests/fixtures/`), so they run offline.

## Questions and corrections

If you speak for a rail or a facilitator named in the data and believe a statement about it is wrong: https://reply.agentic-paybench.dev/ . Anything else, including an error you have found: mblake@everydayai.link . A security problem in this code: see [SECURITY.md](SECURITY.md).

## Running the tests

The commands assume [uv](https://docs.astral.sh/uv/) and Node 22. Installing needs the network; the tests themselves read local copies of the published files, apart from two tests of the live site that run only when `ASSAYED_LIVE=1` is set: the Python reader's live read, and the Airflow provider's system test.

The Python reader, with the signature extra and the schema validator its contract tests use:

```
cd python && uv venv --python 3.12 && uv pip install '.[verify]' -r tests/requirements-contract.txt && .venv/bin/python -m unittest discover -s tests
```

The JavaScript reader and its type check:

```
cd js && npm ci && npm test && npm run typecheck
```

The Airflow provider, in the environment it was tested in for this release:

```
cd airflow && uv venv --python 3.12 && uv pip install -r tests/tested-environment.txt ../python '.[ai,verify]' && .venv/bin/python -m pytest tests
```

This repository's own check that every file in it is listed in `public-manifest.toml` with the reason it is public:

```
python3 -m unittest discover -s tests
```

The continuous integration workflow (`.github/workflows/ci.yml`) runs these, the Python reader on 3.11 as well, and builds the five release files and prints their SHA-256 hashes, so anyone can compare them with the files on PyPI and npm.

The Airflow provider's system test runs the provider against the live record at https://data.assayed.dev/, read only and with no credentials: every listed rail has a record whose signature matches the published key, both agent lookups answer for every listed rail, and two of the example pipelines run. Its negative control runs the same test against a local copy of the record with planted faults, which it must fail. One of those faults, a credential changed after it was signed, is caught only by the test's signature check: the example pipelines read without checking signatures, which the operator does only with `check_signatures=True` (and the `verify` extra). In the provider's environment above:

```
cd airflow && ASSAYED_LIVE=1 .venv/bin/python -m pytest tests/system && .venv/bin/python -I tests/system/negative_controls.py
```

A scheduled workflow (`.github/workflows/live-record.yml`) is scheduled to run both once a day; its results are public on the repository's Actions page. A failed run reports on the company's published record or the provider, not on any rail. A day on which the publisher's posture withholds the data shows as a failed run: the provider refuses to read, as designed. The test's requests carry the provider's User-Agent with ` system-test` appended. When the company counts use of the provider from the site's request logs, it leaves out requests whose User-Agent ends in ` system-test`.

## Publisher

Assayed is published by Everyday AI Limited, registered in England and Wales, company number 15024600. mblake@everydayai.link

## Licence

Apache License 2.0 ([LICENSE](LICENSE) and [NOTICE](NOTICE)), including the copies of the shared contract's schemas and test records under `python/tests/fixtures/contract-1.0/`. The copies of published data under `python/tests/fixtures/capability-data/` are not under that licence: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), attribute Everyday AI Ltd; words quoted from a rail's or an operator's own documents remain theirs. See [their README](python/tests/fixtures/capability-data/README.md).
