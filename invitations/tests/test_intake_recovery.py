"""Recovery contracts for the local invitation pilot."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from invitations.admission import Closed
from invitations.identity import OWNER, RECIPIENT, SECOND
from invitations.policy import DAY, WEEK, Outcome, Principal
from invitations.service import Pilot


def history(store, requester=RECIPIENT, state="closed"):
    with store.write() as (db, now):
        db.execute(
            "INSERT INTO applications VALUES (?,? ,?,?,?)",
            (requester.email, "former-subject", state, now - 800_000, "old-request"),
        )


@pytest.mark.parametrize("offset", [0, .001])
def test_expired_ban_retry_requires_fresh_reference(pilot, clock, offset):
    deadline = clock.now + 60
    with pilot.store.write() as (db, _):
        db.execute(
            "INSERT INTO bans VALUES (?,?,?,0)",
            (RECIPIENT.subject, RECIPIENT.email, deadline),
        )

    assert pilot.admission.submit(RECIPIENT, RECIPIENT.email, "blocked").outcome == Outcome.SPAM
    clock.now = deadline - .001
    assert pilot.admission.submit(RECIPIENT, RECIPIENT.email, "blocked").outcome == Outcome.SPAM

    # Open another instance after the ban has expired.
    clock.now = deadline + offset
    restarted = Pilot(pilot.store.directory, OWNER, clock=clock)
    retry = restarted.admission.submit(RECIPIENT, RECIPIENT.email, "blocked")
    assert (retry.outcome.value, retry.reason) == ("resubmit", "ban_expired")
    assert restarted.admission.preview(OWNER) == []

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(
            lambda app: app.admission.submit(RECIPIENT, RECIPIENT.email, "fresh").outcome,
            (pilot, restarted),
        ))
    assert results == [Outcome.VALID, Outcome.VALID]
    assert len(restarted.admission.preview(OWNER)) == 1


def test_maintenance_retains_denied_replay_through_ban_expiry(pilot, clock):
    end = clock.now + WEEK
    with pilot.store.write() as (db, _):
        db.execute(
            "INSERT INTO bans VALUES (?,?,?,0)",
            (RECIPIENT.subject, RECIPIENT.email, end),
        )
    assert pilot.admission.submit(RECIPIENT, RECIPIENT.email, "blocked").outcome == Outcome.SPAM
    clock.now = end
    pilot.maintain()
    assert pilot.admission.submit(RECIPIENT, RECIPIENT.email, "blocked").outcome == Outcome.RESUBMIT
    assert pilot.admission.preview(OWNER) == []


def test_recovery_archives_old_binding_only_on_fresh_eligible_request(pilot, clock):
    history(pilot.store)
    app = pilot.admission
    assert app.submit(RECIPIENT, RECIPIENT.email, "first").outcome == Outcome.HOLD
    ref = app.request_recovery(RECIPIENT, verified_at=clock.now)
    assert ref and app.request_recovery(RECIPIENT, verified_at=clock.now) == ref
    with pytest.raises(PermissionError):
        app.resolve_recovery(SECOND, ref)
    app.resolve_recovery(OWNER, ref)
    assert app.preview(OWNER) == []
    with pilot.store.write() as (db, _):
        assert db.execute("SELECT subject FROM applications").fetchone()[0] == "former-subject"

    wrong = Principal("different-verified-subject", RECIPIENT.email)
    assert app.submit(wrong, wrong.email, "wrong").outcome == Outcome.HOLD
    with ThreadPoolExecutor(2) as pool:
        dispositions = list(pool.map(
            lambda key: app.submit(RECIPIENT, RECIPIENT.email, key).outcome,
            ("fresh-1", "fresh-2"),
        ))
    assert set(dispositions) == {Outcome.VALID, Outcome.DUPLICATE}
    assert len(app.preview(OWNER)) == 1
    with pilot.store.write() as (db, _):
        current = db.execute("SELECT subject,ref FROM applications").fetchone()
        assert current[0] == RECIPIENT.subject and current[1] != "old-request"
        assert tuple(db.execute(
            "SELECT subject,ref,state FROM archived_applications"
        ).fetchone()) == ("former-subject", "old-request", "closed")
        assert db.execute("SELECT count(*) FROM invites").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM members").fetchone()[0] == 0


def test_recovery_requires_fresh_proof_and_rechecks_current_state(pilot, clock):
    history(pilot.store)
    app = pilot.admission
    with pytest.raises(Closed):
        app.request_recovery(RECIPIENT, verified_at=clock.now - 900)
    ref = app.request_recovery(RECIPIENT, verified_at=clock.now)
    app.resolve_recovery(OWNER, ref)
    # Eligibility can change after the owner checked it.
    with pilot.store.write() as (db, _):
        db.execute(
            "INSERT INTO members VALUES (?,?,?,?)",
            ("former-subject", RECIPIENT.email, "existing-invite", "active"),
        )
    assert app.submit(RECIPIENT, RECIPIENT.email, "fresh").outcome == Outcome.HOLD
    assert app.preview(OWNER) == []
    with pilot.store.write() as (db, _):
        assert db.execute("SELECT subject FROM applications").fetchone()[0] == "former-subject"
        assert db.execute("SELECT count(*) FROM archived_applications").fetchone()[0] == 0


def test_open_application_and_expired_reproof_cannot_be_reconciled(pilot, clock):
    history(pilot.store, state="pending")
    app = pilot.admission
    ref = app.request_recovery(RECIPIENT, verified_at=clock.now)
    with pytest.raises(Closed):
        app.resolve_recovery(OWNER, ref)
    with pilot.store.write() as (db, _):
        db.execute("UPDATE applications SET state='closed' WHERE ref='old-request'")
    next_ref = app.request_recovery(RECIPIENT, verified_at=clock.now)
    assert next_ref != ref
    with pytest.raises(Closed):
        app.resolve_recovery(OWNER, ref)
    clock.now += 900
    with pytest.raises(Closed):
        app.resolve_recovery(OWNER, next_ref)


def test_archiving_a_conflict_preserves_original_retention_age(pilot, clock):
    history(pilot.store)
    with pilot.store.write() as (db, _):
        db.execute("UPDATE applications SET updated=?", (clock.now - 31 * DAY,))
    app = pilot.admission
    ref = app.request_recovery(RECIPIENT, verified_at=clock.now)
    app.resolve_recovery(OWNER, ref)
    assert app.submit(RECIPIENT, RECIPIENT.email, "fresh").outcome == Outcome.VALID
    pilot.maintain()
    with pilot.store.write() as (db, _):
        assert db.execute("SELECT count(*) FROM archived_applications").fetchone()[0] == 0
    assert len(app.preview(OWNER)) == 1
