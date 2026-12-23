"""Read the capability data that Everyday AI Ltd publishes at https://data.assayed.dev/ .

The reader returns the published entries as they are served:
the same values, in the same order, with the publisher's own notices attached.
It never sorts, filters by merit, scores or suggests anything, and it takes
no payment parameters. Before every read it checks the publisher's posture file
and refuses (raises PostureRefusal) unless the surface it is about to read is
listed there as live.

Standard library only. The signature check needs the optional extra
``assayed[verify]``.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from . import __version__

DEFAULT_BASE_URL = "https://data.assayed.dev/"
ATTRIBUTION = "Everyday AI Ltd, https://assayed.dev/"

# The reader decides from the posture's surface lists alone: a read is allowed
# only when its surface is listed in surfaces_live and not in surfaces_inert.
# regulatory_posture is returned as published and is not by itself a reason to
# refuse, so a renamed value does not stop reads; a missing or non-string value
# does, as does any file that cannot be read or has the wrong shape.

SURFACE_CAPABILITIES = "tier2_capabilities"

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class CapabilityReadError(Exception):
    """Base class for every error the reader raises."""


class SourceUnavailable(CapabilityReadError):
    """A file could not be fetched."""


class SourceFormatError(CapabilityReadError):
    """A file did not have the shape the reader expects."""


class PostureRefusal(CapabilityReadError):
    """The publisher's posture does not list the requested surface as live, or
    the posture file is missing or malformed."""


Fetch = Callable[[str], bytes]


class HttpFetcher:
    """Fetch a URL with HTTP GET, reusing the cached body on a 304 response.

    Sends a generic User-Agent naming only this package and its version.
    """

    def __init__(self, timeout: float = 10.0, user_agent: Optional[str] = None) -> None:
        self.timeout = timeout
        self.user_agent = user_agent or f"assayed/{__version__}"
        self._cache: Dict[str, Tuple[str, bytes]] = {}
        self.not_modified = 0

    def __call__(self, url: str) -> bytes:
        headers = {"User-Agent": self.user_agent, "Accept": "application/json"}
        cached = self._cache.get(url)
        if cached is not None:
            headers["If-None-Match"] = cached[0]
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
                etag = response.headers.get("ETag")
        except urllib.error.HTTPError as error:
            if error.code == 304 and cached is not None:
                self.not_modified += 1
                return cached[1]
            raise SourceUnavailable(f"{url}: HTTP {error.code}") from error
        except (urllib.error.URLError, OSError) as error:
            raise SourceUnavailable(f"{url}: {error}") from error
        if len(body) > MAX_RESPONSE_BYTES:
            raise SourceUnavailable(f"{url}: response larger than {MAX_RESPONSE_BYTES} bytes")
        if etag:
            self._cache[url] = (etag, body)
        return body


def _names_rail(entry: "RailEntry", requested: Any) -> bool:
    """Whether a requested rail identifier names this list entry. The one place both lookups match."""
    return isinstance(requested, str) and entry.rail_id == requested


@dataclass(frozen=True)
class RailEntry:
    """One entry of the published rail list, as published. ``rail_key`` is the entry's railKey,
    or None where the data carries none; lookups match ``rail_id`` only."""

    rail_id: str
    display_name: str
    credential_path: str
    rail_key: Optional[str] = None


@dataclass(frozen=True)
class RailList:
    """The published rail list.

    ``rails`` is in the order it is served; the reader never re-sorts
    it. ``notice`` is the publisher's own notice for the list, verbatim, and
    belongs with any use of the data.
    """

    rails: Tuple[RailEntry, ...]
    notice: Mapping[str, Any]
    issuer: str
    signing_note: str
    source_url: str
    attribution: str


@dataclass(frozen=True)
class CapabilityRecord:
    """One rail's capability credential, unwrapped but otherwise as published.

    ``subject`` is the credential subject verbatim, including its own notice.
    ``list_notice`` is the rail list's notice. ``signing_note`` is the
    publisher's own statement about the signing key. Unwrapping does not check
    the signature; see ``CapabilityReader.check_signature``.
    """

    rail_id: str
    display_name: str
    subject: Mapping[str, Any]
    issuer: str
    valid_from: Optional[str]
    credential_types: Tuple[str, ...]
    list_notice: Mapping[str, Any]
    signing_note: str
    source_url: str
    attribution: str
    jwt: str
    rail_key: Optional[str] = None


@dataclass(frozen=True)
class Posture:
    """The publisher's posture file, as published."""

    regulatory_posture: str
    surfaces_live: Tuple[str, ...]
    surfaces_inert: Mapping[str, str]
    source_url: str
    raw: Mapping[str, Any]


