// Tests of the capability reader against a local server serving the shared fixtures
// (python/tests/fixtures/capability-data), with ETags and 304s. Mirrors the Python tests,
// including the negative controls and the intent-free checks.

import assert from "node:assert/strict";
import { createHash, webcrypto } from "node:crypto";
import { readFileSync, existsSync, statSync } from "node:fs";
import { execFile } from "node:child_process";
import { createServer } from "node:http";
import { dirname, join, resolve, sep } from "node:path";
import { after, before, beforeEach, describe, test } from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

import * as capabilities from "./capabilities.js";
import {
  CapabilityReadError,
  SourceFormatError,
  CapabilityReader,
  PostureRefusal,
  SURFACE_CAPABILITIES,
  checkSignature,
  createHttpFetcher,
} from "./capabilities.js";

// Taken from the namespace, so a missing lookup fails its own tests rather than the whole file.
const { getRailCapabilities, listRails } = capabilities;

const HERE = dirname(fileURLToPath(import.meta.url));
const FIXTURES = resolve(HERE, "..", "python", "tests", "fixtures", "capability-data");
const readFixture = (path) => readFileSync(join(FIXTURES, path));
const fixtureJson = (path) => JSON.parse(readFixture(path).toString("utf-8"));
const SERVED = fixtureJson("capabilities/index.json");
const SERVED_ORDER = SERVED.rails.map((rail) => rail.railId);
const LIVE_POSTURE = fixtureJson("posture.json");
const ISSUER_DOCUMENT = fixtureJson(".well-known/did.json");

const overrides = new Map();
const requests = [];
let server;
let baseUrl;

function body(path) {
  if (overrides.has(path)) return overrides.get(path);
  const target = resolve(FIXTURES, path);
  if (!target.startsWith(FIXTURES + sep) || !existsSync(target) || !statSync(target).isFile()) return null;
  return readFileSync(target);
}

