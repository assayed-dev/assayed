"""The reader is intent-free, as the published data is.

The publisher's own rule (its ADR-007): a query carries no payment intent
(amount, payee, asset to pay) and a response carries no score, rank or
recommendation. These tests make that a checked property of the reader:

1. no public function or method takes a payment-intent parameter;
2. no record the reader returns has a field or key naming a score, rank,
   recommendation or preference;
3. the reader has no code path to a gated surface (the scored query) and
   sorts nothing.

Each checker is also run against a planted violation, so a checker that
stops detecting anything fails here too.
"""

import dataclasses
import inspect
import re
import unittest

from assayed import capabilities
from capability_server import CapabilityTestServer

INTENT_TOKENS = {"amount", "payee", "payto", "asset", "assets", "price", "budget", "recipient", "spend", "wallet"}
VERDICT_PATTERN = re.compile(r"score|rank|recommend|best|optimal|prefer", re.IGNORECASE)


def public_callables(module):
    for name, member in vars(module).items():
        if name.startswith("_") or getattr(member, "__module__", None) != module.__name__:
            continue
        if inspect.isfunction(member):
            yield name, member
        elif inspect.isclass(member):
            for attr, value in vars(member).items():
                if inspect.isfunction(value) and (not attr.startswith("_") or attr in ("__init__", "__call__")):
                    yield f"{name}.{attr}", value


def intent_parameters(callables):
    found = []
    for name, function in callables:
        for parameter in inspect.signature(function).parameters:
            tokens = set(parameter.lower().split("_")) | {parameter.lower().replace("_", "")}
            if tokens & INTENT_TOKENS:
                found.append(f"{name}({parameter})")
    return found


def verdict_keys(value, path="record"):
    found = []
    if dataclasses.is_dataclass(value):
        for field in dataclasses.fields(value):
            if VERDICT_PATTERN.search(field.name):
                found.append(f"{path}.{field.name}")
            found += verdict_keys(getattr(value, field.name), f"{path}.{field.name}")
    elif isinstance(value, dict):
        for key, item in value.items():
            if VERDICT_PATTERN.search(str(key)):
                found.append(f"{path}[{key!r}]")
            found += verdict_keys(item, f"{path}[{key!r}]")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            found += verdict_keys(item, f"{path}[{index}]")
    return found


class IntentFreeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = CapabilityTestServer().start()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_no_public_callable_takes_a_payment_intent_parameter(self):
        callables = list(public_callables(capabilities))
        self.assertTrue(any(name == "CapabilityReader.capability" for name, _ in callables))
        self.assertEqual(intent_parameters(callables), [])

    def test_no_returned_record_carries_a_verdict(self):
        reader = capabilities.CapabilityReader(self.server.base_url)
        self.assertEqual(verdict_keys(reader.rails(), "rails()"), [])
        self.assertEqual(verdict_keys(reader.capabilities(), "capabilities()"), [])

    def test_no_path_to_a_gated_surface_and_no_sorting(self):
        source = inspect.getsource(capabilities)
        self.assertNotIn("scored_query", source)
        self.assertIsNone(re.search(r"\bsort(ed)?\s*\(|\.sort\s*\(", source))

    # Negative controls: the checkers must catch planted violations.

    def test_checker_catches_an_intent_parameter(self):
        def pick(rail_id, amount):
            return rail_id

        class Planted:
            def quote(self, pay_to, max_price):
                return None

        found = intent_parameters([("pick", pick), ("Planted.quote", Planted.quote)])
        self.assertEqual(found, ["pick(amount)", "Planted.quote(pay_to)", "Planted.quote(max_price)"])

    def test_checker_catches_a_verdict_key(self):
        @dataclasses.dataclass
        class Planted:
            rail_id: str
            score: float

        self.assertEqual(verdict_keys(Planted("R99", 0.9)), ["record.score"])
        self.assertEqual(verdict_keys({"x": [{"recommendedRail": "R99"}]}), ["record['x'][0]['recommendedRail']"])


if __name__ == "__main__":
    unittest.main()
