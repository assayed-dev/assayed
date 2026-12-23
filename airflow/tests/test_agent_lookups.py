"""The agent lookups: the hook's two wrappers, and an agent task that calls them.

The reading is the reader's (assayed's ``list_rails`` and
``get_rail_capabilities``); the hook adds only the descriptions a model reads.
Through Airflow's AI provider these become two tools of a ``HookToolset``:

- with the provider's ``test`` model, which calls every tool with generated
  arguments, the run succeeds and every tool result carries the notice whole;
- with a scripted model that reads the list and then one rail, the second
  result is that rail's full record;
- when the posture gates the capability data, the agent task fails (an
  exception from a hook fails the run straight away, by HookToolset's own
  rule), so nothing reaches the model.
"""

import ast
import inspect
import json
import os
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from capability_server import FIXTURES, CapabilityTestServer
from test_capabilities_intent_free import intent_parameters, public_callables
from test_capabilities_wording import first_paragraph, wording_violations

from assayed.capabilities import CapabilityReader, get_rail_capabilities, list_rails
from assayed_airflow.hooks.assayed import AssayedHook

try:
    from airflow.providers.common.ai.toolsets import HookToolset
except ImportError:  # the AI provider is optional
    HookToolset = None

LOOKUPS = ("list_rails", "get_rail_capabilities")
EXAMPLE_DAGS = Path(__file__).resolve().parent.parent / "src" / "assayed_airflow" / "example_dags"
SERVED = json.loads((FIXTURES / "capabilities" / "index.json").read_text(encoding="utf-8"))
SERVED_ORDER = [rail["railId"] for rail in SERVED["rails"]]
LIVE_POSTURE = json.loads((FIXTURES / "posture.json").read_text(encoding="utf-8"))
TOOLS = ("capability_data_list_rails", "capability_data_get_rail_capabilities")
TASK_ID = "refund_documentation"


def as_json(value):
    """A JSON value as text or already parsed: the AI provider may store JSON-shaped output parsed."""
    return json.loads(value) if isinstance(value, (str, bytes)) else value


class CapabilityServerCase(unittest.TestCase):
    extra_env = {}

    @classmethod
    def setUpClass(cls):
        cls.server = CapabilityTestServer().start()
        conn = json.dumps({"conn_type": "assayed", "extra": {"base_url": cls.server.base_url}})
        env = {"AIRFLOW_CONN_ASSAYED_DEFAULT": conn, **cls.extra_env}
        cls.env = mock.patch.dict(os.environ, env)
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.server.stop()

    def setUp(self):
        self.server.overrides.clear()

    def gate_capabilities(self):
        posture = dict(LIVE_POSTURE, surfaces_live=[s for s in LIVE_POSTURE["surfaces_live"] if s != "tier2_capabilities"])
        self.server.overrides["posture.json"] = json.dumps(posture).encode("utf-8")


class HookLookupTest(CapabilityServerCase):
    def test_the_hook_methods_return_what_the_reader_functions_return(self):
        hook, reader = AssayedHook(), CapabilityReader(self.server.base_url)
        self.assertEqual(hook.list_rails(), list_rails(reader))
        self.assertEqual(hook.get_rail_capabilities(SERVED_ORDER[0]), get_rail_capabilities(reader, SERVED_ORDER[0]))
        self.assertEqual(hook.get_rail_capabilities("R99"), get_rail_capabilities(reader, "R99"))

    def test_each_hook_method_is_a_docstring_and_one_call_to_the_reader(self):
        for name in LOOKUPS:
            with self.subTest(method=name):
                tree = ast.parse(textwrap.dedent(inspect.getsource(getattr(AssayedHook, name))))
                body = tree.body[0].body
                self.assertEqual(len(body), 2)
                self.assertIsInstance(body[0], ast.Expr)  # the docstring
                self.assertIsInstance(body[1], ast.Return)
                call = body[1].value
                self.assertEqual(ast.unparse(call.func), name)
                self.assertEqual(ast.unparse(call.args[0]), "self.get_conn()")

    def test_the_descriptions_a_model_reads_follow_the_wording_rules(self):
        for name in LOOKUPS:
            with self.subTest(method=name):
                doc = inspect.getdoc(getattr(AssayedHook, name))
                self.assertEqual(wording_violations(doc), [])
                self.assertEqual(wording_violations(first_paragraph(doc), description=True), [])

    def test_a_planted_banned_word_in_a_docstring_fails_the_wording_test(self):
        class Planted(AssayedHook):
            def list_rails(self):
                """Return the best rail to pay with."""
                return list_rails(self.get_conn())

        self.assertEqual(
            wording_violations(first_paragraph(inspect.getdoc(Planted.list_rails)), description=True),
            ["verdict: best", "paying: pay"],
        )

    def test_the_hook_takes_no_payment_intent_parameter(self):
        from assayed_airflow.hooks import assayed as hooks

        callables = list(public_callables(hooks))
        self.assertTrue(any(name == "AssayedHook.get_rail_capabilities" for name, _ in callables))
        self.assertEqual(intent_parameters(callables), [])

    def test_a_planted_amount_parameter_fails_the_intent_test(self):
        class Planted(AssayedHook):
            def get_rail_capabilities(self, rail_id, amount):
                return get_rail_capabilities(self.get_conn(), rail_id)

        self.assertEqual(
            intent_parameters([("Planted.get_rail_capabilities", Planted.get_rail_capabilities)]),
            ["Planted.get_rail_capabilities(amount)"],
        )

    def test_the_agent_example_names_the_ai_extra_when_the_ai_provider_is_absent(self):
        """Without Airflow's AI provider, loading the agent example fails with one sentence naming
        the [ai] extra, not an import error from inside another distribution."""
        import importlib
        import sys
        from unittest import mock

        name = "assayed_airflow.example_dags.example_assayed_agent_lookup"
        absent = {
            "airflow.providers.common.ai": None,
            "airflow.providers.common.ai.operators": None,
            "airflow.providers.common.ai.operators.agent": None,
            "airflow.providers.common.ai.toolsets": None,
        }
        with mock.patch.dict(sys.modules, absent):
            sys.modules.pop(name, None)
            with self.assertRaises(ImportError) as caught:
                importlib.import_module(name)
        self.assertEqual(
            str(caught.exception),
            "This example pipeline needs Airflow's AI provider (apache-airflow-providers-common-ai), "
            "which the extra airflow-provider-assayed[ai] installs.",
        )
        self.assertIsInstance(caught.exception.__cause__, ImportError)

    def test_the_example_prompts_follow_the_wording_rules(self):
        if HookToolset is None:
            self.skipTest("Airflow's AI provider is not installed")
        from assayed_airflow.example_dags import example_assayed_agent_lookup as example

        self.assertEqual(wording_violations(example.SYSTEM_PROMPT), [])
        self.assertEqual(wording_violations(example.QUESTION), [])

    def test_the_agent_example_says_its_prompts_are_an_example(self):
        """The example's prompts are the company's own; its docstring says so to the user,
        and this sentence is kept (read from the source, so it runs without the AI provider)."""
        source = (EXAMPLE_DAGS / "example_assayed_agent_lookup.py").read_text(encoding="utf-8")
        docstring = " ".join(ast.get_docstring(ast.parse(source)).split())
        self.assertIn("The prompts are an example; in your own pipeline the prompts are yours.", docstring)


