"""Verify rendered citations in local Chrome. Only --live-pr47 reads public GitHub."""
import argparse
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import httpx

from evaluation.pr_api_fixture import RecordedAPI
from evaluation.probe_pr_citations import RECORDING, git, local_control
from evaluation.probe_release_browser import browser, running
from week2 import github_pr
from week2.cloud_app import create_app
from week2.iap import IAPKeys, IAPSettings, IAPVerifier
from week2.pr_citations import DATA_REVISION, REPOSITORY, SOURCE_ID
from week2.tests.test_cloud_storage import ObjectFixture
from week2.tests.test_iap import AUDIENCE, OWNER, identity, token


def verify(directory, *, live_pr47=False):
    recorded = json.loads(RECORDING.read_bytes())
    source = recorded["after"]["source"]
    control_dir = directory / "both-cuts"
    cut = local_control(control_dir, source, source.replace("=400_000)", "=40)"))
    control_number = 900001  # Always intercepted in this isolated test process.
    history_api, cuts_api = RecordedAPI(47, recorded), RecordedAPI(control_number, cut)
    actual_reader = github_pr.read
    calls = []

    async def reader(number):
        calls.append(number)
        if number == 47 and live_pr47:
            return await actual_reader(47)
        api = {47: history_api, control_number: cuts_api}[number]
        return await actual_reader(number, transport=httpx.MockTransport(api.respond))

    settings = IAPSettings(AUDIENCE, OWNER)
    keys = identity.__wrapped__()
    with (httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"keys": [keys[1]]}))) as jwks,
          patch.object(github_pr, "read", reader)):
        app = create_app(settings=settings, verifier=IAPVerifier(settings, keys=IAPKeys(client=jwks)),
                         stores=ObjectFixture(directory / "objects.sqlite3").stores())
        with running(app) as origin:
            assert httpx.get(origin + "/config").status_code == 401
            visitor = token(keys, email="visitor@example.test", sub="visitor")
            assert httpx.get(origin + "/config", headers={"x-goog-iap-jwt-assertion": visitor}).status_code == 403
            assert not calls
            def submit(message):
                return browser(origin, "workspace_chat", assertion=token(keys), input={"message": message}, readLinks=True)
            historical = submit(f"https://github.com/{REPOSITORY}/pull/47")
            combined = submit(f"Dry run PR #{control_number}")
    assert calls == [47, control_number], (calls, historical["text"], combined["text"])
    prefix = f"https://github.com/{REPOSITORY}/blob"
    repo = RECORDING.parents[2]
    historical_lines = git(repo, "show", f"{recorded['head']}:{SOURCE_ID}").splitlines()
    assert "1 of 9" in historical["text"] and historical["text"].count("No previous value") == 2
    assert "CX-101" not in historical["text"]
    assert historical["links"] == [{"label": f"{SOURCE_ID}:{line}", "href": f"{prefix}/{recorded['head']}/{SOURCE_ID}#L{line}"}
                                    for line in (5, 9)], historical
    incident_href = f"{prefix}/{DATA_REVISION}/data/incidents.json#L2"
    expected = []
    for line, setting in ((5, "timeout_ms"), (9, "ttl_ms")):
        assert f"{setting}=400_000)" in historical_lines[line-1]
        for side, value in (("merge_base", "400_000"), ("head", "40")):
            revision = cut[side]
            actual = git(control_dir, "show", f"{revision}:{SOURCE_ID}").splitlines()[line-1]
            assert f"{setting}={value})" in actual
            expected.append({"label": f"{SOURCE_ID}:{line}", "href": f"{prefix}/{revision}/{SOURCE_ID}#L{line}"})
        if setting == "timeout_ms":
            expected.append({"label": "Synthetic incident CX-101", "href": incident_href})
    assert combined["links"] == expected, combined
    payment, cache = combined["text"].split("Cache expiry")
    assert "CX-101" in payment and "CX-101" not in cache and "No matching incident" in cache
    assert all("400,000 ms → 40 ms" in section for section in (payment, cache))
    row = json.loads(git(repo, "show", f"{DATA_REVISION}:data/incidents.json").splitlines()[1].rstrip(","))
    assert row["incident_id"] == "CX-101" and "4 s to 400 ms" in row["root_cause"]
    return {"anonymous_http": 401, "uninvited_http": 403,
            "pr_47": {"intake": "public GitHub" if live_pr47 else "recorded API", "head": recorded["head"],
                      "published_code_links": historical["links"], "incident_citations": 0},
            "combined_cuts": {"intake": "simulated GitHub API, unpublished local Git commits",
                              "verified_old_and_new_lines": {"payment deadline": 5, "cache expiry": 9},
                              "verified_code_links": 4, "payment_incident": incident_href, "cache_incident": None}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-pr47", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(verify(Path(directory), live_pr47=args.live_pr47), indent=2))
