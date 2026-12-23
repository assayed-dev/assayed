export declare const VERSION: string;
export declare const DEFAULT_BASE_URL: string;
export declare const ATTRIBUTION: string;
export declare const SURFACE_CAPABILITIES: string;
export declare const MAX_RESPONSE_BYTES: number;

export declare class CapabilityReadError extends Error {}
export declare class SourceUnavailable extends CapabilityReadError {}
export declare class SourceFormatError extends CapabilityReadError {}
/** The posture does not list the surface as live, or is missing or malformed. */
export declare class PostureRefusal extends CapabilityReadError {}

export type Fetcher = ((url: string) => Promise<Uint8Array>) & { notModified?: number };

export declare function createHttpFetcher(options?: { timeoutMs?: number; userAgent?: string }): Fetcher & { notModified: number };

export interface Posture {
  readonly regulatoryPosture: string;
  readonly surfacesLive: string[];
  readonly surfacesInert: Record<string, string>;
  readonly sourceUrl: string;
  readonly raw: Record<string, unknown>;
}

export interface RailEntry {
  readonly railId: string;
  /** The rail's railKey, or null where the data carries none. Lookups match railId only. */
  readonly railKey: string | null;
  readonly displayName: string;
  readonly credentialPath: string;
}

/** The published rail list, in the order served (never re-sorted), with its notice verbatim. */
export interface RailList {
  readonly rails: readonly RailEntry[];
  readonly notice: Record<string, unknown>;
  readonly issuer: string;
  readonly signingNote: string;
  readonly sourceUrl: string;
  readonly attribution: string;
}

/** One rail's capability credential, unwrapped (signature not checked) but otherwise as published. */
export interface CapabilityRecord {
  readonly railId: string;
  /** The rail's railKey, or null where the data carries none. Lookups match railId only. */
  readonly railKey: string | null;
  readonly displayName: string;
  readonly subject: Record<string, unknown>;
  readonly issuer: string;
  readonly validFrom: string | null;
  readonly credentialTypes: string[];
  readonly listNotice: Record<string, unknown>;
  readonly signingNote: string;
  readonly sourceUrl: string;
  readonly attribution: string;
  readonly jwt: string;
}

/** `productionKey` is false when the publisher marks its key non-production, null when it says nothing, never true. */
export interface SignatureCheck {
  readonly signatureValid: boolean;
  readonly keyId: string;
  readonly issuer: string;
  readonly keyNote: string;
  readonly productionKey: false | null;
  readonly detail: string;
}

export declare class CapabilityReader {
  constructor(options?: { baseUrl?: string; fetch?: Fetcher });
  readonly baseUrl: string;
  index(): Promise<Record<string, unknown>>;
  posture(): Promise<Posture>;
  rails(): Promise<RailList>;
  capability(railId: string): Promise<CapabilityRecord>;
  capabilities(): Promise<readonly CapabilityRecord[]>;
  issuerDocument(): Promise<Record<string, unknown>>;
  checkSignature(record: CapabilityRecord): Promise<SignatureCheck>;
}

export declare function checkSignature(record: CapabilityRecord, issuerDocument: Record<string, unknown>): Promise<SignatureCheck>;

/** The not-listed statement a `rail_not_listed` record carries. */
export declare const NOT_LISTED_STATEMENT: string;

/** What `listRails` returns. Provisional until the shared contract defines it. */
export interface RailListRecord {
  readonly kind: "rail_list";
  readonly rails: readonly { readonly railId: string; readonly railKey: string | null; readonly displayName: string }[];
  readonly notice: Record<string, unknown>;
  readonly source: string;
  readonly attribution: string;
}

/** What `getRailCapabilities` returns for a listed rail. Provisional until the shared contract defines it. */
export interface RailCapabilitiesRecord {
  readonly kind: "rail_capabilities";
  readonly railId: string;
  /** The rail's railKey, or null where the data carries none. Lookups match railId only. */
  readonly railKey: string | null;
  readonly displayName: string;
  readonly notice: Record<string, unknown>;
  readonly entries: Record<string, unknown>;
  readonly validFrom: string | null;
  readonly source: string;
  readonly attribution: string;
}

/** What `getRailCapabilities` returns for a railId the data does not list. Provisional until the shared contract defines it. */
export interface RailNotListedRecord {
  readonly kind: "rail_not_listed";
  readonly railId: string;
  readonly statement: string;
  readonly listedRailIds: readonly string[];
  readonly notice: Record<string, unknown>;
  readonly source: string;
  readonly attribution: string;
}

export declare function listRails(reader: CapabilityReader): Promise<RailListRecord>;
export declare function getRailCapabilities(reader: CapabilityReader, railId: string): Promise<RailCapabilitiesRecord | RailNotListedRecord>;
