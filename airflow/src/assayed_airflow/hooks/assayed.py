"""The hook: a thin wrapper that builds an assayed CapabilityReader from an Airflow connection.

All reading, posture checking and ordering happens in assayed; this module
only resolves which site to read.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from airflow.sdk import BaseHook
from airflow.sdk.exceptions import AirflowNotFoundException

from assayed import __version__ as ASSAYED_VERSION
from assayed.capabilities import DEFAULT_BASE_URL, CapabilityReader, HttpFetcher, get_rail_capabilities, list_rails

from .. import PACKAGE_NAME, __version__

# Every request this provider makes carries this User-Agent: the reader's own label, then this
# package's, so the site can count Airflow use apart from other use.
USER_AGENT = f"assayed/{ASSAYED_VERSION} {PACKAGE_NAME}/{__version__}"


class AssayedHook(BaseHook):
    """Resolve the site's base URL from a connection and return a CapabilityReader.

    The connection's extra ``base_url`` is used if set, otherwise its host
    field if it holds a full URL. With no connection of the default name, the
    publisher's site at the reader's default address
    (``assayed.capabilities.DEFAULT_BASE_URL``) is read.
    """

    conn_name_attr = "assayed_conn_id"
    default_conn_name = "assayed_default"
    conn_type = "assayed"
    hook_name = "Assayed capability data"

    def __init__(self, assayed_conn_id: str = default_conn_name, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.assayed_conn_id = assayed_conn_id

    @classmethod
    def get_ui_field_behaviour(cls) -> Dict[str, Any]:
        return {
            "hidden_fields": ["schema", "login", "password", "port"],
            "relabeling": {"host": "Base URL"},
            "placeholders": {"host": DEFAULT_BASE_URL},
        }

    def base_url(self) -> str:
        connection = self._connection()
        if connection is None:
            return DEFAULT_BASE_URL
        extra = connection.extra_dejson or {}
        if extra.get("base_url"):
            return str(extra["base_url"])
        if connection.host and "://" in connection.host:
            return connection.host
        if connection.host:
            return f"https://{connection.host}/"
        return DEFAULT_BASE_URL

    def get_conn(self) -> CapabilityReader:
        return CapabilityReader(self.base_url(), fetch=HttpFetcher(user_agent=USER_AGENT))

    # The two agent lookups. Each is the reader's own function and nothing else; the docstring's
    # first paragraph is the description a model reads when a HookToolset offers the method as a
    # tool, and the ":param" line describes its argument. Only methods named in a HookToolset's
    # allowed_methods are ever offered to an agent.

    def list_rails(self) -> Dict[str, Any]:
        """Return the payment rails the published capability data lists, in the order it lists them,
        each with its railId and displayName, with the data's notice statements in full and the
        address they were read from.
        Rails are listed alphabetically by rail name. That ordering is fixed and carries no performance meaning."""
        return list_rails(self.get_conn())

    def get_rail_capabilities(self, rail_id: str) -> Dict[str, Any]:
        """Return everything the published capability data states about one rail, by its railId:
        each entry as published, with the provenance label, source address and retrieval date it
        carries, and the data's notice statements in full. For a railId the data does not list,
        return the railIds it does list, in the order it lists them. An entry that reads pending
        carries no statement, source or date yet.

        :param rail_id: one railId exactly as the rail list gives it.
        """
        return get_rail_capabilities(self.get_conn(), rail_id)

    def _connection(self) -> Optional[Any]:
        try:
            return self.get_connection(self.assayed_conn_id)
        except AirflowNotFoundException:
            if self.assayed_conn_id == self.default_conn_name:
                return None
            raise