before(async () => {
  server = createServer((req, res) => {
    const path = req.url.split("?")[0].replace(/^\/+/, "");
    requests.push({ path, ifNoneMatch: req.headers["if-none-match"], userAgent: req.headers["user-agent"] });
    const content = body(path);
    if (content === null) {
      res.writeHead(404).end();
      return;
    }
    const etag = `"${createHash("sha256").update(content).digest("hex")}"`;
    if (req.headers["if-none-match"] === etag) {
      res.writeHead(304, { ETag: etag }).end();
      return;
    }
    res.writeHead(200, { "Content-Type": "application/json", ETag: etag }).end(content);
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  baseUrl = `http://127.0.0.1:${server.address().port}/`;
});

after(() => server.close());

beforeEach(() => {
  overrides.clear();
  requests.length = 0;
});

const reader = () => new CapabilityReader({ baseUrl });
const postureWith = (changes) => Buffer.from(JSON.stringify({ ...LIVE_POSTURE, ...changes }));
const liveWithout = (surface) => LIVE_POSTURE.surfaces_live.filter((s) => s !== surface);

describe("posture gate", () => {
  test("the live posture is read as published", async () => {
    const posture = await reader().posture();
    assert.equal(posture.regulatoryPosture, "OFFLINE_TESTNET_ONLY");
    assert.ok(posture.surfacesLive.includes(SURFACE_CAPABILITIES));
    assert.deepEqual(posture.raw, LIVE_POSTURE);
  });

  test("a live surface is allowed; a gated or unlisted one is refused", async () => {
    await reader().require(SURFACE_CAPABILITIES);
    await assert.rejects(reader().require("scored_query"), PostureRefusal);
    await assert.rejects(reader().require("not_a_surface"), PostureRefusal);
  });

  // Negative controls: each served posture must refuse.
  const variants = {
    "capabilities moved to inert": () =>
      postureWith({ surfaces_live: liveWithout(SURFACE_CAPABILITIES), surfaces_inert: { ...LIVE_POSTURE.surfaces_inert, [SURFACE_CAPABILITIES]: "gated" } }),
    "capabilities missing from live": () => postureWith({ surfaces_live: liveWithout(SURFACE_CAPABILITIES) }),
    "capabilities listed live and inert": () =>
      postureWith({ surfaces_inert: { ...LIVE_POSTURE.surfaces_inert, [SURFACE_CAPABILITIES]: "gated" } }),
    "a renamed posture value with capabilities gated": () =>
      postureWith({ regulatory_posture: "SOMETHING_NEW", surfaces_live: liveWithout(SURFACE_CAPABILITIES), surfaces_inert: { ...LIVE_POSTURE.surfaces_inert, [SURFACE_CAPABILITIES]: "gated" } }),
    "posture not an object": () => Buffer.from("[]"),
    "posture without a value": () => {
      const { regulatory_posture: _dropped, ...rest } = LIVE_POSTURE;
      return Buffer.from(JSON.stringify(rest));
    },
    "posture value not a string": () => postureWith({ regulatory_posture: 1 }),
    "surfaces_live a string": () => postureWith({ surfaces_live: SURFACE_CAPABILITIES }),
    "surfaces_live with a non-name": () => postureWith({ surfaces_live: [SURFACE_CAPABILITIES, 1] }),
    "surfaces_inert not an object": () => postureWith({ surfaces_inert: ["scored_query"] }),
    "garbled posture": () => Buffer.from("{not json"),
    "posture without surfaces_live": () => {
      const { surfaces_live: _dropped, ...rest } = LIVE_POSTURE;
      return Buffer.from(JSON.stringify(rest));
    },
    "missing posture file": () => null,
  };
  for (const [name, make] of Object.entries(variants)) {
    test(`refuses: ${name}`, async () => {
      overrides.set("posture.json", make());
      await assert.rejects(reader().require(SURFACE_CAPABILITIES), PostureRefusal);
    });
  }

  // The posture's name is not a reason to refuse: a renamed value and a new gate are read through.
  test("a renamed posture value is read through and returned as published", async () => {
    overrides.set("posture.json", postureWith({ regulatory_posture: "SOMETHING_NEW" }));
    await reader().require(SURFACE_CAPABILITIES);
    assert.equal((await reader().posture()).regulatoryPosture, "SOMETHING_NEW");
  });

  for (const state of ["closed", "open"]) {
    test(`a new gate, ${state}, is read through`, async () => {
      overrides.set("posture.json", postureWith({ gates: { ...LIVE_POSTURE.gates, G_NEW: state } }));
      await reader().require(SURFACE_CAPABILITIES);
    });
  }

  test("refuses: missing index", async () => {
    overrides.set("index.json", null);
    await assert.rejects(reader().require(SURFACE_CAPABILITIES), PostureRefusal);
  });
});

describe("transport", () => {
  test("the second read is a conditional request answered 304", async () => {
    const fetcher = createHttpFetcher();
    const r = new CapabilityReader({ baseUrl, fetch: fetcher });
    await r.posture();
    await r.posture();
    const postureRequests = requests.filter((q) => q.path === "posture.json");
    assert.equal(postureRequests[0].ifNoneMatch, undefined);
    assert.ok(postureRequests[1].ifNoneMatch);
    assert.ok(fetcher.notModified >= 1);
  });

  test("the User-Agent names only the package", async () => {
    await reader().posture();
    assert.deepEqual([...new Set(requests.map((q) => q.userAgent))], [`assayed/${capabilities.VERSION}`]);
  });

  test("the version matches package.json", () => {
    assert.equal(capabilities.VERSION, JSON.parse(readFileSync(join(HERE, "package.json"), "utf-8")).version);
  });

  test("paths outside the site and plain http to other hosts are refused", () => {
    for (const path of ["/etc/passwd", "../index.json", "https://example.org/x.json"]) {
      assert.throws(() => reader().url(path), SourceFormatError);
    }
    assert.throws(() => new CapabilityReader({ baseUrl: "http://data.assayed.dev/" }), RangeError);
  });
});

describe("rails and capability records", () => {
  test("rails come back in the served order, with the notice verbatim", async () => {
    const list = await reader().rails();
    assert.deepEqual(list.rails.map((r) => r.railId), SERVED_ORDER);
    assert.deepEqual(list.notice, SERVED.notice);
    assert.equal(
      list.notice.fixedOrderingStatement,
      "Rails are listed alphabetically by rail name. That ordering is fixed and carries no performance meaning.",
    );
    assert.ok(list.signingNote.includes("non-production"));
  });

  test("a reordered list is returned as served, never sorted", async () => {
    overrides.set("capabilities/index.json", Buffer.from(JSON.stringify({ ...SERVED, rails: [...SERVED.rails].reverse() })));
    const list = await reader().rails();
    assert.deepEqual(list.rails.map((r) => r.railId), [...SERVED_ORDER].reverse());
  });

  test("the old module name is gone, with no alias", async () => {
    await assert.rejects(import("./oracle.js"));
    const pkg = JSON.parse(readFileSync(join(HERE, "package.json"), "utf-8"));
    assert.ok(!("./oracle" in pkg.exports));
    assert.ok(!pkg.files.some((name) => name.includes("oracle")));
  });

  test("the reader exposes no railName, and reads a list without one", async () => {
    // railName is not part of the public list from contract version 1.0.
    const list = await reader().rails();
    assert.ok(list.rails.every((entry) => !("railName" in entry)));
    assert.ok(!("railName" in (await reader().capability(SERVED_ORDER[0]))));
    const stripped = { ...SERVED, rails: SERVED.rails.map(({ railName, ...rest }) => rest) };
    overrides.set("capabilities/index.json", Buffer.from(JSON.stringify(stripped)));
    assert.deepEqual((await reader().rails()).rails.map((r) => r.railId), SERVED_ORDER);
    assert.equal((await reader().capability(SERVED_ORDER[0])).railId, SERVED_ORDER[0]);
  });

  test("every record is the published subject with its notices", async () => {
    const records = await reader().capabilities();
    assert.deepEqual(records.map((r) => r.railId), SERVED_ORDER);
    for (const record of records) {
      const payload = JSON.parse(Buffer.from(fixtureJson(`capabilities/${record.railId}.vc.json`).id.split(",")[1].split(".")[1], "base64url").toString());
      assert.deepEqual(record.subject, payload.credentialSubject);
      assert.ok("notice" in record.subject);
      assert.deepEqual(record.listNotice, SERVED.notice);
      assert.ok(record.credentialTypes.includes("RailCapabilityCredential"));
    }
  });

  test("an unlisted rail id is an error; a credential for another rail or not enveloped is rejected", async () => {
    await assert.rejects(reader().capability("R99"), CapabilityReadError);
    const [first, second] = SERVED_ORDER;
    overrides.set(`capabilities/${first}.vc.json`, readFixture(`capabilities/${second}.vc.json`));
    await assert.rejects(reader().capability(first), SourceFormatError);
    overrides.set(`capabilities/${first}.vc.json`, Buffer.from('{"type": "Something"}'));
    await assert.rejects(reader().capability(first), SourceFormatError);
  });

  test("reads are refused when the posture gates capabilities", async () => {
    overrides.set("posture.json", postureWith({ surfaces_live: liveWithout(SURFACE_CAPABILITIES) }));
    await assert.rejects(reader().rails(), PostureRefusal);
    await assert.rejects(reader().capabilities(), PostureRefusal);
  });
});

describe("signatures", () => {
  const b64url = (bytes) => Buffer.from(bytes).toString("base64url");

  test("every published credential matches the published key; never a production key", async () => {
    const r = reader();
    for (const record of await r.capabilities()) {
      const check = await r.checkSignature(record);
      assert.equal(check.signatureValid, true, `${record.railId}: ${check.detail}`);
      assert.equal(check.productionKey, false);
      assert.equal(check.keyNote, ISSUER_DOCUMENT["x-note"]);
    }
  });

  // Negative controls: each must come back not valid.
  test("tampered payload, different key, other issuer, key not for assertion, other algorithm", async () => {
    const [record] = await reader().capabilities();
    const [header, payload, signature] = record.jwt.split(".");
    const claims = JSON.parse(Buffer.from(payload, "base64url").toString());
    claims.credentialSubject.displayName = "changed";
    const tampered = { ...record, jwt: `${header}.${b64url(JSON.stringify(claims))}.${signature}` };
    assert.equal((await checkSignature(tampered, ISSUER_DOCUMENT)).signatureValid, false);

    const pair = await webcrypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
    const other = await webcrypto.subtle.exportKey("jwk", pair.publicKey);
    const document = JSON.parse(JSON.stringify(ISSUER_DOCUMENT));
    Object.assign(document.verificationMethod[0].publicKeyJwk, { x: other.x, y: other.y });
    assert.equal((await checkSignature(record, document)).signatureValid, false);

    assert.equal((await checkSignature(record, { ...ISSUER_DOCUMENT, id: "did:jwk:somebody-else" })).signatureValid, false);
    assert.equal((await checkSignature(record, { ...ISSUER_DOCUMENT, assertionMethod: [] })).signatureValid, false);

    const noneHeader = b64url(JSON.stringify({ alg: "none", kid: ISSUER_DOCUMENT.assertionMethod[0] }));
    assert.equal((await checkSignature({ ...record, jwt: `${noneHeader}.${payload}.${signature}` }, ISSUER_DOCUMENT)).signatureValid, false);
  });
});

describe("agent lookups", () => {
  // listRails and getRailCapabilities: plain functions returning JSON-ready records, the same
  // records the Python reader returns (the parity test below runs it against this server).
  const NOT_LISTED = "The published capability data lists no rail with this railId.";
  const indexUrl = () => `${baseUrl}capabilities/index.json`;
  const subjectOf = (railId) =>
    JSON.parse(Buffer.from(fixtureJson(`capabilities/${railId}.vc.json`).id.split(",")[1].split(".")[1], "base64url").toString())
      .credentialSubject;
  const gateCapabilities = () => overrides.set("posture.json", postureWith({ surfaces_live: liveWithout(SURFACE_CAPABILITIES) }));

  test("listRails keeps the served order with railId, railKey and displayName only, and the notice whole", async () => {
    const record = await listRails(reader());
    assert.equal(record.kind, "rail_list");
    assert.deepEqual(record.rails, SERVED.rails.map(({ railId, railKey, displayName }) => ({ railId, railKey: railKey ?? null, displayName })));
    // The data as served on 22 December 2026 carries a railKey for every rail; each comes back as served.
    assert.ok(record.rails.every((rail) => typeof rail.railKey === "string" && rail.railKey.length > 0));
    assert.deepEqual(record.notice, SERVED.notice);
    assert.equal(record.source, indexUrl());
    assert.equal(record.attribution, capabilities.ATTRIBUTION);
  });

  test("listRails returns a null railKey where the list carries none", async () => {
    overrides.set("capabilities/index.json", Buffer.from(JSON.stringify({ ...SERVED, rails: SERVED.rails.map(({ railKey, ...rest }) => rest) })));
    assert.deepEqual((await listRails(reader())).rails.map((r) => r.railKey), SERVED.rails.map(() => null));
  });

  test("a reordered list is returned as served, never sorted", async () => {
    overrides.set("capabilities/index.json", Buffer.from(JSON.stringify({ ...SERVED, rails: [...SERVED.rails].reverse() })));
    assert.deepEqual((await listRails(reader())).rails.map((r) => r.railId), [...SERVED_ORDER].reverse());
  });

  test("one rail holds every published entry and the notice whole", async () => {
    for (const railId of SERVED_ORDER) {
      const record = await getRailCapabilities(reader(), railId);
      const subject = subjectOf(railId);
      assert.equal(record.kind, "rail_capabilities");
      assert.equal(record.railId, railId);
      assert.equal(record.displayName, subject.displayName);
      assert.deepEqual(record.notice, subject.notice);
      assert.ok(!("notice" in record.entries));
      assert.deepEqual({ ...record.entries, notice: record.notice }, subject);
      assert.equal(record.source, `${baseUrl}capabilities/${railId}.vc.json`);
      assert.equal(record.attribution, capabilities.ATTRIBUTION);
      assert.ok("validFrom" in record);
    }
  });

  test("one rail reads the list once", async () => {
    await getRailCapabilities(reader(), SERVED_ORDER[0]);
    assert.equal(requests.filter((r) => r.path === "capabilities/index.json").length, 1);
  });

  test("an unlisted rail id gives a not-listed record, not an error", async () => {
    for (const given of ["R99", "a", "r1", "", " R1", "../posture", 1]) {
      const record = await getRailCapabilities(reader(), given);
      assert.equal(record.kind, "rail_not_listed");
      assert.equal(record.railId, String(given));
      assert.equal(record.statement, NOT_LISTED);
      assert.deepEqual(record.listedRailIds, SERVED_ORDER);
      assert.deepEqual(record.notice, SERVED.notice);
      assert.equal(record.source, indexUrl());
    }
  });

  test("records are JSON-ready", async () => {
    const r = reader();
    for (const record of [await listRails(r), await getRailCapabilities(r, SERVED_ORDER[0]), await getRailCapabilities(r, "R99")]) {
      assert.deepEqual(JSON.parse(JSON.stringify(record)), record);
    }
  });

  test("both lookups refuse when the posture gates capabilities, on every path", async () => {
    gateCapabilities();
    await assert.rejects(listRails(reader()), PostureRefusal);
    await assert.rejects(getRailCapabilities(reader(), SERVED_ORDER[0]), PostureRefusal);
    await assert.rejects(getRailCapabilities(reader(), "R99"), PostureRefusal);
  });

  test("a list without its notice is refused, not returned bare", async () => {
    const { notice, ...bare } = SERVED;
    overrides.set("capabilities/index.json", Buffer.from(JSON.stringify(bare)));
    await assert.rejects(listRails(reader()), capabilities.SourceFormatError);
    await assert.rejects(getRailCapabilities(reader(), "R99"), capabilities.SourceFormatError);
  });

  test("both lookups refuse without a posture", async () => {
    overrides.set("posture.json", null);
    await assert.rejects(listRails(reader()), PostureRefusal);
    await assert.rejects(getRailCapabilities(reader(), "R99"), PostureRefusal);
  });

  test("no lookup record carries a verdict key", async () => {
    const VERDICT = /score|rank|recommend|best|optimal|prefer/i;
    const keys = (value, path = "record") =>
      Array.isArray(value)
        ? value.flatMap((item, i) => keys(item, `${path}[${i}]`))
        : value !== null && typeof value === "object"
          ? Object.entries(value).flatMap(([k, v]) => [...(VERDICT.test(k) ? [`${path}.${k}`] : []), ...keys(v, `${path}.${k}`)])
          : [];
    const r = reader();
    assert.deepEqual(keys(await listRails(r)), []);
    for (const railId of [...SERVED_ORDER, "R99"]) assert.deepEqual(keys(await getRailCapabilities(r, railId)), []);
  });

  test("Python and JavaScript return the same records and the same descriptions", async (t) => {
    const script = [
      "import json, sys",
      "sys.path.insert(0, sys.argv[1])",
      "from assayed.capabilities import CapabilityReader, get_rail_capabilities, list_rails",
      "def first(doc):",
      "    out = []",
      "    for line in (doc or '').splitlines():",
      "        if not line.strip():",
      "            if out: break",
      "            continue",
      "        out.append(line.strip())",
      "    return ' '.join(out)",
      "r = CapabilityReader(sys.argv[2])",
      "print(json.dumps({'list': list_rails(r), 'one': get_rail_capabilities(r, sys.argv[3]),",
      "    'none': get_rail_capabilities(r, 'R99'),",
      "    'docs': {'listRails': first(list_rails.__doc__), 'getRailCapabilities': first(get_rail_capabilities.__doc__)}}))",
    ].join("\n");
    let stdout;
    try {
      ({ stdout } = await promisify(execFile)("python3", ["-I", "-c", script, resolve(HERE, "..", "python", "src"), baseUrl, SERVED_ORDER[0]]));
    } catch (error) {
      if (error.code === "ENOENT") return t.skip("python3 is not available");
      throw error;
    }
    const python = JSON.parse(stdout);
    const r = reader();
    assert.deepEqual(python.list, await listRails(r));
    assert.deepEqual(python.one, await getRailCapabilities(r, SERVED_ORDER[0]));
    assert.deepEqual(python.none, await getRailCapabilities(r, "R99"));
    const source = readFileSync(join(HERE, "capabilities.js"), "utf-8");
    for (const name of ["listRails", "getRailCapabilities"]) {
      const block = source.match(new RegExp(`/\\*\\*((?:(?!\\*/)[\\s\\S])*)\\*/\\s*export async function ${name}\\b`));
      assert.ok(block, `${name} has a JSDoc block`);
      const lines = block[1].split("\n").map((line) => line.replace(/^\s*\*\s?/, "").trim());
      const start = lines.findIndex((line) => line);
      const end = lines.findIndex((line, i) => i > start && !line);
      assert.equal(lines.slice(start, end === -1 ? undefined : end).join(" "), python.docs[name], name);
    }
  });
});

describe("intent-free", () => {
  const INTENT_TOKENS = new Set(["amount", "payee", "payto", "asset", "assets", "price", "budget", "recipient", "spend", "wallet"]);
  const VERDICT = /score|rank|recommend|best|optimal|prefer/i;

  function parameterNames(fn) {
    const source = fn.toString();
    const open = source.indexOf("(");
    let depth = 0;
    let close = open;
    for (let i = open; i < source.length; i += 1) {
      if (source[i] === "(") depth += 1;
      if (source[i] === ")") depth -= 1;
      if (depth === 0) {
        close = i;
        break;
      }
    }
    return source.slice(open + 1, close).match(/[A-Za-z_$][\w$]*/g) ?? [];
  }

  function intentParameters(callables) {
    const found = [];
    for (const [name, fn] of callables) {
      for (const parameter of parameterNames(fn)) {
        const words = parameter.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase().split(/[\s_]+/);
        if (INTENT_TOKENS.has(parameter.toLowerCase()) || words.some((w) => INTENT_TOKENS.has(w))) found.push(`${name}(${parameter})`);
      }
    }
    return found;
  }

  function verdictKeys(value, path = "record") {
    const found = [];
    if (Array.isArray(value)) value.forEach((item, i) => found.push(...verdictKeys(item, `${path}[${i}]`)));
    else if (value !== null && typeof value === "object") {
      for (const [key, item] of Object.entries(value)) {
        if (VERDICT.test(key)) found.push(`${path}.${key}`);
        found.push(...verdictKeys(item, `${path}.${key}`));
      }
    }
    return found;
  }

  function publicCallables() {
    const callables = [];
    for (const [name, member] of Object.entries(capabilities)) {
      if (typeof member !== "function") continue;
      if (/^class\s/.test(member.toString())) {
        for (const method of Object.getOwnPropertyNames(member.prototype)) {
          callables.push([`${name}.${method}`, method === "constructor" ? member : member.prototype[method]]);
        }
      } else callables.push([name, member]);
    }
    return callables;
  }

  test("no public function or method takes a payment-intent parameter", () => {
    const callables = publicCallables();
    assert.ok(callables.some(([name]) => name === "CapabilityReader.capability"));
    assert.deepEqual(intentParameters(callables), []);
  });

  test("no returned record carries a verdict", async () => {
    const r = reader();
    assert.deepEqual(verdictKeys(await r.rails()), []);
    assert.deepEqual(verdictKeys(await r.capabilities()), []);
  });

  test("no path to a gated surface and no sorting", () => {
    const source = readFileSync(join(HERE, "capabilities.js"), "utf-8");
    assert.ok(!source.includes("scored_query"));
    assert.ok(!/\.sort\s*\(|\.toSorted\s*\(/.test(source));
  });

  // Negative controls: the checkers must catch planted violations.
  test("checkers catch planted violations", () => {
    function pick(railId, amount) {
      return railId;
    }
    const quote = ({ payTo, maxPrice }) => [payTo, maxPrice];
    assert.deepEqual(intentParameters([["pick", pick], ["quote", quote]]), ["pick(amount)", "quote(payTo)", "quote(maxPrice)"]);
    assert.deepEqual(verdictKeys({ railId: "R99", score: 0.9 }), ["record.score"]);
    assert.deepEqual(verdictKeys({ x: [{ recommendedRail: "R99" }] }), ["record.x[0].recommendedRail"]);
  });
});
