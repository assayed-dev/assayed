"""The reader against the shared contract's test records, pinned in tests/fixtures/contract-1.0/.

Every record goes through the reader's real entry point, its injectable fetch: a site is served
from the capability-data fixtures with the rail list and the credentials replaced by the
contract's records (a credential's JWT payload replaced, its header and signature kept, so
reading works and a signature check would fail).

- Valid records come back verbatim and in the served order.
- Invalid records: what the reader does with each today is recorded as a plain fact (it accepts
  them; it does not validate against the contract), and then what the reader received is
  validated against the pinned contract in the test, asserting the refusals each record names.
  The second half needs jsonschema and referencing, which the reader does not depend on; run it
  in an environment with tests/requirements-contract.txt installed, as the repository README shows.

- The served data (the fixtures, captured from https://data.assayed.dev/ on 2026-12-22) is
  validated against the contract: the contract refuses none of it, and a changed copy is refused.

No test relies on `format`: neither validator here enforces it, by the contract's rule.
The contract's rail shape (which rail) has no entry point in the reader, so its records are
only validated, not read.
"""

import base64
import hashlib
import json
import os
import pathlib
import re
import subprocess
import unittest

from assayed.capabilities import (
    CapabilityReadError,
    CapabilityReader,
    SourceUnavailable,
    get_rail_capabilities,
    list_rails,
)

try:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
except ImportError:  # the reader's own environments do not carry a schema validator
    Draft202012Validator = None

HERE = pathlib.Path(__file__).resolve().parent
PIN = HERE / "fixtures" / "contract-1.0"
SITE = HERE / "fixtures" / "capability-data"
SOURCE = re.compile(r"^Source: contract commit ([0-9a-f]{40})\.$", re.MULTILINE)
BASE = "https://contract.test/"
NEEDS_VALIDATOR = (
    "needs jsonschema and referencing: install tests/requirements-contract.txt, as the repository README shows"
)
COMBINING = {"allOf", "anyOf", "oneOf", "if", "then", "else", "$ref", "$dynamicRef"}

# What the reader does today with each invalid record served to it (it does not validate against the
# contract). "accepted" means every read and both lookups returned without error.
READER_TODAY = {
    "capability-list/invalid/alg-missing.case.json": "accepted",
    "capability-list/invalid/newline-validfrom.case.json": "accepted",
    "capability-list/invalid/newline-vc.case.json": "SourceUnavailable",
    "capability-list/invalid/railkey-mismatch.case.json": "accepted",
    "capability-list/invalid/railname-in-entry.case.json": "accepted",
    "capability-list/invalid/schema-missing.case.json": "accepted",
    "capability-list/invalid/schema-of-another-version.case.json": "accepted",
    "capability/invalid/credential-schema-missing.case.json": "accepted",
    "capability/invalid/credential-schema-of-another-version.case.json": "accepted",
    "capability/invalid/credential-schema-type.case.json": "accepted",
    "capability/invalid/railkey-of-another-rail.case.json": "accepted",
    "capability/invalid/served-today.case.json": "accepted",
    "capability/invalid/top-level-field.case.json": "accepted",
}

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cases(shape, kind):
    return sorted((PIN / "cases" / "1.0" / shape / kind).glob("*.case.json"))


def case_name(path):
    return path.relative_to(PIN / "cases" / "1.0").as_posix()


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _jwt(envelope_bytes):
    return json.loads(envelope_bytes.decode("utf-8"))["id"].split(",", 1)[1]


def payload_of(envelope_bytes):
    part = _jwt(envelope_bytes).split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def with_payload(envelope_bytes, payload):
    header, _, signature = _jwt(envelope_bytes).split(".")
    jwt = ".".join([header, _b64url(json.dumps(payload).encode("utf-8")), signature])
    envelope = json.loads(envelope_bytes.decode("utf-8"))
    envelope["id"] = envelope["id"].split(",", 1)[0] + "," + jwt
    return json.dumps(envelope).encode("utf-8")


def served_files():
    return {p.relative_to(SITE).as_posix(): p.read_bytes() for p in SITE.rglob("*") if p.is_file()}


