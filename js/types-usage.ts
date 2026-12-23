// A typed use of the declared interface, compiled with no output by `tsc -p tsconfig.json`
// (run by test-types.js): it checks the hand-written declarations against the way a TypeScript
// user calls them. It is not shipped: it is not in package.json's "files".
import { wilsonInterval } from "./index.js";
import {
  ATTRIBUTION,
  CapabilityReadError,
  CapabilityReader,
  DEFAULT_BASE_URL,
  NOT_LISTED_STATEMENT,
  PostureRefusal,
  SourceFormatError,
  SourceUnavailable,
  checkSignature,
  createHttpFetcher,
  getRailCapabilities,
  listRails,
  type CapabilityRecord,
  type RailListRecord,
  type SignatureCheck,
} from "./capabilities.js";

const [low, high]: [number, number] = wilsonInterval(3, 10, { confidence: 0.9 });
const fetcher = createHttpFetcher({ timeoutMs: 5000, userAgent: "example/1.0" });
const notModified: number = fetcher.notModified;
const reader = new CapabilityReader({ baseUrl: DEFAULT_BASE_URL, fetch: fetcher });

export async function use(): Promise<string[]> {
  const list: RailListRecord = await listRails(reader);
  const ids: string[] = list.rails.map((rail) => rail.railId);
  const record = await getRailCapabilities(reader, ids[0] ?? "");
  const out: string[] = [ATTRIBUTION, NOT_LISTED_STATEMENT, String(low + high + notModified)];
  if (record.kind === "rail_capabilities") {
    out.push(record.displayName, String(record.validFrom), Object.keys(record.entries).join(","));
  } else {
    out.push(record.statement, ...record.listedRailIds);
  }
  const records: readonly CapabilityRecord[] = await reader.capabilities();
  const first = records[0];
  if (first) {
    const check: SignatureCheck = await checkSignature(first, await reader.issuerDocument());
    out.push(check.detail);
  }
  const errors: (typeof CapabilityReadError)[] = [PostureRefusal, SourceFormatError, SourceUnavailable];
  out.push(String(errors.length));
  return out;
}
