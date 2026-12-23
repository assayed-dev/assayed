// Read the capability data that Everyday AI Ltd publishes at https://data.assayed.dev/ .
//
// The reader returns the published entries as they are served:
// the same values, in the same order, with the publisher's own notices attached.
// It never re-orders, filters by merit, scores or suggests anything, and it
// takes no payment parameters. Before every read it checks the publisher's
// posture file and refuses (throws PostureRefusal) unless the surface it is
// about to read is listed there as live. No dependencies; signatures are
// checked with the platform's WebCrypto.

export const VERSION = "0.1.0";
export const DEFAULT_BASE_URL = "https://data.assayed.dev/";
export const ATTRIBUTION = "Everyday AI Ltd, https://assayed.dev/";
// The reader decides from the posture's surface lists alone: a read is allowed
// only when its surface is listed in surfaces_live and not in surfaces_inert.
// regulatory_posture is returned as published and is not by itself a reason to
// refuse, so a renamed value does not stop reads; a missing or non-string value
// does, as does any file that cannot be read or has the wrong shape.
export const SURFACE_CAPABILITIES = "tier2_capabilities";
export const MAX_RESPONSE_BYTES = 5 * 1024 * 1024;

/** @typedef {import("./capabilities.js").Fetcher} Fetcher */
/** @typedef {import("./capabilities.js").Posture} Posture */
/** @typedef {import("./capabilities.js").RailEntry} RailEntry */
/** @typedef {import("./capabilities.js").RailList} RailList */
/** @typedef {import("./capabilities.js").CapabilityRecord} CapabilityRecord */
/** @typedef {import("./capabilities.js").SignatureCheck} SignatureCheck */
/** @typedef {import("./capabilities.js").RailListRecord} RailListRecord */
/** @typedef {import("./capabilities.js").RailCapabilitiesRecord} RailCapabilitiesRecord */
/** @typedef {import("./capabilities.js").RailNotListedRecord} RailNotListedRecord */

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);
const ENVELOPE_PREFIX = "data:application/vc+jwt,";

export class CapabilityReadError extends Error {}
export class SourceUnavailable extends CapabilityReadError {}
export class SourceFormatError extends CapabilityReadError {}
export class PostureRefusal extends CapabilityReadError {}

/**
 * An HTTP GET fetcher that reuses the cached body on a 304 response.
 * @param {{ timeoutMs?: number, userAgent?: string }} [options]
 * @returns {Fetcher & { notModified: number }}
 */
export function createHttpFetcher({ timeoutMs = 10000, userAgent = `assayed/${VERSION}` } = {}) {
  /** @type {Map<string, { etag: string, body: Uint8Array }>} */
  const cache = new Map();
  const fetcher = async (/** @type {string} */ url) => {
    /** @type {Record<string, string>} */
    const headers = { "User-Agent": userAgent, Accept: "application/json" };
    const cached = cache.get(url);
    if (cached) headers["If-None-Match"] = cached.etag;
    let response;
    try {
      response = await fetch(url, { method: "GET", headers, signal: AbortSignal.timeout(timeoutMs) });
    } catch (error) {
      throw new SourceUnavailable(`${url}: ${/** @type {Error} */ (error).message}`);
    }
    if (response.status === 304 && cached) {
      fetcher.notModified += 1;
      return cached.body;
    }
    if (!response.ok) throw new SourceUnavailable(`${url}: HTTP ${response.status}`);
    const body = new Uint8Array(await response.arrayBuffer());
    if (body.length > MAX_RESPONSE_BYTES) {
      throw new SourceUnavailable(`${url}: response larger than ${MAX_RESPONSE_BYTES} bytes`);
    }
    const etag = response.headers.get("etag");
    if (etag) cache.set(url, { etag, body });
    return body;
  };
  fetcher.notModified = 0;
  return fetcher;
}

/**
 * @param {string} baseUrl
 * @returns {string}
 */
function normaliseBaseUrl(baseUrl) {
  const parsed = new URL(baseUrl);
  if (!(parsed.protocol === "https:" || (parsed.protocol === "http:" && LOCAL_HOSTS.has(parsed.hostname)))) {
    throw new RangeError("baseUrl must use https (plain http is accepted only for localhost)");
  }
  return baseUrl.endsWith("/") ? baseUrl : `${baseUrl}/`;
}

