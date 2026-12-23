# airflow-provider-assayed

The Assayed provider brings into Airflow a structured reading of how each agent payment method works, and of what happens when a payment on it goes wrong.

AI agents can now pay for the services they call, over several new payment protocols, and each protocol documents its own rules: when a payment counts as final, whether refunds are supported, who bears the fees, how errors and repeated requests are handled. Everyday AI Ltd reads those documents and sets out what they say under the same headings for every payment method; each statement names its sources and the date they were read, and a heading not yet documented reads "pending". The provider gives Airflow that record: a connection, a task that reads it as rows, a sensor that waits until it changes, and two read-only lookups that an agent task can call to look up what the record says about a payment method and cite it. The provider makes no payment and holds no money or keys; it does not rank or score payment methods, and it does not recommend one. It is meant for data and platform teams in organisations that build or run agents that pay, and for researchers who follow how these protocols change.

## Install

```
pip install airflow-provider-assayed
pip install 'airflow-provider-assayed[ai]'      # the two lookups as agent tools, through Airflow's AI provider
pip install 'airflow-provider-assayed[verify]'  # signature checks
```

Apache Airflow 3.4.1 or later, Python 3.11 or later. The CHANGELOG says which versions each release was run on.

## What is in this release

- **Connection type `assayed`** and **`AssayedHook`**: which site to read. With no connection named `assayed_default`, the publisher's site is read.
- **`AssayedReadCapabilitiesOperator`**: loads every rail's capability credential as plain rows, in the order the list is served, each row carrying the publisher's notices and the attribution. With `check_signatures=True` (needs the `verify` extra) each row also carries the signature check result.
- **`AssayedCapabilitiesChangeSensor`**: waits until the published rail list or any credential differs from a fingerprint you give it, and returns the new fingerprint.
- **Two read-only lookups**, `AssayedHook.list_rails` and `AssayedHook.get_rail_capabilities`: the first returns the listed rails in the order served, each with its `railId` and `displayName`; the second returns everything the data states about one rail, by its `railId`, and for a `railId` the data does not list, the railIds it does list. Both return the data as served, with the publisher's notices in full. Airflow's AI provider can offer them to an agent as tools through its `HookToolset`; only the methods named in `allowed_methods` are offered.
- **Example pipelines** in `assayed_airflow/example_dags/`: a nightly load, a change watch, and an agent task that uses the two lookups (it needs the `ai` extra and an AI connection of your own).

Before every read, `assayed` checks the publisher's posture file (https://data.assayed.dev/posture.json) and refuses to read a surface that is not listed there as live; the operator, the sensor and the lookups fail rather than return anything in that case.

## What a request carries

Every request the provider makes is an HTTP GET for one of the published files. It carries the User-Agent `assayed/<reader version> airflow-provider-assayed/<provider version>`, so the site can count requests from Airflow apart from others, and the standard HTTP headers (`Accept`, and `If-None-Match` when a file is already cached). Nothing else about you, your pipeline or your data is sent, beyond what any HTTP request shows the server it reaches, such as the address it comes from. The provider's own system test, which the source repository is scheduled to run once a day, appends ` system-test` to the User-Agent. When the company counts use of the provider from the site's request logs, it leaves out requests whose User-Agent ends in ` system-test`.

The site's host refuses requests that carry Python's default User-Agent (`Python-urllib/3.x`) with HTTP 403. The provider reads through `assayed`, which sends its own. A task of yours that fetches the published files with `urllib` directly needs its own User-Agent, for example `urllib.request.Request(url, headers={"User-Agent": "my-pipeline/1.0"})`.

## Notices and attribution

Every row keeps `list_notice` (the notice published with the rail list) and `subject["notice"]` (the credential's own), and its `attribution` names the publisher and its site. At this release, the publisher signs its credentials with a development key and says so. A matching signature shows only that the file has not changed since it was signed with the key the publisher's issuer document lists; it is not a production trust guarantee.

## Licence

Apache-2.0 (see LICENSE and NOTICE). Copyright 2026 Everyday AI Ltd.
