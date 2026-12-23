# assayed

Wilson score confidence intervals for measured rates, and a read-only reader for the capability data Everyday AI Ltd publishes on payment methods for software agents. No dependencies.

When you measure how often something succeeds (requests that complete, jobs that finish, tests that pass), the raw rate hides how much you actually know. The Wilson score interval gives an honest range that stays inside 0 to 1 and behaves well for small samples and for rates near 0 or 1.

## Install

```
npm install assayed
```

## Use

```js
import { wilsonInterval } from "assayed";

const [low, high] = wilsonInterval(481, 500);              // 95 percent by default
const [low99, high99] = wilsonInterval(8, 10, { confidence: 0.99 });
```

`wilsonInterval(successes, trials, { confidence = 0.95 })` returns `[low, high]`. It throws a `RangeError` if `trials` is below 1, if `successes` is outside 0 to `trials`, or if `confidence` is not strictly between 0 and 1, and a `TypeError` if `successes` or `trials` is not an integer. Types are included.

A Python version with the same function is published on PyPI as `assayed`.

## Reading the published capability data

`assayed/capabilities` reads the capability data that Everyday AI Ltd publishes at https://data.assayed.dev/ and returns it as it is served: the same values, in the same order, with the publisher's own notices attached. It does not re-order, score, filter by merit or suggest anything, and it takes no payment details. It only reads public files with HTTP GET requests and sends no data beyond the request itself. No dependencies; Node 18 or later. The publisher states the order in these words: "Rails are listed alphabetically by rail name. That ordering is fixed and carries no performance meaning."

```js
import { CapabilityReader } from "assayed/capabilities";

const reader = new CapabilityReader();
const railList = await reader.rails(); // in the order it is served
console.log(railList.notice.documentationStatement);
console.log(railList.notice.fixedOrderingStatement);

for (const record of await reader.capabilities()) { // every rail, same order
  const cell = record.subject.finalityModelClass;
  console.log(record.displayName, cell.value, cell.provenance.label);
}
```

Before every read the reader fetches the publisher's posture file (https://data.assayed.dev/posture.json). If the surface it is about to read is not listed there as live, or is listed as gated, or the posture file is missing or malformed, it throws `PostureRefusal` and reads nothing. The posture's name, `regulatory_posture`, is returned as published (`(await posture()).regulatoryPosture`); the reader decides from the surface lists alone.

Each record keeps the publisher's notices: `record.listNotice` is the notice published with the rail list and `record.subject.notice` is the credential's own. `record.attribution` names the publisher and its site.

`await reader.checkSignature(record)` checks the credential's signature with the platform's WebCrypto. `signatureValid` says the signature matches the key published for its issuer; `keyNote` is the publisher's own statement about that key; `productionKey` is `false` when the publisher marks its key non-production, `null` when it says nothing, and never `true`. The publisher currently signs with a development key. A matching signature shows only that the file has not changed since it was signed with the key the publisher's issuer document lists; it is not a production trust guarantee.

### Two lookups for tools

`listRails(reader)` and `getRailCapabilities(reader, railId)` return the same data as JSON-ready objects, for software that hands results to an AI agent as a tool. `listRails` gives the listed rails, each with its `railId` and `displayName`, in the order served. `getRailCapabilities` gives everything the data states about one rail, by its `railId` exactly as the list gives it; for a `railId` the data does not list, it returns a record of kind `rail_not_listed` with the railIds that are listed, rather than throwing. Both carry the publisher's notices in full, the address read and the attribution.

```js
import { CapabilityReader, getRailCapabilities, listRails } from "assayed/capabilities";

const reader = new CapabilityReader();
const listed = await listRails(reader);
const records = [];
for (const rail of listed.rails) records.push(await getRailCapabilities(reader, rail.railId)); // every rail, same order
```

## Reference

E. B. Wilson (1927), "Probable inference, the law of succession, and statistical inference", Journal of the American Statistical Association 22(158), 209 to 212.

## Licence

Apache-2.0 (see LICENSE and NOTICE). Copyright 2026 Everyday AI Ltd. Version 0.0.1 was released under the MIT licence.