/**
 * @param {Uint8Array} bytes
 * @param {string} url
 * @returns {any}
 */
function parseJson(bytes, url) {
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    throw new SourceFormatError(`${url}: not valid JSON`);
  }
}

/**
 * @param {unknown} value
 * @returns {value is Record<string, any>}
 */
function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/**
 * @param {unknown} document
 * @param {string} sourceUrl
 * @returns {Posture}
 */
function parsePosture(document, sourceUrl) {
  if (!isObject(document)) throw new PostureRefusal(`${sourceUrl}: posture is not a JSON object`);
  const value = document.regulatory_posture;
  const live = document.surfaces_live;
  const inert = document.surfaces_inert ?? {};
  if (typeof value !== "string") throw new PostureRefusal(`${sourceUrl}: regulatory_posture missing or not a string`);
  if (!Array.isArray(live) || !live.every((s) => typeof s === "string")) {
    throw new PostureRefusal(`${sourceUrl}: surfaces_live missing or not a list of names`);
  }
  if (!isObject(inert)) throw new PostureRefusal(`${sourceUrl}: surfaces_inert is not an object`);
  return Object.freeze({ regulatoryPosture: value, surfacesLive: [...live], surfacesInert: { ...inert }, sourceUrl, raw: document });
}

/**
 * @param {string} part
 * @returns {Uint8Array}
 */
function base64UrlToBytes(part) {
  const base64 = part.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (part.length % 4)) % 4);
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

/**
 * @param {string} part
 * @returns {any}
 */
function decodeJsonPart(part) {
  return JSON.parse(new TextDecoder().decode(base64UrlToBytes(part)));
}

/**
 * @param {unknown} envelope
 * @param {string} url
 * @returns {{ header: Record<string, any>, payload: Record<string, any>, jwt: string }}
 */
function unwrapCredential(envelope, url) {
  if (!isObject(envelope) || envelope.type !== "EnvelopedVerifiableCredential") {
    throw new SourceFormatError(`${url}: not an enveloped verifiable credential`);
  }
  const id = envelope.id;
  if (typeof id !== "string" || !id.startsWith(ENVELOPE_PREFIX)) {
    throw new SourceFormatError(`${url}: credential id is not a ${ENVELOPE_PREFIX} URL`);
  }
  const jwt = id.slice(ENVELOPE_PREFIX.length);
  const parts = jwt.split(".");
  if (parts.length !== 3) throw new SourceFormatError(`${url}: credential is not a three-part JWT`);
  let header;
  let payload;
  try {
    header = decodeJsonPart(parts[0]);
    payload = decodeJsonPart(parts[1]);
  } catch {
    throw new SourceFormatError(`${url}: credential JWT does not decode`);
  }
  if (!isObject(header) || !isObject(payload)) throw new SourceFormatError(`${url}: credential JWT parts are not JSON objects`);
  return { header, payload, jwt };
}

/** Read the published capability data, checking its posture before each read. */
export class CapabilityReader {
  /** @param {{ baseUrl?: string, fetch?: Fetcher }} [options] */
  constructor({ baseUrl = DEFAULT_BASE_URL, fetch: fetcher } = {}) {
    this.baseUrl = normaliseBaseUrl(baseUrl);
    this.fetcher = fetcher ?? createHttpFetcher();
  }

  /**
   * @param {string} path
   * @returns {string}
   */
  url(path) {
    if (typeof path !== "string" || path.startsWith("/") || path.startsWith("\\") || path.includes("://") || path.split("/").includes("..")) {
      throw new SourceFormatError(`refusing a path outside the site: ${JSON.stringify(path)}`);
    }
    return this.baseUrl + path;
  }

  /**
   * @param {string} path
   * @returns {Promise<any>}
   */
  async getJson(path) {
    const url = this.url(path);
    return parseJson(await this.fetcher(url), url);
  }

  /**
   * The site's discovery document, index.json, as published.
   * @returns {Promise<Record<string, any>>}
   */
  async index() {
    const document = await this.getJson("index.json");
    if (!isObject(document) || !isObject(document.surfaces)) {
      throw new SourceFormatError(`${this.baseUrl}index.json: no surfaces object`);
    }
    return document;
  }