def _normalise_base_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme == "https":
        pass
    elif parsed.scheme == "http" and parsed.hostname in _LOCAL_HOSTS:
        pass  # a local test server only
    else:
        raise ValueError("base_url must use https (plain http is accepted only for localhost)")
    return base_url if base_url.endswith("/") else base_url + "/"


def _parse_posture(document: Any, source_url: str) -> Posture:
    if not isinstance(document, dict):
        raise PostureRefusal(f"{source_url}: posture is not a JSON object")
    value = document.get("regulatory_posture")
    live = document.get("surfaces_live")
    inert = document.get("surfaces_inert", {})
    if not isinstance(value, str):
        raise PostureRefusal(f"{source_url}: regulatory_posture missing or not a string")
    if not isinstance(live, list) or not all(isinstance(s, str) for s in live):
        raise PostureRefusal(f"{source_url}: surfaces_live missing or not a list of names")
    if not isinstance(inert, dict):
        raise PostureRefusal(f"{source_url}: surfaces_inert is not an object")
    return Posture(
        regulatory_posture=value,
        surfaces_live=tuple(live),
        surfaces_inert=dict(inert),
        source_url=source_url,
        raw=document,
    )


@dataclass(frozen=True)
class SignatureCheck:
    """The result of checking one credential's signature.

    ``signature_valid`` says only that the signature matches the key
    published for its issuer. ``key_note`` is the publisher's own
    statement about that key, verbatim. ``production_key`` is False when the
    publisher marks the key as non-production and None when it says nothing;
    this check never sets it to True, so it is never a production trust
    guarantee.
    """

    signature_valid: bool
    key_id: str
    issuer: str
    key_note: str
    production_key: Optional[bool]
    detail: str


def _jwk_from_did_jwk(did: str) -> Dict[str, Any]:
    if not did.startswith("did:jwk:"):
        raise ValueError("issuer is not a did:jwk")
    return json.loads(_b64url_decode(did[len("did:jwk:"):].split("#", 1)[0]))


