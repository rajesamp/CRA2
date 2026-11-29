"""Verify the PR citation pilot against immutable source bytes, without a checkout history or GitHub."""
from copy import deepcopy
import json
import socket

import pytest

from cra2 import config
from evaluation import pr_citations as citations
from evaluation.probe_pr_citations import RECORDING, git, local_control, probe


PATH = "week2/fixtures/checkout_calls.py"
HEAD_47 = "591815c0db63996d4ba135cea0cf37a65629e6bf"
MERGE_BASE_47 = "c88998697da2c1e4bdffd9d5acde28337906f3ea"
FIELDS = {"payment deadline": (5, "timeout_ms"), "cache expiry": (9, "ttl_ms")}


@pytest.fixture(scope="module", autouse=True)
def no_network():
    def forbidden(*args, **kwargs):
        pytest.fail("Citation replay attempted a network lookup")
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(socket, "getaddrinfo", forbidden)
        monkeypatch.setattr(socket.socket, "connect", forbidden)
        monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
        yield


@pytest.fixture(scope="module")
def recording():
    return json.loads(RECORDING.read_bytes())


@pytest.fixture(scope="module")
def controls_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("pr-controls")


@pytest.fixture(scope="module")
def replay(controls_dir, no_network):
    return probe(controls_dir)


def test_retained_receipt_matches_fresh_replay(replay):
    receipt = RECORDING.parents[2] / "intent/pr-diff-dry-run/offline-citations.json"
    assert replay == json.loads(receipt.read_bytes())


def test_pr47_added_calls_have_exact_links_and_no_invented_cut(recording, replay):
    result = replay["recorded_pr_47"]
    assert result["pr"] == 47 and result["repository"] == "rajesamp/CRA2"
    assert result["head"] == HEAD_47 and result["merge_base"] == MERGE_BASE_47
    assert result["base"] == "9eb48313be221891387a41034f35a03fbc17280c"
    assert recording["head_blob"] == "64555dedf1e4ea05b482864a10086422d7eebf43"
    assert result["coverage"]["changed_files"] == 9 and result["coverage"]["reviewed"] == [PATH]
    assert len(result["coverage"]["outside_pilot"]) == 8
    assert [f["setting"] for f in result["findings"]] == list(FIELDS)
    for finding in result["findings"]:
        line, field = FIELDS[finding["setting"]]
        new = finding["after"]
        assert finding["change"] == "added" and finding["before"] is None and finding["incident"] is None
        assert new["url"] == f"https://github.com/rajesamp/CRA2/blob/{HEAD_47}/{PATH}#L{line}"
        assert new["line"] == line and new["source_line"] == recording["after"]["source"].splitlines()[line-1]
        assert new["value_ms"] == 400_000 and f"{field}=400_000" in new["source_line"]


@pytest.mark.parametrize("name,settings", [
    ("payment_cut", ["payment deadline"]), ("cache_cut", ["cache expiry"]), ("both_cuts", list(FIELDS))])
def test_cut_citations_resolve_on_both_sides_and_only_payment_matches(replay, controls_dir, name, settings):
    result = replay[name]
    assert result["pr"] is None  # Local Git controls have no published PR.
    assert [f["setting"] for f in result["findings"]] == settings
    for finding in result["findings"]:
        line, field = FIELDS[finding["setting"]]
        assert finding["change"] == "modified"
        for side, rev, value, spelling in (("before", "merge_base", 400_000, "400_000"), ("after", "head", 40, "40")):
            cite = finding[side]
            assert (cite["revision"], cite["path"], cite["line"], cite["value_ms"]) == (result[rev], PATH, line, value)
            actual = git(controls_dir / name, "show", f"{cite['revision']}:{cite['path']}").splitlines()[line-1]
            assert cite["source_line"] == actual and f"{field}={spelling})" in actual
            assert cite["url"] is None
        if finding["setting"] == "cache expiry":
            assert finding["incident"] is None and "CX-101" not in json.dumps(finding)
        else:
            incident = finding["incident"]
            assert incident["id"] == "CX-101" and incident["source"] == "synthetic"
            assert incident["url"] == f"https://github.com/rajesamp/CRA2/blob/{HEAD_47}/data/incidents.json#L2"
            row = json.loads((config.DATA_DIR / "incidents.json").read_text().splitlines()[1].rstrip(","))
            assert (row["incident_id"], row["root_cause"]) == (incident["id"], incident["recorded_cause"])
            assert "4 s to 400 ms" in incident["recorded_cause"]


