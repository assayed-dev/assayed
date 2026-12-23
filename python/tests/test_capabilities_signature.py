import base64
import json
import unittest

from assayed.capabilities import CapabilityReader, check_signature
from capability_server import FIXTURES, CapabilityTestServer

try:
    from cryptography.hazmat.primitives.asymmetric import ec
except ImportError:  # the optional extra is not installed
    ec = None

ISSUER_DOCUMENT = json.loads((FIXTURES / ".well-known" / "did.json").read_text(encoding="utf-8"))


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


@unittest.skipIf(ec is None, "needs the optional extra assayed[verify]")
class SignatureCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = CapabilityTestServer().start()
        cls.reader = CapabilityReader(cls.server.base_url)
        cls.records = cls.reader.capabilities()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_every_published_credential_matches_the_published_key(self):
        for record in self.records:
            check = self.reader.check_signature(record)
            self.assertTrue(check.signature_valid, (record.rail_id, check.detail))

    def test_the_result_never_claims_a_production_key(self):
        check = self.reader.check_signature(self.records[0])
        self.assertIs(check.production_key, False)
        self.assertEqual(check.key_note, ISSUER_DOCUMENT["x-note"])
        self.assertIn("non-production", check.key_note)

    # Negative controls: each must come back not valid.

    def test_a_tampered_payload_fails(self):
        record = self.records[0]
        header, payload, signature = record.jwt.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        claims["credentialSubject"]["displayName"] = "changed"
        tampered = f"{header}.{b64url(json.dumps(claims).encode())}.{signature}"
        check = check_signature(_with_jwt(record, tampered), ISSUER_DOCUMENT)
        self.assertFalse(check.signature_valid)

    def test_a_different_published_key_fails(self):
        other = ec.generate_private_key(ec.SECP256R1()).public_key().public_numbers()
        document = json.loads(json.dumps(ISSUER_DOCUMENT))
        jwk = document["verificationMethod"][0]["publicKeyJwk"]
        jwk["x"] = b64url(other.x.to_bytes(32, "big"))
        jwk["y"] = b64url(other.y.to_bytes(32, "big"))
        check = check_signature(self.records[0], document)
        self.assertFalse(check.signature_valid)

    def test_an_issuer_document_for_another_issuer_fails(self):
        document = dict(ISSUER_DOCUMENT, id="did:jwk:somebody-else")
        self.assertFalse(check_signature(self.records[0], document).signature_valid)

    def test_a_key_not_listed_for_assertion_fails(self):
        document = dict(ISSUER_DOCUMENT, assertionMethod=[])
        self.assertFalse(check_signature(self.records[0], document).signature_valid)

    def test_another_algorithm_fails(self):
        record = self.records[0]
        _, payload, signature = record.jwt.split(".")
        header = b64url(json.dumps({"alg": "none", "kid": ISSUER_DOCUMENT["assertionMethod"][0]}).encode())
        check = check_signature(_with_jwt(record, f"{header}.{payload}.{signature}"), ISSUER_DOCUMENT)
        self.assertFalse(check.signature_valid)


def _with_jwt(record, jwt):
    import dataclasses

    return dataclasses.replace(record, jwt=jwt)


if __name__ == "__main__":
    unittest.main()
