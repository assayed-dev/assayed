# assayed

Wilson score confidence intervals for measured rates, and a read-only reader for the capability data Everyday AI Ltd publishes on payment methods for software agents. No required dependencies.

When you measure how often something succeeds (requests that complete, jobs that finish, tests that pass), the raw rate hides how much you actually know. The Wilson score interval gives an honest range that stays inside 0 to 1 and behaves well for small samples and for rates near 0 or 1.

## Install

```
pip install assayed
```

## Use

```python
from assayed import wilson_interval

low, high = wilson_interval(481, 500)          # 95 percent by default
low, high = wilson_interval(8, 10, confidence=0.99)
```

`wilson_interval(successes, trials, confidence=0.95)` returns `(low, high)`. It raises `ValueError` if `trials` is below 1, if `successes` is outside 0 to `trials`, or if `confidence` is not strictly between 0 and 1.

A TypeScript and JavaScript version with the same function is published on npm as `assayed`.

## Reading the published capability data

`assayed.capabilities` reads the capability data that Everyday AI Ltd publishes at https://data.assayed.dev/ and returns it as it is served: the same values, in the same order, with the publisher's own notices attached. It does not re-order, score, filter by merit or suggest anything, and it takes no payment details. It only reads public files with HTTP GET requests and sends no data beyond the request itself. The publisher states the order in these words: "Rails are listed alphabetically by rail name. That ordering is fixed and carries no performance meaning."

```python
from assayed.capabilities import CapabilityReader

reader = CapabilityReader()
rail_list = reader.rails()  # in the order it is served
print(rail_list.notice["documentationStatement"])
print(rail_list.notice["fixedOrderingStatement"])

for record in reader.capabilities():  # every rail, same order
    cell = record.subject["finalityModelClass"]
    print(record.display_name, cell["value"], cell["provenance"]["label"])
```

The site's host refuses requests that carry Python's default User-Agent (`Python-urllib/3.x`) with HTTP 403. The reader sends its own (`assayed/<version>`). A request made with `urllib` directly needs its own User-Agent, for example `urllib.request.Request(url, headers={"User-Agent": "my-pipeline/1.0"})`.

Before every read the reader fetches the publisher's posture file (https://data.assayed.dev/posture.json). If the surface it is about to read is not listed there as live, or is listed as gated, or the posture file is missing or malformed, it raises `PostureRefusal` and reads nothing. The posture's name, `regulatory_posture`, is returned as published (`posture().regulatory_posture`); the reader decides from the surface lists alone.

Each record keeps the publisher's notices: `record.list_notice` is the notice published with the rail list and `record.subject["notice"]` is the credential's own. `record.attribution` names the publisher and its site.

### Checking signatures

```
pip install 'assayed[verify]'
```

```python
check = reader.check_signature(record)
check.signature_valid  # the signature matches the key published for its issuer
check.key_note         # the publisher's own statement about that key, verbatim
check.production_key   # False when the publisher marks its key non-production, None when it says nothing; never True
```

At this release, the publisher signs with a development key and says so ("dev-key signed (ES256/P-256), non-production"). A matching signature shows only that the file has not changed since it was signed with the key the publisher's issuer document lists; it is not a production trust guarantee.

### Two lookups for tools

`list_rails(reader)` and `get_rail_capabilities(reader, rail_id)` return the same data as JSON-ready dictionaries, for software that hands results to an AI agent as a tool. `list_rails` gives the listed rails, each with its `railId` and `displayName`, in the order served. `get_rail_capabilities` gives everything the data states about one rail, by its `railId` exactly as the list gives it; for a `railId` the data does not list, it returns a record of kind `rail_not_listed` with the railIds that are listed, rather than raising. Both carry the publisher's notices in full, the address read and the attribution.

```python
from assayed.capabilities import CapabilityReader, get_rail_capabilities, list_rails

reader = CapabilityReader()
listed = list_rails(reader)
records = [get_rail_capabilities(reader, rail["railId"]) for rail in listed["rails"]]  # every rail, same order
```

## Reference

E. B. Wilson (1927), "Probable inference, the law of succession, and statistical inference", Journal of the American Statistical Association 22(158), 209 to 212.

## Licence

Apache-2.0 (see LICENSE and NOTICE). Copyright 2026 Everyday AI Ltd. Version 0.0.1 was released under the MIT licence.
