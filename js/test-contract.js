// The reader against the shared contract's test records, pinned in python/tests/fixtures/contract-1.0/
// (shared with the Python tests). Mirrors python/tests/test_capabilities_contract.py.
//
// Every record goes through the reader's real entry point, its injectable fetch: a site is served from
// the capability-data fixtures with the rail list and the credentials replaced by the contract's records
// (a credential's JWT payload replaced, its header and signature kept).
//
// Valid records come back verbatim and in the served order. Invalid records: what the reader does with
// each today is recorded as a plain fact (it accepts them; it does not validate against the contract),
// then what the reader received is validated against the pinned contract with Ajv, asserting the
// refusals each record names. Ajv is a development dependency only (pinned as the contract pins it),
// never a dependency of the published package; without it installed the validation tests skip.
// The served data (captured from https://data.assayed.dev/ on 2026-12-22) is validated too: the contract
// refuses none of it, and a changed copy is refused.
// No test relies on `format` (Ajv runs with validateFormats: false, by the contract's rule). The rail
// shape (which rail) has no entry point in the reader, so its records are only validated.
//
// Run: node --test test-contract.js

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { describe, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

import { CapabilityReadError, CapabilityReader, SourceUnavailable, getRailCapabilities, listRails } from "./capabilities.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const PIN = resolve(HERE, "..", "python", "tests", "fixtures", "contract-1.0");
const SITE = resolve(HERE, "..", "python", "tests", "fixtures", "capability-data");
const SOURCE = /^Source: contract commit ([0-9a-f]{40})\.$/gm;
const AJV = join(HERE, "node_modules", "ajv", "dist", "2020.js");
const BASE = "https://contract.test/";
const COMBINING = new Set(["allOf", "anyOf", "oneOf", "if", "then", "else", "$ref", "$dynamicRef"]);
const RAILS = ["R1", "R2", "R6", "R9", "R10", "R11"];

const READER_TODAY = {
  "capability-list/invalid/alg-missing.case.json": "accepted",
  "capability-list/invalid/newline-validfrom.case.json": "accepted",
  "capability-list/invalid/newline-vc.case.json": "SourceUnavailable",
  "capability-list/invalid/railkey-mismatch.case.json": "accepted",
  "capability-list/invalid/railname-in-entry.case.json": "accepted",
  "capability-list/invalid/schema-missing.case.json": "accepted",
  "capability-list/invalid/schema-of-another-version.case.json": "accepted",
  "capability/invalid/credential-schema-missing.case.json": "accepted",
  "capability/invalid/credential-schema-of-another-version.case.json": "accepted",
  "capability/invalid/credential-schema-type.case.json": "accepted",
  "capability/invalid/railkey-of-another-rail.case.json": "accepted",
  "capability/invalid/served-today.case.json": "accepted",
  "capability/invalid/top-level-field.case.json": "accepted",
};

function compare(a, b) {
  const x = a.join("\u0000");
  const y = b.join("\u0000");
  return x < y ? -1 : x > y ? 1 : 0;
}

const readJson = (path) => JSON.parse(readFileSync(path, "utf-8"));
const walk = (dir) =>
  readdirSync(dir).sort().flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
const cases = (shape, kind) => walk(join(PIN, "cases", "1.0", shape, kind)).filter((p) => p.endsWith(".case.json"));
const caseName = (path) => relative(join(PIN, "cases", "1.0"), path).split("\\").join("/");

const b64url = (text) => Buffer.from(text, "utf-8").toString("base64url");
const jwtOf = (envelope) => JSON.parse(Buffer.from(envelope).toString("utf-8")).id.split(",").slice(1).join(",");
const payloadOf = (envelope) => JSON.parse(Buffer.from(jwtOf(envelope).split(".")[1], "base64url").toString("utf-8"));

function withPayload(envelope, payload) {
  const [header, , signature] = jwtOf(envelope).split(".");
  const document = JSON.parse(Buffer.from(envelope).toString("utf-8"));
  document.id = `${document.id.split(",")[0]},${[header, b64url(JSON.stringify(payload)), signature].join(".")}`;
  return Buffer.from(JSON.stringify(document), "utf-8");
}

function servedFiles() {
  return new Map(walk(SITE).map((path) => [relative(SITE, path).split("\\").join("/"), readFileSync(path)]));
}

function site(listInstance, payloads = {}) {
  const files = servedFiles();
  if (listInstance !== undefined) files.set("capabilities/index.json", Buffer.from(JSON.stringify(listInstance), "utf-8"));
  for (const [railId, payload] of Object.entries(payloads)) {
    const path = `capabilities/${railId}.vc.json`;
    files.set(path, withPayload(files.get(path), payload));
  }
  return files;
}

function readerFor(files) {
  const fetcher = async (url) => {
    const path = url.startsWith(BASE) ? url.slice(BASE.length) : null;
    if (!files.has(path)) throw new SourceUnavailable(`${url}: not served`);
    return new Uint8Array(files.get(path));
  };
  return new CapabilityReader({ baseUrl: BASE, fetch: fetcher });
}

const validList = () => readJson(cases("capability-list", "valid")[0]).instance;
const validPayloads = () =>
  Object.fromEntries(cases("capability", "valid").map((p) => readJson(p).instance).map((i) => [i.credentialSubject.railId, i]));

let ajvModule;
if (existsSync(AJV)) ajvModule = (await import(pathToFileURL(AJV).href)).default;
const NEEDS_AJV = ajvModule ? false : "needs the development dependency Ajv (npm ci)";

function validator(shape) {
  const ajv = new ajvModule({ allErrors: true, strictTypes: false, validateFormats: false });
  ajv.addKeyword("$anchor");
  const schemas = Object.fromEntries(["rail", "capability", "capability-list"].map((name) => [name, readJson(join(PIN, "src", "1.0", `${name}.schema.json`))]));
  for (const schema of Object.values(schemas)) ajv.addSchema(schema);
  return ajv.compile({ $ref: schemas[shape].$id });
}

function leaves(validate, instance) {
  validate(instance);
  const found = new Map();
  for (const error of validate.errors ?? []) {
    if (!COMBINING.has(error.keyword)) found.set(`${error.instancePath}\u0000${error.keyword}`, [error.instancePath, error.keyword]);
  }
  return [...found.values()].sort(compare);
}

function refusals(validate, instance) {
  validate(instance);
  const found = new Map();
  for (const error of validate.errors ?? []) {
    if (COMBINING.has(error.keyword)) continue;
    const field = error.params.additionalProperty ?? error.params.missingProperty ?? error.message;
    found.set(`${error.instancePath}\u0000${error.keyword}\u0000${field}`, [error.instancePath, error.keyword, field]);
  }
  return [...found.values()];
}

describe("the pinned contract", () => {
  const manifest = new Map(
    readFileSync(join(PIN, "MANIFEST.sha256"), "utf-8").split("\n").filter(Boolean).map((line) => {
      const [digest, name] = line.split("  ");
      return [name, digest];
    }),
  );

  test("every pinned file matches the manifest", () => {
    const pinned = walk(PIN).filter((p) => !p.endsWith("MANIFEST.sha256") && !p.endsWith("README.md"));
    assert.equal(pinned.length, 31);
    for (const path of pinned) {
      const name = relative(PIN, path).split("\\").join("/");
      assert.equal(createHash("sha256").update(readFileSync(path)).digest("hex"), manifest.get(name), name);
    }
  });

  const sources = () => [...readFileSync(join(PIN, "README.md"), "utf-8").matchAll(SOURCE)].map((match) => match[1]);

  test("the pin names one contract commit", () => {
    assert.equal(sources().length, 1);
  });

  test("the pin is the contract at its commit", { skip: !process.env.ASSAYED_CONTRACT_REPO && "set ASSAYED_CONTRACT_REPO to a clone of the contract's repository to check the pin against its commit" }, () => {
    const [commit] = sources();
    const shown = execFileSync("git", ["-C", process.env.ASSAYED_CONTRACT_REPO, "cat-file", "blob", `${commit}:MANIFEST.sha256`], { encoding: "utf-8" });
    const contract = new Set(shown.split("\n"));
    const pinned = readFileSync(join(PIN, "MANIFEST.sha256"), "utf-8").split("\n").filter(Boolean);
    assert.deepEqual(pinned.filter((line) => !contract.has(line)), []);
  });

  test("the pin holds no other shape", () => {
    const names = [...manifest.keys()];
    assert.deepEqual(names.filter((n) => n.startsWith("src/")).sort(), ["src/1.0/capability-list.schema.json", "src/1.0/capability.schema.json", "src/1.0/rail.schema.json"]);
    assert.deepEqual(names.filter((n) => !["src/1.0/", "cases/1.0/capability-list/", "cases/1.0/capability/", "cases/1.0/rail/"].some((p) => n.startsWith(p))), []);
    assert.ok(!existsSync(join(PIN, "bundle")));
  });
});

describe("valid records through the reader's injectable fetch", () => {
  const listCase = validList();
  const payloads = validPayloads();

  test("the rail list comes back verbatim and in order", async () => {
    const reader = readerFor(site(listCase, payloads));
    const railList = await reader.rails();
    assert.deepEqual(
      railList.rails.map((e) => [e.railId, e.railKey, e.displayName, e.credentialPath]),
      listCase.rails.map((r) => [r.railId, r.railKey, r.displayName, r.vc]),
    );
    assert.deepEqual(railList.notice, listCase.notice);
    const lookedUp = await listRails(reader);
    assert.deepEqual(lookedUp.rails, listCase.rails.map((r) => ({ railId: r.railId, railKey: r.railKey, displayName: r.displayName })));
    assert.deepEqual(lookedUp.notice, listCase.notice);
  });

  test("every credential comes back verbatim and in order", async () => {
    const reader = readerFor(site(listCase, payloads));
    const records = await reader.capabilities();
    assert.deepEqual(records.map((r) => r.railId), listCase.rails.map((r) => r.railId));
    for (const record of records) {
      const payload = payloads[record.railId];
      assert.deepEqual(record.subject, payload.credentialSubject, record.railId);
      assert.equal(record.validFrom, payload.validFrom ?? null);
      assert.equal(record.issuer, String(payload.issuer));
      assert.deepEqual([...record.credentialTypes], payload.type);
      const lookedUp = await getRailCapabilities(reader, record.railId);
      const { notice, ...entries } = payload.credentialSubject;
      assert.deepEqual(lookedUp.notice, notice);
      assert.deepEqual(lookedUp.entries, entries);
      assert.equal(lookedUp.entries.railKey, payload.credentialSubject.railKey);
      assert.equal(lookedUp.railKey, payload.credentialSubject.railKey);
      assert.equal(record.railKey, payload.credentialSubject.railKey);
      const notListed = await getRailCapabilities(reader, payload.credentialSubject.railKey);
      assert.equal(notListed.kind, "rail_not_listed"); // lookups match railId only
    }
  });

  test("what the reader received conforms", { skip: NEEDS_AJV }, () => {
    const files = site(listCase, payloads);
    assert.deepEqual(leaves(validator("capability-list"), JSON.parse(files.get("capabilities/index.json"))), []);
    for (const railId of Object.keys(payloads)) {
      assert.deepEqual(leaves(validator("capability"), payloadOf(files.get(`capabilities/${railId}.vc.json`))), [], railId);
    }
  });
});

describe("invalid records through the reader's injectable fetch", () => {
  function* servedCases() {
    for (const path of cases("capability-list", "invalid")) {
      const record = readJson(path);
      const files = site(record.instance, validPayloads());
      yield { path, record, files, received: JSON.parse(files.get("capabilities/index.json")), shape: "capability-list" };
    }
    for (const path of cases("capability", "invalid")) {
      const record = readJson(path);
      const railId = record.instance.credentialSubject.railId;
      const files = site(validList(), { ...validPayloads(), [railId]: record.instance });
      yield { path, record, files, received: payloadOf(files.get(`capabilities/${railId}.vc.json`)), shape: "capability" };
    }
  }

  async function outcome(files) {
    const reader = readerFor(files);
    try {
      await listRails(reader);
      await reader.capabilities();
      for (const entry of (await reader.rails()).rails) await getRailCapabilities(reader, entry.railId);
    } catch (error) {
      if (error instanceof CapabilityReadError) return error.constructor.name;
      throw error;
    }
    return "accepted";
  }

  test("what the reader does with each invalid record today", async () => {
    const seen = {};
    for (const { path, files } of servedCases()) seen[caseName(path)] = await outcome(files);
    assert.deepEqual(seen, READER_TODAY);
  });

  test("what the reader received fails with the refusals the record names", { skip: NEEDS_AJV }, () => {
    for (const { path, record, received, shape } of servedCases()) {
      assert.deepEqual(received, record.instance, caseName(path));
      assert.deepEqual(leaves(validator(shape), received), [...record.expect.leaves].sort(compare), caseName(path));
    }
  });
});

describe("rail records (no entry point in the reader; validated only)", () => {
  test("each rail record is refused as it names", { skip: NEEDS_AJV }, () => {
    for (const path of [...cases("rail", "valid"), ...cases("rail", "invalid")]) {
      const record = readJson(path);
      assert.deepEqual(leaves(validator("rail"), record.instance), [...record.expect.leaves].sort(compare), caseName(path));
    }
  });
});

describe("the served data against the contract", () => {
  function* served() {
    const files = servedFiles();
    yield ["capabilities/index.json", JSON.parse(files.get("capabilities/index.json")), "capability-list"];
    for (const rail of RAILS) yield [`capabilities/${rail}.vc.json`, payloadOf(files.get(`capabilities/${rail}.vc.json`)), "capability"];
  }

  test("the contract refuses none of the served data", { skip: NEEDS_AJV }, () => {
    const found = [];
    for (const [name, document, shape] of served()) for (const refusal of refusals(validator(shape), document)) found.push([name, ...refusal]);
    assert.deepEqual(found, []);
  });

  test("a changed copy of the served data is refused", { skip: NEEDS_AJV }, () => {
    const documents = Object.fromEntries([...served()].map(([name, document]) => [name, document]));
    const list = structuredClone(documents["capabilities/index.json"]);
    list.rails[0].railName = "a name";
    assert.deepEqual(refusals(validator("capability-list"), list).sort(compare), [["/rails/0", "additionalProperties", "railName"]]);
    const subject = structuredClone(documents["capabilities/R1.vc.json"]);
    delete subject.credentialSchema;
    assert.deepEqual(refusals(validator("capability"), subject).sort(compare), [["", "required", "credentialSchema"]]);
  });

  test("the served rails and keys are the contract records' rails, in the same order", () => {
    const documents = Object.fromEntries([...served()].map(([name, document]) => [name, document]));
    const target = validList().rails.map((e) => [e.railId, e.railKey]);
    assert.deepEqual(documents["capabilities/index.json"].rails.map((e) => [e.railId, e.railKey]), target);
    for (const [railId, railKey] of target) {
      const subject = documents[`capabilities/${railId}.vc.json`].credentialSubject;
      assert.deepEqual([subject.railId, subject.railKey], [railId, railKey], railId);
    }
  });
});
