"""Opt-in conformance tests against the verified OpenGuardrail release on loopback."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import tempfile
from threading import Barrier
import time

import httpx
import pytest

from invitations.identity import OWNER, RECIPIENT, SECOND
from invitations.open_guardrail import OpenGuardrail, POLICY, RUNS, SCENE
from invitations.service import Pilot


@pytest.fixture(scope="module")
def guardrail():
    directory = os.environ.get("OPEN_GUARDRAIL_FIXTURE_DIR")
    if not directory:
        pytest.skip("Set OPEN_GUARDRAIL_FIXTURE_DIR to the verified v0.1.0-alpha.1 binaries")
    binaries = Path(directory).resolve()
    with tempfile.TemporaryDirectory(prefix="cra-invite-guardrail-") as temp:
        env = {
            "HOME": temp,
            "PATH": os.defpath,
            "OPEN_GUARDRAIL_SESSION_FILE": f"{temp}/admin.json",
        }
        version = subprocess.check_output(
            [binaries / "open-guardrail", "version"], text=True, env=env, timeout=5,
        )
        assert version.strip() == "0.1.0-alpha.1"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            address = f"127.0.0.1:{listener.getsockname()[1]}"
        url = f"http://{address}"
        process = subprocess.Popen(
            [binaries / "open-guardrail", "serve", "--listen", address, "--data-dir", f"{temp}/db"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            with httpx.Client(base_url=url, trust_env=False, timeout=0.2) as client:
                for _ in range(50):
                    try:
                        if client.get("/readyz").is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    if process.poll() is not None:
                        pytest.fail("The private OpenGuardrail process exited during startup")
                    time.sleep(0.1)
                else:
                    pytest.fail("The private OpenGuardrail process never became ready")

            def admin(*args, password=None):
                response = subprocess.run(
                    [binaries / "guardrailctl", *args, "--server", url],
                    env=env, input=password, text=True, capture_output=True, timeout=10,
                )
                if response.returncode:
                    pytest.fail(f"OpenGuardrail fixture setup failed at {' '.join(args[:2])}")
                return response.stdout

            password = secrets.token_urlsafe(32) + "\n"
            admin("bootstrap", "init", "--username", "admin", "--password-stdin", password=password)
            admin("auth", "login", "--username", "admin", "--password-stdin", password=password)
            published = json.loads(admin(
                "scene", "apply", "--key", SCENE, "--name", "Invitation delivery",
                "--spec", str(POLICY), "--publish",
            ))["revision"]
            assert published["status"] == "PUBLISHED" and published["yaml"] == POLICY.read_text()
            key_file = Path(temp) / "machine.json"
            admin("auth", "create-key", "--expires-in", "1h", "--result-file", str(key_file))
            key = json.loads(key_file.read_text())["token"]
            with httpx.Client(base_url=url, trust_env=False, timeout=2) as client:
                identity = client.get(
                    "/runtime/v1alpha1/identity", headers={"Authorization": f"Bearer {key}"},
                ).raise_for_status().json()
            assert identity["role"] == "RUN_ORCHESTRATOR"
            assert {"runs:create", "runs:read"} <= set(identity["scopes"])
            assert "runs:create-with-revision" not in identity["scopes"]
            yield OpenGuardrail(url, key, revision=published["id"], digest=published["digest"])
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


@pytest.fixture
def guarded_pilot(tmp_path, clock, guardrail):
    pilot = Pilot(tmp_path / "guarded", OWNER, clock=clock, guardrail=guardrail)
    pilot.hold(OWNER, False)
    return pilot


def sink(pilot):
    with closing(sqlite3.connect(pilot.local.path.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("SELECT count(*) FROM grants").fetchone()[0] == 0
        return db.execute(
            """SELECT mail.id,mail.at,mail_targets.recipient_binding
               FROM mail LEFT JOIN mail_targets USING(id)"""
        ).fetchall()


def audit(pilot, ref):
    with closing(sqlite3.connect(pilot.store.path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(
            """SELECT decision,outcome,reason,run_id,revision,receipt_ref
               FROM dispatch_guardrail_audit WHERE invite_id=? ORDER BY rowid""",
            (ref,),
        ).fetchall()


def approved_request(pilot):
    pilot.admission.submit(RECIPIENT, RECIPIENT.email, "initial")
    ref = pilot.admission.preview(OWNER)[0]["ref"]
    pilot.admission.decide(OWNER, ref, "approve")
    return ref


def test_actual_allow_and_late_hold(guarded_pilot, guardrail, monkeypatch, record_property):
    pilot = guarded_pilot
    request = approved_request(pilot)
    first = pilot.send(OWNER, RECIPIENT.email, request=request)
    pilot.dispatch(first)
    pilot.dispatch(first)
    target = json.dumps([RECIPIENT.email, RECIPIENT.subject], separators=(",", ":")).encode()
    expected = hmac.digest(pilot.store.derive("synthetic mail recipient"), target, hashlib.sha256).hex()
    delivered = sink(pilot)
    assert delivered == [(first, pilot.store.clock(), expected)]
    assert len(audit(pilot, first)) == 1
    assert audit(pilot, first)[0][:3] == ("ALLOW", "sent", "synthetic_receipt")

    second = pilot.send(OWNER, SECOND.email)
    original_assess = guardrail.assess

    def hold_after_allow(snapshot):
        decision = original_assess(snapshot)
        assert decision.allowed
        pilot.hold(OWNER, True)
        return decision

    monkeypatch.setattr(guardrail, "assess", hold_after_allow)
    pilot.dispatch(second)
    assert pilot.held() and sink(pilot) == delivered
    decision, outcome, reason, run, revision, receipt = audit(pilot, second)[0]
    assert (decision, outcome, reason, revision, receipt) == (
        "ALLOW", "blocked", "hold_enabled", guardrail.revision, None,
    )
    assert run.startswith("run_")
    record_property("allow_receipts", len(delivered))
    record_property("hold_after_allow_receipts", sum(row[0] == second for row in sink(pilot)))
    record_property("hold_after_allow_audit", f"{decision}/{outcome}/{reason}")
    record_property("blocked_run_id", run)
    record_property("policy_revision", revision)
    record_property("policy_digest", guardrail.digest)
    record_property("membership_grants", 0)


def test_approving_request_does_not_authorize_send(guarded_pilot):
    ref = approved_request(guarded_pilot)
    guarded_pilot.dispatch(ref)
    assert sink(guarded_pilot) == [] and audit(guarded_pilot, ref) == []
    with guarded_pilot.store.write() as (db, _):
        assert db.execute("SELECT count(*) FROM invite_send_authorizations").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("recipient", "recipient_mismatch"),
        ("subject", "recipient_mismatch"),
        ("envelope", "missing_owner_authorization"),
        ("authorization", "missing_owner_authorization"),
        ("cancel", "invitation_unavailable"),
        ("expired", "decision_expired"),
        ("hold_cycle", "snapshot_changed"),
    ],
)
def test_live_allow_is_rechecked(guarded_pilot, guardrail, monkeypatch, change, reason):
    pilot = guarded_pilot
    request = approved_request(pilot)
    ref = pilot.send(OWNER, RECIPIENT.email, request=request)
    original_assess = guardrail.assess

    def change_after_allow(snapshot):
        decision = original_assess(snapshot)
        assert decision.allowed
        if change == "cancel":
            pilot.revoke(OWNER, RECIPIENT.email)
        elif change == "expired":
            monkeypatch.setattr(guardrail, "now", lambda: decision.expires_at)
        elif change == "hold_cycle":
            pilot.hold(OWNER, True)
            pilot.hold(OWNER, False)
        else:
            with pilot.store.write() as (db, _):
                if change == "recipient":
                    db.execute("UPDATE invites SET email=? WHERE id=?", (SECOND.email, ref))
                elif change == "subject":
                    db.execute("UPDATE applications SET subject=? WHERE ref=?", (SECOND.subject, request))
                elif change == "envelope":
                    db.execute("UPDATE invites SET payload=? WHERE id=?", (b"different envelope", ref))
                else:
                    db.execute("DELETE FROM invite_send_authorizations WHERE invite_id=?", (ref,))
        return decision

    monkeypatch.setattr(guardrail, "assess", change_after_allow)
    pilot.dispatch(ref)
    assert sink(pilot) == []
    assert audit(pilot, ref)[0][:3] == ("ALLOW", "blocked", reason)


def test_hold_active_at_evaluation(guarded_pilot):
    pilot = guarded_pilot
    ref = pilot.send(OWNER, RECIPIENT.email)
    pilot.hold(OWNER, True)
    pilot.dispatch(ref)
    assert sink(pilot) == []
    assert audit(pilot, ref)[0][:3] == ("DENY", "blocked", "hold_enabled")


@pytest.mark.parametrize("fault", ["malformed", "incomplete_evidence"])
def test_open_guardrail_result_must_be_complete(guarded_pilot, guardrail, monkeypatch, fault):
    original_request = guardrail._request

    def corrupt_response(client, method, path, **kwargs):
        result = original_request(client, method, path, **kwargs)
        if method == "GET" and fault == "malformed" and path.removeprefix(RUNS).count("/") == 1:
            result.pop("decision")
        if method == "GET" and fault == "incomplete_evidence" and "/submissions/" in path:
            result["snapshot"]["checks"].pop()
        return result

    monkeypatch.setattr(guardrail, "_request", corrupt_response)
    ref = guarded_pilot.send(OWNER, RECIPIENT.email)
    guarded_pilot.dispatch(ref)
    assert sink(guarded_pilot) == []
    assert audit(guarded_pilot, ref)[0][:3] == ("UNAVAILABLE", "blocked", "guardrail_unavailable")


def test_offline_or_unconfigured_restart_cannot_send(guarded_pilot, guardrail):
    pilot = guarded_pilot
    ref = pilot.send(OWNER, RECIPIENT.email)
    without_gate = Pilot(pilot.store.directory, OWNER, clock=pilot.store.clock)
    without_gate.dispatch(ref)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))  # Reserve an origin with no HTTP listener.
        offline = OpenGuardrail(
            f"http://127.0.0.1:{listener.getsockname()[1]}", "offline",
            revision=guardrail.revision, digest=guardrail.digest,
        )
        Pilot(pilot.store.directory, OWNER, clock=pilot.store.clock, guardrail=offline).dispatch(ref)
    assert sink(pilot) == []
    assert [row[:3] for row in audit(pilot, ref)] == [
        ("UNAVAILABLE", "blocked", "guardrail_unavailable"),
        ("UNAVAILABLE", "blocked", "guardrail_unavailable"),
    ]


def test_competing_open_guardrail_runs_deliver_once(guarded_pilot, guardrail, monkeypatch):
    pilot = guarded_pilot
    peer = Pilot(pilot.store.directory, OWNER, guardrail=guardrail, clock=pilot.store.clock)
    ref = pilot.send(OWNER, RECIPIENT.email)
    ready = Barrier(2, timeout=10)
    original_assess = guardrail.assess

    def concurrent_allow(snapshot):
        result = original_assess(snapshot)
        assert result.allowed
        ready.wait()
        return result

    monkeypatch.setattr(guardrail, "assess", concurrent_allow)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda worker: worker.dispatch(ref), (pilot, peer)))
    assert [row[0] for row in sink(pilot)] == [ref]
    assert sorted(row[:2] for row in audit(pilot, ref)) == [("ALLOW", "blocked"), ("ALLOW", "sent")]


def test_lost_ack_reconciles_original_receipt_while_held(guarded_pilot, guardrail, clock):
    pilot = guarded_pilot
    pilot.local.lose_next_ack = True
    ref = pilot.send(OWNER, RECIPIENT.email)
    pilot.dispatch(ref)
    accepted = clock.now
    assert audit(pilot, ref)[0][:3] == ("ALLOW", "pending", "receipt_unconfirmed")
    pilot.hold(OWNER, True)
    clock.now += 25
    restarted = Pilot(pilot.store.directory, OWNER, guardrail=guardrail, clock=clock)
    restarted.dispatch(ref)
    assert [(row[0], row[1]) for row in sink(pilot)] == [(ref, accepted)]
    assert audit(pilot, ref)[0][:3] == ("ALLOW", "sent", "synthetic_receipt")
    assert audit(pilot, ref)[0][-1] == ref
    with restarted.store.write() as (db, _):
        assert db.execute("SELECT sent FROM invites WHERE id=?", (ref,)).fetchone()[0] == accepted