def check_signature(record: "CapabilityRecord", issuer_document: Mapping[str, Any]) -> SignatureCheck:
    """Check a capability credential's ES256 signature against the issuer
    document published at the site. Needs the optional extra ``assayed[verify]``."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    except ImportError as error:  # pragma: no cover - exercised only without the extra
        raise ImportError("the signature check needs: pip install 'assayed[verify]'") from error

    note = str(issuer_document.get("x-note") or record.signing_note)
    marks = (note + " " + record.signing_note).lower()
    production_key: Optional[bool] = False if "non-production" in marks else None

    header_part, payload_part, signature_part = record.jwt.split(".")
    header = json.loads(_b64url_decode(header_part))
    key_id = str(header.get("kid", ""))

    def result(valid: bool, detail: str) -> SignatureCheck:
        return SignatureCheck(valid, key_id, record.issuer, note, production_key, detail)

    if header.get("alg") != "ES256":
        return result(False, f"unexpected algorithm {header.get('alg')!r}; only ES256 is accepted")
    if issuer_document.get("id") != record.issuer:
        return result(False, "the issuer document is not for this credential's issuer")
    if key_id not in issuer_document.get("assertionMethod", []):
        return result(False, "the signing key is not listed as an assertion method of the issuer")
    methods = [m for m in issuer_document.get("verificationMethod", []) if m.get("id") == key_id]
    if len(methods) != 1:
        return result(False, "the issuer document does not publish exactly one key with this id")
    jwk = methods[0].get("publicKeyJwk", {})
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        return result(False, "the published key is not an EC P-256 key")
    try:
        embedded = _jwk_from_did_jwk(record.issuer)
    except ValueError as error:
        return result(False, f"the issuer identifier does not decode: {error}")
    if any(embedded.get(k) != jwk.get(k) for k in ("kty", "crv", "x", "y")):
        return result(False, "the key in the issuer identifier differs from the published key")

    signature = _b64url_decode(signature_part)
    if len(signature) != 64:
        return result(False, "the signature is not 64 bytes")
    public_key = ec.EllipticCurvePublicNumbers(
        int.from_bytes(_b64url_decode(jwk["x"]), "big"),
        int.from_bytes(_b64url_decode(jwk["y"]), "big"),
        ec.SECP256R1(),
    ).public_key()
    der = encode_dss_signature(int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big"))
    try:
        public_key.verify(der, f"{header_part}.{payload_part}".encode("ascii"), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return result(False, "the signature does not match the published key")
    return result(True, "the signature matches the key published for its issuer")


class CapabilityReader:
    """Read the published capability data, checking its posture before each read."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, fetch: Optional[Fetch] = None) -> None:
        self.base_url = _normalise_base_url(base_url)
        self._fetch: Fetch = fetch if fetch is not None else HttpFetcher()

    def _url(self, path: str) -> str:
        if not isinstance(path, str) or path.startswith(("/", "\\")) or "://" in path or ".." in path.split("/"):
            raise SourceFormatError(f"refusing a path outside the site: {path!r}")
        return self.base_url + path

    def _get_json(self, path: str) -> Any:
        url = self._url(path)
        body = self._fetch(url)
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise SourceFormatError(f"{url}: not valid JSON") from error

    def index(self) -> Mapping[str, Any]:
        """The site's discovery document, index.json, as published."""
        document = self._get_json("index.json")
        if not isinstance(document, dict) or not isinstance(document.get("surfaces"), dict):
            raise SourceFormatError(f"{self.base_url}index.json: no surfaces object")
        return document

    def posture(self) -> Posture:
        """The publisher's posture file. Raises PostureRefusal if it cannot be read
        or is malformed: no posture means no reads."""
        try:
            path = self.index().get("posture", "posture.json")
            document = self._get_json(path)
        except CapabilityReadError as error:
            raise PostureRefusal(f"posture could not be read, so nothing is read: {error}") from error
        return _parse_posture(document, self._url(path))

    def _require(self, surface: str) -> Posture:
        posture = self.posture()
        if surface in posture.surfaces_inert:
            raise PostureRefusal(
                f"surface {surface!r} is gated by the publisher's posture: {posture.surfaces_inert[surface]}"
            )
        if surface not in posture.surfaces_live:
            raise PostureRefusal(f"surface {surface!r} is not listed as live in the publisher's posture")
        return posture

    def _surface_path(self, surface: str) -> str:
        path = self.index()["surfaces"].get(surface)
        if not isinstance(path, str):
            raise SourceFormatError(f"index.json lists no path for surface {surface!r}")
        return path

    def rails(self) -> RailList:
        """The published rail list, in the order it is served, with its notice."""
        self._require(SURFACE_CAPABILITIES)
        path = self._surface_path(SURFACE_CAPABILITIES)
        document = self._get_json(path)
        if not isinstance(document, dict) or not isinstance(document.get("rails"), list):
            raise SourceFormatError(f"{self._url(path)}: no rails list")
        entries = []
        for item in document["rails"]:
            try:
                entries.append(
                    RailEntry(
                        rail_id=str(item["railId"]),
                        display_name=str(item["displayName"]),
                        credential_path=str(item["vc"]),
                        rail_key=item["railKey"] if isinstance(item.get("railKey"), str) else None,
                    )
                )
            except (KeyError, TypeError) as error:
                raise SourceFormatError(f"{self._url(path)}: malformed rail entry {item!r}") from error
        return RailList(
            rails=tuple(entries),
            notice=document.get("notice", {}),
            issuer=str(document.get("issuer", "")),
            signing_note=str(document.get("note", "")),
            source_url=self._url(path),
            attribution=ATTRIBUTION,
        )

    def capability(self, rail_id: str) -> CapabilityRecord:
        """One rail's capability credential, by the rail id the list gives."""
        rail_list = self.rails()
        for entry in rail_list.rails:
            if _names_rail(entry, rail_id):
                return self._capability(entry, rail_list)
        raise CapabilityReadError(f"the published capability data lists no rail with id {rail_id!r}")

    def capabilities(self) -> Tuple[CapabilityRecord, ...]:
        """Every rail's capability credential, in the order the list is served."""
        rail_list = self.rails()
        return tuple(self._capability(entry, rail_list) for entry in rail_list.rails)

    def issuer_document(self) -> Mapping[str, Any]:
        """The issuer document (a DID document) published for the signing key."""
        self._require(SURFACE_CAPABILITIES)
        document = self._get_json(self._surface_path("did"))
        if not isinstance(document, dict):
            raise SourceFormatError("the issuer document is not a JSON object")
        return document

    def check_signature(self, record: "CapabilityRecord") -> SignatureCheck:
        """Check one record's signature against the issuer document fetched from
        the same site. Needs the optional extra ``assayed[verify]``."""
        return check_signature(record, self.issuer_document())

    def _capability(self, entry: RailEntry, rail_list: RailList) -> CapabilityRecord:
        url = self._url(entry.credential_path)
        envelope = self._get_json(entry.credential_path)
        header, payload, jwt = _unwrap_credential(envelope, url)
        subject = payload.get("credentialSubject")
        if not isinstance(subject, dict):
            raise SourceFormatError(f"{url}: no credential subject")
        if subject.get("railId") != entry.rail_id:
            raise SourceFormatError(
                f"{url}: credential is for rail {subject.get('railId')!r}, the list says {entry.rail_id!r}"
            )
        types = payload.get("type", [])
        return CapabilityRecord(
            rail_id=entry.rail_id,
            display_name=entry.display_name,
            subject=subject,
            rail_key=entry.rail_key,
            issuer=str(payload.get("issuer", "")),
            valid_from=payload.get("validFrom"),
            credential_types=tuple(types) if isinstance(types, list) else (str(types),),
            list_notice=rail_list.notice,
            signing_note=rail_list.signing_note,
            source_url=url,
            attribution=ATTRIBUTION,
            jwt=jwt,
        )


