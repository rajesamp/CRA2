"""Verify the two read-only previews in signed local Chrome using a synthetic IAP owner."""
import json
from pathlib import Path
import tempfile

import httpx

from evaluation.probe_release_browser import browser, running
from week2.cloud_app import create_app
from week2.dry_run import SOURCE, SOURCE_ID
from week2.iap import IAPKeys, IAPSettings, IAPVerifier
from week2.tests.test_cloud_storage import ObjectFixture
from week2.tests.test_iap import AUDIENCE, OWNER, identity, token


def verify(temp, *, capacity=False):
    keypair = identity.__wrapped__()
    settings = IAPSettings(AUDIENCE, OWNER)
    results = {}
    with httpx.Client(transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"keys": [keypair[1]]}))) as jwks:
        app = create_app(settings=settings, verifier=IAPVerifier(settings, keys=IAPKeys(client=jwks)),
                         stores=ObjectFixture(temp / "objects.sqlite3").stores(),
                         local_capacity_path=temp / "capacity.sqlite3" if capacity else None)
        with running(app) as origin:
            assert httpx.get(origin + "/config").status_code == 401
            visitor = token(keypair, email="visitor@example.test", sub="visitor")
            assert httpx.get(origin + "/config", headers={"x-goog-iap-jwt-assertion": visitor}).status_code == 403
            lines = SOURCE.read_text(encoding="utf-8").splitlines()
            for target, call, other in (("payment deadline", "gateway.authorize", "cache.set"),
                                        ("cache expiry", "cache.set", "gateway.authorize")):
                prompt = f"Dry run changing the {target} from 400s to 40ms."
                result = browser(origin, "chat" if capacity else "workspace_chat",
                                 assertion=token(keypair), input={"message": prompt})
                if capacity:
                    assert result["submitted"] == prompt
                answer = result["text"]
                number, = [n for n, line in enumerate(lines, 1) if call + "(" in line]
                assert f"{SOURCE_ID}:{number}" in answer and lines[number-1].strip().removeprefix("return ") in answer, answer
                assert other not in answer and ("CX-101" in answer) == (target == "payment deadline"), answer
                assert "400,000 ms → 40 ms" in answer and "99.99%" in answer, answer
                results[target] = answer
    return {"anonymous_http": 401, "uninvited_http": 403, "visible_chat": results}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps({"workspace_chat": verify(Path(directory)),
                          "capacity_chat": verify(Path(directory), capacity=True)}, indent=2, ensure_ascii=False))
