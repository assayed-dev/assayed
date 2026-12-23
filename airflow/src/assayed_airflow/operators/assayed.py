"""Load the published capability credentials as plain rows, as published."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Sequence

from airflow.sdk import BaseOperator

from assayed.capabilities import CapabilityRecord, CapabilityReader

from ..hooks.assayed import AssayedHook

# Row fields that describe the read rather than the published data; they are
# left out of the fingerprint so that re-reading unchanged files gives the
# same fingerprint.
_READ_FIELDS = ("retrieved_at", "signature_valid", "key_note", "production_key", "signature_detail")


def record_to_row(list_position: int, record: CapabilityRecord, retrieved_at: str) -> Dict[str, Any]:
    """One record as a JSON-serialisable row. ``list_position`` is the record's
    place in the published list's fixed alphabetical order and carries no performance meaning."""
    return {
        "list_position": list_position,
        "rail_id": record.rail_id,
        "display_name": record.display_name,
        "subject": dict(record.subject),
        "list_notice": dict(record.list_notice),
        "signing_note": record.signing_note,
        "issuer": record.issuer,
        "valid_from": record.valid_from,
        "source_url": record.source_url,
        "attribution": record.attribution,
        "retrieved_at": retrieved_at,
    }


def read_rows(reader: CapabilityReader, check_signatures: bool = False) -> List[Dict[str, Any]]:
    """Every rail's credential as rows, in the order the list is served."""
    retrieved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for position, record in enumerate(reader.capabilities()):
        row = record_to_row(position, record, retrieved_at)
        if check_signatures:
            check = reader.check_signature(record)
            row["signature_valid"] = check.signature_valid
            row["key_note"] = check.key_note
            row["production_key"] = check.production_key
            row["signature_detail"] = check.detail
        rows.append(row)
    return rows


def fingerprint(rows: Sequence[Dict[str, Any]]) -> str:
    """A SHA-256 over the published content of the rows, in their served order."""
    published = [{k: v for k, v in row.items() if k not in _READ_FIELDS} for row in rows]
    canonical = json.dumps(published, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AssayedReadCapabilitiesOperator(BaseOperator):
    """Load every rail's capability credential as rows, in the order the
    list is served, each with the publisher's notices and attribution.

    The read is refused, and the task fails, if the publisher's posture does not
    list the capabilities surface as live. With ``check_signatures=True``
    (needs ``assayed[verify]``) each row also carries the signature check; the
    publisher's key is a development key and the check never reports it as a
    production key.
    """

    template_fields = ("assayed_conn_id",)

    def __init__(
        self,
        *,
        assayed_conn_id: str = AssayedHook.default_conn_name,
        check_signatures: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.assayed_conn_id = assayed_conn_id
        self.check_signatures = check_signatures

    def execute(self, context: Any) -> List[Dict[str, Any]]:
        reader = AssayedHook(self.assayed_conn_id).get_conn()
        rows = read_rows(reader, self.check_signatures)
        self.log.info("Read %d rails from %s, in the order served.", len(rows), reader.base_url)
        return rows