@unittest.skipIf(HookToolset is None, "Airflow's AI provider is not installed")
class AgentLookupTest(CapabilityServerCase):
    extra_env = {
        "AIRFLOW_CONN_PYDANTICAI_DEFAULT": json.dumps({"conn_type": "pydanticai", "extra": {"model": "test"}}),
        "AIRFLOW__CORE__DAGS_FOLDER": str(EXAMPLE_DAGS),
    }

    def run_example(self):
        from assayed_airflow.example_dags.example_assayed_agent_lookup import dag

        return dag.test()

    def agent_output(self, dag_run):
        return dag_run.get_task_instance(TASK_ID).xcom_pull(task_ids=TASK_ID)

    def test_the_toolset_offers_exactly_the_two_lookups_with_their_descriptions(self):
        import asyncio

        from pydantic_ai import RunContext
        from pydantic_ai.models.test import TestModel
        from pydantic_ai.usage import RunUsage

        toolset = HookToolset(AssayedHook(), allowed_methods=list(LOOKUPS), tool_prefix="capability_data")
        tools = asyncio.run(toolset.get_tools(RunContext(deps=None, model=TestModel(), usage=RunUsage())))
        self.assertEqual(sorted(tools), sorted(TOOLS))
        for name, tool in tools.items():
            with self.subTest(tool=name):
                self.assertEqual(wording_violations(tool.tool_def.description, description=True), [])
                self.assertNotIn("amount", json.dumps(tool.tool_def.parameters_json_schema))

    def test_the_test_model_calls_every_tool_and_every_result_carries_the_notice(self):
        dag_run = self.run_example()
        self.assertEqual(dag_run.state, "success")
        output = as_json(self.agent_output(dag_run))
        self.assertEqual(sorted(output), sorted(TOOLS))
        results = {name: as_json(content) for name, content in output.items()}
        self.assertEqual([r["railId"] for r in results[TOOLS[0]]["rails"]], SERVED_ORDER)
        # The test model invents its arguments, so the rail it asks for is not listed.
        self.assertEqual(results[TOOLS[1]]["kind"], "rail_not_listed")
        self.assertEqual(results[TOOLS[1]]["listedRailIds"], SERVED_ORDER)
        for name, result in results.items():
            self.assertEqual(result["notice"], SERVED["notice"], name)

    def test_a_scripted_model_reads_the_list_then_one_rail_in_full(self):
        from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
        from pydantic_ai.models.function import FunctionModel

        from airflow.providers.common.ai.hooks.pydantic_ai import PydanticAIHook

        returns = []

        def scripted(messages, info):
            returns[:] = [p.content for m in messages for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)]
            if not returns:
                return ModelResponse(parts=[ToolCallPart(TOOLS[0], {})])
            if len(returns) == 1:
                first = json.loads(returns[0])["rails"][0]["railId"]
                return ModelResponse(parts=[ToolCallPart(TOOLS[1], {"rail_id": first})])
            return ModelResponse(parts=[TextPart("done")])

        with mock.patch.object(PydanticAIHook, "get_conn", autospec=True, return_value=FunctionModel(scripted)):
            dag_run = self.run_example()
        self.assertEqual(dag_run.state, "success")
        record = json.loads(returns[1])
        self.assertEqual(record["kind"], "rail_capabilities")
        self.assertEqual(record["railId"], SERVED_ORDER[0])
        self.assertEqual(record, get_rail_capabilities(CapabilityReader(self.server.base_url), SERVED_ORDER[0]))

    def test_the_agent_task_fails_when_the_posture_gates_capabilities(self):
        self.gate_capabilities()
        self.assertEqual(self.run_example().state, "failed")


if __name__ == "__main__":
    unittest.main()