  /**
   * The publisher's posture file; throws PostureRefusal if it cannot be read, or is malformed.
   * @returns {Promise<Posture>}
   */
  async posture() {
    /** @type {string} */
    let path;
    let document;
    try {
      path = (await this.index()).posture ?? "posture.json";
      document = await this.getJson(path);
    } catch (error) {
      throw new PostureRefusal(`posture could not be read, so nothing is read: ${/** @type {Error} */ (error).message}`);
    }
    return parsePosture(document, this.url(path));
  }

  /**
   * @param {string} surface
   * @returns {Promise<Posture>}
   */
  async require(surface) {
    const posture = await this.posture();
    if (Object.hasOwn(posture.surfacesInert, surface)) {
      throw new PostureRefusal(`surface ${JSON.stringify(surface)} is gated by the publisher's posture: ${posture.surfacesInert[surface]}`);
    }
    if (!posture.surfacesLive.includes(surface)) {
      throw new PostureRefusal(`surface ${JSON.stringify(surface)} is not listed as live in the publisher's posture`);
    }
    return posture;
  }

  /**
   * @param {string} surface
   * @returns {Promise<string>}
   */
  async surfacePath(surface) {
    const path = (await this.index()).surfaces[surface];
    if (typeof path !== "string") throw new SourceFormatError(`index.json lists no path for surface ${JSON.stringify(surface)}`);
    return path;
  }

  /**
   * The published rail list, in the order it is served, with its notice.
   * @returns {Promise<RailList>}
   */
  async rails() {
    await this.require(SURFACE_CAPABILITIES);
    const path = await this.surfacePath(SURFACE_CAPABILITIES);
    const document = await this.getJson(path);
    if (!isObject(document) || !Array.isArray(document.rails)) throw new SourceFormatError(`${this.url(path)}: no rails list`);
    const rails = document.rails.map((/** @type {unknown} */ item) => {
      if (!isObject(item) || [item.railId, item.displayName, item.vc].some((v) => typeof v !== "string")) {
        throw new SourceFormatError(`${this.url(path)}: malformed rail entry ${JSON.stringify(item)}`);
      }
      return Object.freeze({ railId: item.railId, railKey: typeof item.railKey === "string" ? item.railKey : null, displayName: item.displayName, credentialPath: item.vc });
    });
    return Object.freeze({
      rails: Object.freeze(rails),
      notice: document.notice ?? {},
      issuer: String(document.issuer ?? ""),
      signingNote: String(document.note ?? ""),
      sourceUrl: this.url(path),
      attribution: ATTRIBUTION,
    });
  }

  /**
   * One rail's capability credential, by the rail id the list gives.
   * @param {string} railId
   * @returns {Promise<CapabilityRecord>}
   */
  async capability(railId) {
    const railList = await this.rails();
    const entry = railList.rails.find((rail) => namesRail(rail, railId));
    if (!entry) throw new CapabilityReadError(`the published capability data lists no rail with id ${JSON.stringify(railId)}`);
    return this.record(entry, railList);
  }

  /**
   * Every rail's capability credential, in the order the list is served.
   * @returns {Promise<readonly CapabilityRecord[]>}
   */
  async capabilities() {
    const railList = await this.rails();
    /** @type {CapabilityRecord[]} */
    const records = [];
    for (const entry of railList.rails) records.push(await this.record(entry, railList));
    return Object.freeze(records);
  }

  /**
   * @param {RailEntry} entry
   * @param {RailList} railList
   * @returns {Promise<CapabilityRecord>}
   */
  async record(entry, railList) {
    const url = this.url(entry.credentialPath);
    const { payload, jwt } = unwrapCredential(await this.getJson(entry.credentialPath), url);
    const subject = payload.credentialSubject;
    if (!isObject(subject)) throw new SourceFormatError(`${url}: no credential subject`);
    if (subject.railId !== entry.railId) {
      throw new SourceFormatError(`${url}: credential is for rail ${JSON.stringify(subject.railId)}, the list says ${JSON.stringify(entry.railId)}`);
    }
    const types = Array.isArray(payload.type) ? payload.type : [String(payload.type)];
    return Object.freeze({
      railId: entry.railId,
      railKey: entry.railKey,
      displayName: entry.displayName,
      subject,
      issuer: String(payload.issuer ?? ""),
      validFrom: payload.validFrom ?? null,
      credentialTypes: types,
      listNotice: railList.notice,
      signingNote: railList.signingNote,
      sourceUrl: url,
      attribution: ATTRIBUTION,
      jwt,
    });
  }

