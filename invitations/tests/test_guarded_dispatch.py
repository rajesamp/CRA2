"""The final hold check owns the delivery decision for the guarded fixture."""

from types import SimpleNamespace

from invitations.identity import OWNER, RECIPIENT
from invitations.service import Pilot


def test_allow_does_not_override_an_invite_hold(tmp_path, clock):
    class Gate:
        def assess(self, snapshot):
            assert snapshot.hold_clear
            assert snapshot.recipient_matches
            assert snapshot.owner_authorized
            # Model a hold change after the external gate has evaluated the request.
            pilot.hold(OWNER, True)
            return SimpleNamespace(allowed=True, run_id="run_test", revision="rev_test",
                                   expires_at=clock.now + 30, snapshot=snapshot)

        def now(self):
            return clock.now

    pilot = Pilot(tmp_path / "guarded", OWNER, clock=clock, guardrail=Gate())
    pilot.hold(OWNER, False)
    ref = pilot.send(OWNER, RECIPIENT.email)
    pilot.dispatch(ref)
    assert pilot.local.receipt(ref) is None
    with pilot.store.write() as (db, _):
        row = db.execute(
            "SELECT decision,outcome,reason FROM dispatch_guardrail_audit WHERE invite_id=?", (ref,)
        ).fetchone()
        assert tuple(row) == ("ALLOW", "blocked", "hold_enabled")