def test_shifted_multiline_value_cites_the_literal_not_the_start_of_the_call(tmp_path, recording):
    before = recording["after"]["source"]
    after = "# Review control\n" + before.replace("order, timeout_ms=400_000)", "order,\n        timeout_ms=40\n    )")
    record = local_control(tmp_path / "shifted", before, after)
    finding, = citations.review(record, published=False)["findings"]
    assert finding["before"]["line"] == 5 and finding["after"]["line"] == 7
    assert finding["after"]["source_line"].strip() == "timeout_ms=40" and finding["incident"]["id"] == "CX-101"


@pytest.mark.parametrize("edit", ["increase", "equivalent", "variable", "duplicate", "nested", "nearby"])
def test_context_or_unverified_direction_cannot_trigger_an_incident(tmp_path, recording, edit):
    before = recording["after"]["source"]
    changed = {
        "increase": before.replace("timeout_ms=400_000", "timeout_ms=500_000"),
        "equivalent": before.replace("timeout_ms=400_000", "timeout_ms=400000"),
        "variable": before.replace("timeout_ms=400_000", "timeout_ms=deadline_ms"),
        "duplicate": before.replace("    return gateway.authorize", "    gateway.authorize(order, timeout_ms=40)\n    return gateway.authorize"),
        "nested": before.replace("    return gateway.authorize(order, timeout_ms=400_000)",
                                 "    if order is None:\n        return gateway.authorize(order, timeout_ms=10)\n"
                                 "    return gateway.authorize(order, timeout_ms=40)"),
        "nearby": before.replace("def authorize_order", "# Proposed deadline: 40 ms\ndef authorize_order"),
    }[edit]
    record = local_control(tmp_path / edit, before, changed)
    findings = citations.review(record, published=False)["findings"]
    assert [f["setting"] for f in findings] == (["payment deadline"] if edit == "increase" else [])
    assert "CX-101" not in json.dumps(findings)


def test_missing_or_unpinned_dataset_withholds_incident(tmp_path, recording, monkeypatch):
    source = recording["after"]["source"]
    record = local_control(tmp_path / "payment", source, source.replace("timeout_ms=400_000", "timeout_ms=40"))
    monkeypatch.setattr(citations.config, "DATA_DIR", tmp_path)
    assert citations.review(record, published=False)["findings"][0]["incident"] is None
    (tmp_path / "incidents.json").write_text('[{"incident_id":"CX-101","root_cause":"unverified"}]')
    assert citations.review(record, published=False)["findings"][0]["incident"] is None


def test_old_value_must_come_from_merge_base(tmp_path, recording):
    source = recording["after"]["source"]
    record = local_control(tmp_path / "payment", source, source.replace("timeout_ms=400_000", "timeout_ms=40"))
    record["base"] = recording["base"]
    finding, = citations.review(record, published=False)["findings"]
    assert finding["before"]["revision"] == record["merge_base"] != record["base"]
    record["before"]["revision"] = record["base"]
    with pytest.raises(ValueError, match="Unverified file version"):
        citations.review(record, published=False)


def test_snapshot_cannot_substitute_a_different_old_blob(tmp_path, recording):
    source = recording["after"]["source"]
    record = local_control(tmp_path / "payment", source, source.replace("timeout_ms=400_000", "timeout_ms=40"))
    old = record["before"]
    old["source"] = old["source"].replace("timeout_ms=400_000", "timeout_ms=200")
    old["blob"] = citations.blob_id(old["source"].encode())
    record["patch"] = record["patch"].replace("timeout_ms=400_000", "timeout_ms=200")
    with pytest.raises(ValueError, match="Unverified file change"):
        citations.review(record, published=False)


@pytest.mark.parametrize("fault", ["head", "blob", "path", "mode", "status", "hunk", "count", "inventory", "repo"])
def test_invalid_recording_fails_before_issuing_citations(recording, fault):
    record = deepcopy(recording)
    if fault == "head":
        record["after"]["revision"] = MERGE_BASE_47
    elif fault == "blob":
        record["after"]["source"] = record["after"]["source"].replace("400_000", "40")
    elif fault == "path":
        record["after"]["path"] = "some_other.py"
    elif fault == "mode":
        record["after"]["mode"] = "120000"
    elif fault == "status":
        record["status"] = "modified"
    elif fault == "hunk":
        record["patch"] = record["patch"].replace("400_000", "40")
    elif fault == "count":
        record["patch"] = record["patch"].replace("+1,9", "+1,8")
    elif fault == "inventory":
        record["changed_files"].pop()
    else:
        record["repository"] = "other/CRA2"
    with pytest.raises(ValueError):
        citations.review(record, published=True)
