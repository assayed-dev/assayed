"""The system test's negative control: it must fail against a deliberately broken copy of the record.

Serves the copy of the published capability data kept with the reader's tests (captured from
https://data.assayed.dev/) from a local server, and runs the system test (test_live_record.py beside
this file) against it, once unchanged and once for each planted fault. The unchanged copy must pass,
every planted fault must fail, and every request the test makes must carry the User-Agent ending
" system-test". Nothing here reads the network: the server listens on 127.0.0.1 only.

Run from the airflow directory, in the environment the provider's suite runs in:
    .venv/bin/python -I tests/system/negative_controls.py
"""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "python" / "tests"))

from capability_server import FIXTURES, CapabilityTestServer  # noqa: E402


def read(path):
    return json.loads((FIXTURES / path).read_text(encoding="utf-8"))


def body(value):
    return json.dumps(value).encode("utf-8")


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def first_rail():
    rail = read("capabilities/index.json")["rails"][0]
    return rail["vc"]


def changed_after_signing():
    path = first_rail()
    envelope = read(path)
    prefix, jwt = envelope["id"].split(",", 1)
    header, payload, signature = jwt.split(".")
    claims = json.loads(b64url_decode(payload))
    claims["validFrom"] = "2000-01-01T00:00:00Z"
    envelope["id"] = f"{prefix},{header}.{b64url(json.dumps(claims).encode('utf-8'))}.{signature}"
    return {path: body(envelope)}


def posture_withholds_the_data():
    posture = read("posture.json")
    posture["surfaces_live"] = [s for s in posture["surfaces_live"] if s != "tier2_capabilities"]
    return {"posture.json": body(posture)}


def a_listed_rail_has_no_record():
    return {first_rail(): None}


def the_issuer_publishes_another_key():
    document = read(".well-known/did.json")
    jwk = document["verificationMethod"][0]["publicKeyJwk"]
    x = bytearray(b64url_decode(jwk["x"]))
    x[-1] ^= 1
    jwk["x"] = b64url(bytes(x))
    return {".well-known/did.json": body(document)}


def the_list_has_no_notice():
    rail_list = read("capabilities/index.json")
    rail_list.pop("notice")
    return {"capabilities/index.json": body(rail_list)}


def the_list_names_no_rail():
    rail_list = read("capabilities/index.json")
    rail_list["rails"] = []
    return {"capabilities/index.json": body(rail_list)}


PLANTED = [
    ("a credential changed after it was signed", changed_after_signing),
    ("the posture withholds the capability data", posture_withholds_the_data),
    ("a listed rail has no record (404)", a_listed_rail_has_no_record),
    ("the issuer document publishes another key", the_issuer_publishes_another_key),
    ("the list carries no notice", the_list_has_no_notice),
    ("the list names no rail", the_list_names_no_rail),
]


def run_system_test(server):
    env = dict(os.environ, ASSAYED_LIVE="1", ASSAYED_SYSTEM_BASE_URL=server.base_url)
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", str(HERE / "test_live_record.py")],
        cwd=str(HERE.parents[1]),
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    summary = [line for line in out.stdout.splitlines() if " passed" in line or " failed" in line or " error" in line]
    return out.returncode, (summary[-1].strip("= ") if summary else out.stdout[-300:])


def main():
    server = CapabilityTestServer().start()
    problems = []
    try:
        code, summary = run_system_test(server)
        agents = {request["user_agent"] for request in server.requests}
        print(f"unchanged copy: exit {code} ({summary})")
        if code != 0:
            problems.append("the unchanged copy did not pass")
        if not agents or not all(agent and agent.endswith(" system-test") for agent in agents):
            problems.append(f"a request did not carry the system-test User-Agent: {sorted(map(str, agents))}")
        else:
            print(f"every request carried the system-test User-Agent: {sorted(agents)}")
        refused = 0
        for name, plant in PLANTED:
            server.overrides.clear()
            server.overrides.update(plant())
            code, summary = run_system_test(server)
            print(f"planted, {name}: exit {code} ({summary})")
            if code == 0:
                problems.append(f"the system test passed with a planted fault: {name}")
            else:
                refused += 1
        print(f"{refused} of {len(PLANTED)} planted faults failed the system test")
    finally:
        server.stop()
    if problems:
        print("NOT AS EXPECTED: " + "; ".join(problems))
        return 1
    print("ALL AS EXPECTED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