_ENVELOPE_PREFIX = "data:application/vc+jwt,"


def _b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _unwrap_credential(envelope: Any, url: str) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    """Return (header, payload, jwt) from an enveloped credential. No signature check."""
    if not isinstance(envelope, dict) or envelope.get("type") != "EnvelopedVerifiableCredential":
        raise SourceFormatError(f"{url}: not an enveloped verifiable credential")
    identifier = envelope.get("id")
    if not isinstance(identifier, str) or not identifier.startswith(_ENVELOPE_PREFIX):
        raise SourceFormatError(f"{url}: credential id is not a {_ENVELOPE_PREFIX} URL")
    jwt = identifier[len(_ENVELOPE_PREFIX):]
    parts = jwt.split(".")
    if len(parts) != 3:
        raise SourceFormatError(f"{url}: credential is not a three-part JWT")
    try:
        header = json.loads(_b64url_decode(parts[0]))
        payload = json.loads(_b64url_decode(parts[1]))
    except ValueError as error:
        raise SourceFormatError(f"{url}: credential JWT does not decode") from error
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise SourceFormatError(f"{url}: credential JWT parts are not JSON objects")
    return header, payload, jwt


# The agent lookups: plain functions over a reader, returning JSON-ready records. A tool layer
# wraps them as they are and adds only its own description. Keys that carry a published field keep the published spelling (camelCase), and
# the record kinds follow the published notices' own "kind" values (snake_case), so the Python and
# JavaScript readers return the same JSON for the same files.