def site(list_instance=None, payloads=None):
    files = served_files()
    if list_instance is not None:
        files["capabilities/index.json"] = json.dumps(list_instance).encode("utf-8")
    for rail_id, payload in (payloads or {}).items():
        path = f"capabilities/{rail_id}.vc.json"
        files[path] = with_payload(files[path], payload)
    return files


def reader_for(files):
    def fetch(url):
        path = url[len(BASE):] if url.startswith(BASE) else None
        if path not in files:
            raise SourceUnavailable(f"{url}: not served")
        return files[path]

    return CapabilityReader(BASE, fetch=fetch)


def valid_list():
    return load(cases("capability-list", "valid")[0])["instance"]


def valid_payloads():
    return {load(p)["instance"]["credentialSubject"]["railId"]: load(p)["instance"] for p in cases("capability", "valid")}


def validator(shape):
    schemas = {name: load(PIN / "src" / "1.0" / f"{name}.schema.json") for name in ("rail", "capability", "capability-list")}
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values()).crawl()
    return Draft202012Validator({"$ref": schemas[shape]["$id"]}, registry=registry)


def leaves(errors):
    found = set()
    for error in errors:
        if error.validator in COMBINING:
            found |= leaves(error.context)
        else:
            found.add(("".join(f"/{part}" for part in error.absolute_path), error.validator))
    return found


def refusals(errors):
    """Each refusal as (instance location, rule, the fields concerned)."""
    found = set()
    for error in errors:
        if error.validator in COMBINING:
            found |= refusals(error.context)
            continue
        location = "".join(f"/{part}" for part in error.absolute_path)
        if error.validator == "additionalProperties":
            allowed = set(error.schema.get("properties") or {})
            found |= {(location, error.validator, name) for name in error.instance if name not in allowed}
        elif error.validator == "required":
            found |= {(location, error.validator, name) for name in error.validator_value if name not in error.instance}
        else:
            found.add((location, error.validator, error.message))
    return found


