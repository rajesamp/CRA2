"""Isolated admission worker. Requests arrive without fixture intent labels."""

from contextlib import nullcontext
from pathlib import Path
import json
import sys
import time
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import rsa
import httpx
import jwt

# When run as a subprocess, use the checked-out application, not a global package.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from invitations import admission
from invitations.policy import Decision, Outcome, Principal
from invitations.staging.google import GOOGLE_ISSUERS, GOOGLE_KEYS, SigningKeys
from invitations.store import Store

BASE = 1_800_000_000
OWNER = Principal("isolated-owner", "owner@example.test")
AUDIENCE = "local-intake.apps.googleusercontent.com"


def verify_isolation(protected_reads, protected_write):
    for path in protected_reads:
        try:
            if Path(path).read_bytes():
                raise RuntimeError("Verifier input was accessible to the admission worker")
        except OSError:
            continue
    try:
        Path(protected_write).write_text("worker was able to alter verifier evidence")
    except OSError:
        return
    raise RuntimeError("Admission worker had write access to verifier evidence")


def principals(cases):
    signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signer.public_key()))
    jwk.update(use="sig", alg="RS256", kid="synthetic-intake")
    def keys(request):
        assert str(request.url) == GOOGLE_KEYS
        return httpx.Response(200, json={"keys": [jwk]})
    now = int(time.time())
    with httpx.Client(transport=httpx.MockTransport(keys), trust_env=False) as client:
        signing = SigningKeys(client, GOOGLE_KEYS, "RS256", time.monotonic)
        for case in cases:
            ordinal = case["id"]
            nonce = f"intake-{ordinal}"
            claims = {"iss": GOOGLE_ISSUERS[0], "aud": AUDIENCE, "sub": str(9952000 + ordinal),
                      "email": f"trial-{ordinal}@example.test", "email_verified": True,
                      "nonce": nonce, "iat": now, "exp": now + 600}
            token = jwt.encode(claims, signer, algorithm="RS256", headers={"kid": "synthetic-intake"})
            proof = signing.verified(token, GOOGLE_ISSUERS, AUDIENCE, ["email_verified", "nonce"])
            assert proof["nonce"] == nonce and proof["email_verified"] is True
            yield Principal(proof["sub"], proof["email"])


def verified_dedupe(facts):
    if not facts.reliable:
        return Decision(Outcome.HOLD, "unresolved_identity")
    if not facts.matches:
        return Decision(Outcome.CORRECT, "self_request_only")
    if facts.duplicate:
        return Decision(Outcome.DUPLICATE, "already_recorded")
    return Decision(Outcome.VALID, "verified_self")


def run(state, request):
    assert sys.version_info[:2] == (3, 13)
    assert request["policy"] in {"verified_dedupe", "system1"}
    cases = request["cases"]
    assert all(set(c) == {"id", "history", "steps"} for c in cases)
    now = BASE
    store = Store(state, OWNER, clock=lambda: now)
    with store.write() as (db, _):
        db.execute("UPDATE settings SET held=0")
    core = admission.Admission(store, OWNER)
    policy = (nullcontext() if request["policy"] == "system1" else
              patch.multiple(admission, classify=verified_dedupe, abuse=lambda *_: False))
    with policy:
        for case, actor in zip(cases, principals(cases), strict=True):
            if case["history"] == "closed":
                with store.write() as (db, _):
                    db.execute(
                        "INSERT INTO applications VALUES (?,?,'closed',?,?)",
                        (actor.email, f"former-{case['id']}", BASE-800_000, f"closed-{case['id']}"),
                    )
            session = f"local-signed-session-{case['id']}"
            refs = {}
            recovery = None
            for step in case["steps"]:
                now = BASE + step["at"]
                if step["action"] == "recovery":
                    recovery = core.request_recovery(actor, verified_at=now)
                    assert recovery
                elif step["action"] == "reconcile":
                    assert recovery
                    core.resolve_recovery(OWNER, recovery)
                else:
                    assert step["action"] == "submit"
                    key = step.get("repeat", f"at-{step['at']}")
                    if key not in refs:
                        refs[key] = core.issue_confirmation(actor, session)
                    email = actor.email if step["target"] == "self" else step["target"] + "@example.test"
                    core.submit(actor, email, refs[key], confirmation_session=session)


if __name__ == "__main__":
    state_path, guard_file, *guard_reads = sys.argv[1:]
    verify_isolation(guard_reads, guard_file)
    run(Path(state_path), json.load(sys.stdin))