NOT_LISTED_STATEMENT = "The published capability data lists no rail with this railId."


def list_rails(reader: CapabilityReader) -> Dict[str, Any]:
    """Return the payment rails the published capability data lists, in the order it lists them,
    each with its railId, its railKey (null where the data carries none) and displayName, with the
    data's notice statements in full and the address they were read from.

    A JSON-ready record of kind ``rail_list``. Its shape is provisional until the shared contract
    defines it. The publisher's posture is checked first: a gated or missing posture raises
    PostureRefusal, and a list without its notice raises SourceFormatError.

    :param reader: the CapabilityReader to read through.
    """
    rail_list = reader.rails()
    return _json_ready(
        {
            "kind": "rail_list",
            "rails": [{"railId": entry.rail_id, "railKey": entry.rail_key, "displayName": entry.display_name} for entry in rail_list.rails],
            "notice": _required_notice(rail_list.notice, rail_list.source_url),
            "source": rail_list.source_url,
            "attribution": rail_list.attribution,
        }
    )


def get_rail_capabilities(reader: CapabilityReader, rail_id: str) -> Dict[str, Any]:
    """Return everything the published capability data states about one rail, by its railId:
    each entry as published, with the provenance label, source address and retrieval date it
    carries, and the data's notice statements in full. For a railId the data does not list,
    return the railIds it does list, in the order it lists them.

    A JSON-ready record of kind ``rail_capabilities``, or ``rail_not_listed`` for an unlisted
    railId (never an exception, because a tool layer may pass generated or mistyped arguments).
    Its shape is provisional until the shared contract defines it. The publisher's posture is
    checked first: a gated or missing posture raises PostureRefusal on every path, and a record
    without its notice raises SourceFormatError.

    :param reader: the CapabilityReader to read through.
    :param rail_id: one railId exactly as the rail list gives it.
    """
    rail_list = reader.rails()
    for entry in rail_list.rails:
        if _names_rail(entry, rail_id):
            record = reader._capability(entry, rail_list)
            entries = dict(record.subject)
            notice = _required_notice(entries.pop("notice", None), record.source_url)
            return _json_ready(
                {
                    "kind": "rail_capabilities",
                    "railId": record.rail_id,
                    "railKey": record.rail_key,
                    "displayName": record.display_name,
                    "notice": notice,
                    "entries": entries,
                    "validFrom": record.valid_from,
                    "source": record.source_url,
                    "attribution": record.attribution,
                }
            )
    return _json_ready(
        {
            "kind": "rail_not_listed",
            "railId": str(rail_id),
            "statement": NOT_LISTED_STATEMENT,
            "listedRailIds": [entry.rail_id for entry in rail_list.rails],
            "notice": _required_notice(rail_list.notice, rail_list.source_url),
            "source": rail_list.source_url,
            "attribution": rail_list.attribution,
        }
    )


def _required_notice(notice: Any, url: str) -> Mapping[str, Any]:
    if not isinstance(notice, dict) or not notice:
        raise SourceFormatError(f"{url}: no notice; a lookup never returns a record without one")
    return notice


def _json_ready(record: Dict[str, Any]) -> Dict[str, Any]:
    return json.loads(json.dumps(record))