class PinnedContractTest(unittest.TestCase):
    def test_every_pinned_file_matches_the_manifest(self):
        manifest = {name: digest for digest, name in
                    (line.split("  ", 1) for line in (PIN / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines() if line)}
        pinned = [p for p in PIN.rglob("*") if p.is_file() and p.name not in ("MANIFEST.sha256", "README.md")]
        self.assertEqual(len(pinned), 31)
        for path in pinned:
            name = path.relative_to(PIN).as_posix()
            with self.subTest(file=name):
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), manifest[name])

    def test_the_pin_holds_every_record_of_the_three_shapes(self):
        manifest = (PIN / "MANIFEST.sha256").read_text(encoding="utf-8")
        named = sorted(line.split("  ", 1)[1] for line in manifest.splitlines()
                       if any(f"  cases/1.0/{shape}/" in line for shape in ("capability-list", "capability", "rail")))
        held = sorted(p.relative_to(PIN).as_posix() for p in (PIN / "cases").rglob("*.case.json"))
        self.assertEqual(held, named)

    def test_the_pin_names_one_contract_commit(self):
        self.assertEqual(len(SOURCE.findall((PIN / "README.md").read_text(encoding="utf-8"))), 1)

    @unittest.skipUnless(os.environ.get("ASSAYED_CONTRACT_REPO"),
                         "set ASSAYED_CONTRACT_REPO to a clone of the contract's repository to check the pin against its commit")
    def test_the_pin_is_the_contract_at_its_commit(self):
        (commit,) = SOURCE.findall((PIN / "README.md").read_text(encoding="utf-8"))
        shown = subprocess.run(["git", "-C", os.environ["ASSAYED_CONTRACT_REPO"], "cat-file", "blob", f"{commit}:MANIFEST.sha256"],
                               capture_output=True, text=True, check=True).stdout
        contract = set(shown.splitlines())
        pinned = (PIN / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
        self.assertEqual([line for line in pinned if line not in contract], [])

    def test_the_pin_holds_no_other_shape(self):
        names = [line.split("  ", 1)[1] for line in (PIN / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines() if line]
        self.assertEqual(sorted(n for n in names if n.startswith("src/")), ["src/1.0/capability-list.schema.json", "src/1.0/capability.schema.json", "src/1.0/rail.schema.json"])
        self.assertEqual([n for n in names if not n.startswith(("src/1.0/", "cases/1.0/capability-list/", "cases/1.0/capability/", "cases/1.0/rail/"))], [])
        self.assertFalse((PIN / "bundle").exists())


class ValidRecordsThroughTheReaderTest(unittest.TestCase):
    def setUp(self):
        self.list_case = valid_list()
        self.payloads = valid_payloads()
        self.reader = reader_for(site(self.list_case, self.payloads))

    def test_there_are_six_valid_credentials_and_one_valid_list(self):
        self.assertEqual(sorted(self.payloads), ["R1", "R10", "R11", "R2", "R6", "R9"])
        self.assertEqual(len(cases("capability-list", "valid")), 1)

    def test_the_rail_list_comes_back_verbatim_and_in_order(self):
        rail_list = self.reader.rails()
        self.assertEqual(
            [(e.rail_id, e.rail_key, e.display_name, e.credential_path) for e in rail_list.rails],
            [(r["railId"], r["railKey"], r["displayName"], r["vc"]) for r in self.list_case["rails"]],
        )
        self.assertEqual(rail_list.notice, self.list_case["notice"])
        looked_up = list_rails(self.reader)
        self.assertEqual(looked_up["rails"], [{"railId": r["railId"], "railKey": r["railKey"], "displayName": r["displayName"]} for r in self.list_case["rails"]])
        self.assertEqual(looked_up["notice"], self.list_case["notice"])

    def test_every_credential_comes_back_verbatim_and_in_order(self):
        records = self.reader.capabilities()
        self.assertEqual([r.rail_id for r in records], [r["railId"] for r in self.list_case["rails"]])
        for record in records:
            payload = self.payloads[record.rail_id]
            with self.subTest(rail=record.rail_id):
                self.assertEqual(record.subject, payload["credentialSubject"])
                self.assertEqual(record.valid_from, payload.get("validFrom"))
                self.assertEqual(record.issuer, str(payload["issuer"]))
                self.assertEqual(list(record.credential_types), payload["type"])
                looked_up = get_rail_capabilities(self.reader, record.rail_id)
                subject = dict(payload["credentialSubject"])
                self.assertEqual(looked_up["notice"], subject.pop("notice"))
                self.assertEqual(looked_up["entries"], subject)
                self.assertEqual(looked_up["entries"]["railKey"], payload["credentialSubject"]["railKey"])
                self.assertEqual(looked_up["railKey"], payload["credentialSubject"]["railKey"])
                self.assertEqual(record.rail_key, payload["credentialSubject"]["railKey"])
                not_listed = get_rail_capabilities(self.reader, payload["credentialSubject"]["railKey"])
                self.assertEqual(not_listed["kind"], "rail_not_listed")  # lookups match railId only

    @unittest.skipIf(Draft202012Validator is None, NEEDS_VALIDATOR)
    def test_what_the_reader_received_conforms(self):
        files = site(self.list_case, self.payloads)
        self.assertEqual(leaves(validator("capability-list").iter_errors(json.loads(files["capabilities/index.json"]))), set())
        for rail_id in self.payloads:
            with self.subTest(rail=rail_id):
                received = payload_of(files[f"capabilities/{rail_id}.vc.json"])
                self.assertEqual(leaves(validator("capability").iter_errors(received)), set())


class InvalidRecordsThroughTheReaderTest(unittest.TestCase):
    def outcome(self, files, rail_id=None):
        reader = reader_for(files)
        try:
            list_rails(reader)
            reader.capabilities()
            for entry in reader.rails().rails:
                get_rail_capabilities(reader, entry.rail_id)
        except CapabilityReadError as error:
            return type(error).__name__
        return "accepted"

    def served_cases(self):
        for path in cases("capability-list", "invalid"):
            case = load(path)
            files = site(case["instance"], valid_payloads())
            yield path, case, files, json.loads(files["capabilities/index.json"]), "capability-list"
        for path in cases("capability", "invalid"):
            case = load(path)
            rail_id = case["instance"]["credentialSubject"]["railId"]
            files = site(valid_list(), {**valid_payloads(), rail_id: case["instance"]})
            yield path, case, files, payload_of(files[f"capabilities/{rail_id}.vc.json"]), "capability"

    def test_what_the_reader_does_with_each_invalid_record_today(self):
        seen = {case_name(path): self.outcome(files) for path, _case, files, _received, _shape in self.served_cases()}
        self.assertEqual(seen, READER_TODAY)

    @unittest.skipIf(Draft202012Validator is None, NEEDS_VALIDATOR)
    def test_what_the_reader_received_fails_with_the_refusals_the_record_names(self):
        for path, case, _files, received, shape in self.served_cases():
            with self.subTest(record=case_name(path)):
                self.assertEqual(case["instance"], received)
                self.assertEqual(sorted(leaves(validator(shape).iter_errors(received))),
                                 sorted(tuple(leaf) for leaf in case["expect"]["leaves"]))


class RailRecordsTest(unittest.TestCase):
    """The contract's rail shape (which rail) has no entry point in the reader; its records are validated only."""

    @unittest.skipIf(Draft202012Validator is None, NEEDS_VALIDATOR)
    def test_each_rail_record_is_refused_as_it_names(self):
        for path in cases("rail", "valid") + cases("rail", "invalid"):
            case = load(path)
            with self.subTest(record=case_name(path)):
                self.assertEqual(sorted(leaves(validator("rail").iter_errors(case["instance"]))),
                                 sorted(tuple(leaf) for leaf in case["expect"]["leaves"]))


class ServedDataAgainstTheContractTest(unittest.TestCase):
    """The served data against the contract: it meets it, and names the contract's rails in order."""

    def served(self):
        files = served_files()
        yield "capabilities/index.json", json.loads(files["capabilities/index.json"]), "capability-list"
        for rail in ("R1", "R2", "R6", "R9", "R10", "R11"):
            yield f"capabilities/{rail}.vc.json", payload_of(files[f"capabilities/{rail}.vc.json"]), "capability"

    @unittest.skipIf(Draft202012Validator is None, NEEDS_VALIDATOR)
    def test_the_contract_refuses_none_of_the_served_data(self):
        found = sorted((name, *refusal) for name, document, shape in self.served()
                       for refusal in refusals(validator(shape).iter_errors(document)))
        self.assertEqual(found, [])

    @unittest.skipIf(Draft202012Validator is None, NEEDS_VALIDATOR)
    def test_a_changed_copy_of_the_served_data_is_refused(self):
        documents = {name: (document, shape) for name, document, shape in self.served()}
        listed, _shape = documents["capabilities/index.json"]
        changed = json.loads(json.dumps(listed))
        changed["rails"][0]["railName"] = "a name"
        self.assertEqual(sorted(refusals(validator("capability-list").iter_errors(changed))),
                         [("/rails/0", "additionalProperties", "railName")])
        subject, _shape = documents["capabilities/R1.vc.json"]
        changed = json.loads(json.dumps(subject))
        del changed["credentialSchema"]
        self.assertEqual(sorted(refusals(validator("capability").iter_errors(changed))),
                         [("", "required", "credentialSchema")])

    def test_the_served_rails_and_keys_are_the_contract_records_in_the_same_order(self):
        documents = {name: document for name, document, _shape in self.served()}
        target = [(entry["railId"], entry["railKey"]) for entry in valid_list()["rails"]]
        self.assertEqual([(e["railId"], e["railKey"]) for e in documents["capabilities/index.json"]["rails"]], target)
        for rail_id, rail_key in target:
            with self.subTest(rail=rail_id):
                subject = documents[f"capabilities/{rail_id}.vc.json"]["credentialSubject"]
                self.assertEqual((subject["railId"], subject["railKey"]), (rail_id, rail_key))


if __name__ == "__main__":
    unittest.main()
