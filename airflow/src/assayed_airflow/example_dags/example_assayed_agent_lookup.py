"""Example: an agent task that reads the published capability data through two lookups.

Needs Airflow's AI provider (``apache-airflow-providers-common-ai``) and a
``pydanticai`` connection named ``pydanticai_default``. The agent gets exactly
two read-only tools, made from the hook's ``list_rails`` and
``get_rail_capabilities`` by the AI provider's ``HookToolset``; nothing in this
provider is agent-callable unless it is named in ``allowed_methods``.

This example is a lookup only: its agent has these two read-only tools and no
tool that makes a payment or moves money. The prompts are an example; in your own
pipeline the prompts are yours.
"""

from __future__ import annotations

from datetime import datetime

from airflow.sdk import DAG

# A user who points a DAG folder at this package without the AI provider sees this one sentence,
# not an import error from inside another distribution.
MISSING_AI_PROVIDER = (
    "This example pipeline needs Airflow's AI provider (apache-airflow-providers-common-ai), "
    "which the extra airflow-provider-assayed[ai] installs."
)
try:
    from airflow.providers.common.ai.operators.agent import AgentOperator
    from airflow.providers.common.ai.toolsets import HookToolset
except ImportError as error:
    raise ImportError(MISSING_AI_PROVIDER) from error

from assayed_airflow.hooks.assayed import AssayedHook

SYSTEM_PROMPT = (
    "Answer only from what the tools return, keep the order in which they return rails, "
    "give the source address and retrieval date of each statement where the data gives them, "
    "say so where an entry reads pending, and end with the data's notice statements quoted whole."
)
QUESTION = (
    "For each payment rail the tools return, in the order returned, "
    "what does the data record about refunds, and from which sources?"
)

with DAG(
    dag_id="example_assayed_agent_lookup",
    schedule=None,
    start_date=datetime(2026, 12, 1),
    catchup=False,
    tags=["example", "assayed"],
) as dag:
    AgentOperator(
        task_id="refund_documentation",
        prompt=QUESTION,
        system_prompt=SYSTEM_PROMPT,
        llm_conn_id="pydanticai_default",
        toolsets=[
            HookToolset(
                AssayedHook(),
                allowed_methods=["list_rails", "get_rail_capabilities"],
                tool_prefix="capability_data",
            )
        ],
    )