  /**
   * The issuer document (a DID document) published for the signing key.
   * @returns {Promise<Record<string, any>>}
   */
  async issuerDocument() {
    await this.require(SURFACE_CAPABILITIES);
    const document = await this.getJson(await this.surfacePath("did"));
    if (!isObject(document)) throw new SourceFormatError("the issuer document is not a JSON object");
    return document;
  }

  /**
   * Check one record's signature against the issuer document fetched from the same site.
   * @param {CapabilityRecord} record
   * @returns {Promise<SignatureCheck>}
   */
  async checkSignature(record) {
    return checkSignature(record, await this.issuerDocument());
  }
}

async function subtleCrypto() {
  if (globalThis.crypto?.subtle) return globalThis.crypto.subtle;
  // @ts-expect-error node:crypto has no type package here (no @types/node); this fallback runs only where no global WebCrypto exists.
  return (await import("node:crypto")).webcrypto.subtle;
}

/**
 * Check a capability credential's ES256 signature against the issuer document
 * published at the site. `signatureValid` says only that the signature matches
 * the published key; `keyNote` is the publisher's own statement about that key;
 * `productionKey` is false when the publisher marks the key non-production and
 * null when it says nothing, and is never set to true by this check.
 * @param {CapabilityRecord} record
 * @param {Record<string, any>} issuerDocument
 * @returns {Promise<SignatureCheck>}
 */
export async function checkSignature(record, issuerDocument) {
  const keyNote = String(issuerDocument["x-note"] || record.signingNote);
  const productionKey = `${keyNote} ${record.signingNote}`.toLowerCase().includes("non-production") ? false : null;
  const [headerPart, payloadPart, signaturePart] = record.jwt.split(".");
  const header = decodeJsonPart(headerPart);
  const keyId = String(header.kid ?? "");
  const result = (/** @type {boolean} */ signatureValid, /** @type {string} */ detail) =>
    Object.freeze({ signatureValid, keyId, issuer: record.issuer, keyNote, productionKey, detail });

  if (header.alg !== "ES256") return result(false, `unexpected algorithm ${JSON.stringify(header.alg)}; only ES256 is accepted`);
  if (issuerDocument.id !== record.issuer) return result(false, "the issuer document is not for this credential's issuer");
  if (!(issuerDocument.assertionMethod ?? []).includes(keyId)) {
    return result(false, "the signing key is not listed as an assertion method of the issuer");
  }
  const methods = (issuerDocument.verificationMethod ?? []).filter((/** @type {any} */ m) => m.id === keyId);
  if (methods.length !== 1) return result(false, "the issuer document does not publish exactly one key with this id");
  const jwk = methods[0].publicKeyJwk ?? {};
  if (jwk.kty !== "EC" || jwk.crv !== "P-256") return result(false, "the published key is not an EC P-256 key");
  let embedded;
  try {
    if (!record.issuer.startsWith("did:jwk:")) throw new Error("issuer is not a did:jwk");
    embedded = decodeJsonPart(record.issuer.slice("did:jwk:".length).split("#")[0]);
  } catch (error) {
    return result(false, `the issuer identifier does not decode: ${/** @type {Error} */ (error).message}`);
  }
  if (["kty", "crv", "x", "y"].some((k) => embedded[k] !== jwk[k])) {
    return result(false, "the key in the issuer identifier differs from the published key");
  }
  const signature = base64UrlToBytes(signaturePart);
  if (signature.length !== 64) return result(false, "the signature is not 64 bytes");
  const subtle = await subtleCrypto();
  const key = await subtle.importKey(
    "jwk",
    { kty: "EC", crv: "P-256", x: jwk.x, y: jwk.y, ext: true },
    { name: "ECDSA", namedCurve: "P-256" },
    false,
    ["verify"],
  );
  const valid = await subtle.verify(
    { name: "ECDSA", hash: "SHA-256" },
    key,
    signature,
    new TextEncoder().encode(`${headerPart}.${payloadPart}`),
  );
  return valid
    ? result(true, "the signature matches the key published for its issuer")
    : result(false, "the signature does not match the published key");
}

