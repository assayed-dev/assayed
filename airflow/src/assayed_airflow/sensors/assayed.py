"""Wait until the published capability data differs from a known fingerprint."""

from __future__ import annotations

from typing import Any, Optional

from airflow.sdk import BaseSensorOperator, PokeReturnValue

from ..hooks.assayed import AssayedHook
from ..operators.assayed import fingerprint, read_rows


class AssayedCapabilitiesChangeSensor(BaseSensorOperator):
    """Succeed when the published rail list or any capability credential differs
    from ``baseline_fingerprint``, returning the new fingerprint.

    With no baseline it succeeds on the first poke, so a first run records the
    current fingerprint. Each poke reads through assayed, so the posture is
    checked every time; repeat reads are conditional requests.
    """

    template_fields = ("baseline_fingerprint", "assayed_conn_id")

    def __init__(
        self,
        *,
        baseline_fingerprint: Optional[str] = None,
        assayed_conn_id: str = AssayedHook.default_conn_name,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.baseline_fingerprint = baseline_fingerprint
        self.assayed_conn_id = assayed_conn_id

    def poke(self, context: Any) -> PokeReturnValue:
        reader = AssayedHook(self.assayed_conn_id).get_conn()
        current = fingerprint(read_rows(reader))
        if not self.baseline_fingerprint or current != self.baseline_fingerprint:
            self.log.info("The published capability data differs from the baseline: %s", current)
            return PokeReturnValue(is_done=True, xcom_value=current)
        self.log.info("Unchanged since the baseline.")
        return PokeReturnValue(is_done=False)