// The agent lookups: plain functions over a reader, returning JSON-ready records. A tool layer
// wraps them as they are and adds only its own description. Keys that carry a published field
// keep the published spelling (camelCase), and the record kinds follow the published notices'
// own "kind" values (snake_case), so the Python and JavaScript readers return the same JSON for
// the same files.

/**
 * Whether a requested rail identifier names this list entry. The one place both lookups match.
 * @param {RailEntry} entry
 * @param {unknown} requested
 * @returns {boolean}
 */
function namesRail(entry, requested) {
  return typeof requested === "string" && entry.railId === requested;
}

export const NOT_LISTED_STATEMENT = "The published capability data lists no rail with this railId.";

/**
 * Return the payment rails the published capability data lists, in the order it lists them,
 * each with its railId, its railKey (null where the data carries none) and displayName, with the data's notice statements in full and the
 * address they were read from.
 *
 * A JSON-ready record of kind `rail_list`. Its shape is provisional until the shared contract
 * defines it. The publisher's posture is checked first: a gated or missing posture throws
 * PostureRefusal, and a list without its notice throws SourceFormatError.
 *
 * @param {CapabilityReader} reader the CapabilityReader to read through.
 * @returns {Promise<RailListRecord>}
 */
export async function listRails(reader) {
  const railList = await reader.rails();
  return jsonReady({
    kind: "rail_list",
    rails: railList.rails.map((entry) => ({ railId: entry.railId, railKey: entry.railKey, displayName: entry.displayName })),
    notice: requiredNotice(railList.notice, railList.sourceUrl),
    source: railList.sourceUrl,
    attribution: railList.attribution,
  });
}

/**
 * Return everything the published capability data states about one rail, by its railId:
 * each entry as published, with the provenance label, source address and retrieval date it
 * carries, and the data's notice statements in full. For a railId the data does not list,
 * return the railIds it does list, in the order it lists them.
 *
 * A JSON-ready record of kind `rail_capabilities`, or `rail_not_listed` for an unlisted railId
 * (never a rejection, because a tool layer may pass generated or mistyped arguments). Its shape
 * is provisional until the shared contract defines it. The publisher's posture is checked
 * first: a gated or missing posture throws PostureRefusal on every path, and a record without
 * its notice throws SourceFormatError.
 *
 * @param {CapabilityReader} reader the CapabilityReader to read through.
 * @param {string} railId one railId exactly as the rail list gives it.
 * @returns {Promise<RailCapabilitiesRecord | RailNotListedRecord>}
 */
export async function getRailCapabilities(reader, railId) {
  const railList = await reader.rails();
  const entry = railList.rails.find((rail) => namesRail(rail, railId));
  if (entry) {
    const record = await reader.record(entry, railList);
    const { notice, ...entries } = record.subject;
    return jsonReady({
      kind: "rail_capabilities",
      railId: record.railId,
      railKey: record.railKey,
      displayName: record.displayName,
      notice: requiredNotice(notice, record.sourceUrl),
      entries,
      validFrom: record.validFrom,
      source: record.sourceUrl,
      attribution: record.attribution,
    });
  }
  return jsonReady({
    kind: "rail_not_listed",
    railId: String(railId),
    statement: NOT_LISTED_STATEMENT,
    listedRailIds: railList.rails.map((rail) => rail.railId),
    notice: requiredNotice(railList.notice, railList.sourceUrl),
    source: railList.sourceUrl,
    attribution: railList.attribution,
  });
}

/**
 * @param {unknown} notice
 * @param {string} url
 * @returns {Record<string, unknown>}
 */
function requiredNotice(notice, url) {
  if (!isObject(notice) || Object.keys(notice).length === 0) {
    throw new SourceFormatError(`${url}: no notice; a lookup never returns a record without one`);
  }
  return notice;
}

/**
 * A deep copy through JSON. Typed as returning what it is given, so each lookup's record is
 * checked against its declared type (a return typed `any` would let any shape through).
 * @template T
 * @param {T} record
 * @returns {T}
 */
function jsonReady(record) {
  return JSON.parse(JSON.stringify(record));
}
