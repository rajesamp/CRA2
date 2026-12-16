"""Verified interest, owner review and moderation."""

import secrets

from .policy import WEEK, WINDOW, Decision, Evidence, Outcome, address, classify
from .store import budget, event

RECOVERY_PROOF_SECONDS = 300
CONFIRMATION_SECONDS = 120


class Closed(ValueError):
    pass


class Busy(ValueError):
    pass


def require_owner(actor, owner):
    if actor != owner:
        raise PermissionError("Owner session required")


def is_banned(db, actor, email, now):
    return bool(
        db.execute(
            "SELECT 1 FROM bans WHERE (subject=? OR email=?) AND until>?", (actor, email, now)
        ).fetchone()
    )


def matches_history(recovery, application):
    return application is not None and (
        recovery["old_ref"], recovery["old_subject"], recovery["old_state"], recovery["old_updated"]
    ) == (application["ref"], application["subject"], application["state"], application["updated"])


def can_reconcile(db, recovery, application, now):
    terminal = application is not None and (
        application["state"] == "closed"
        or (application["state"] == "denied" and now >= application["updated"] + WEEK)
    )
    if not terminal or not matches_history(recovery, application):
        return False
    email = recovery["email"]
    subjects = (recovery["subject"], recovery["old_subject"])
    if db.execute(
        "SELECT 1 FROM bans WHERE (email=? OR subject IN (?,?)) AND until>?",
        (email, *subjects, now),
    ).fetchone():
        return False
    if db.execute(
        """SELECT 1 FROM invites WHERE (email=? OR subject IN (?,?)) AND
           (state IN ('queued','unknown','redeemed')
            OR (state='sent' AND (expires IS NULL OR expires>?)))""",
        (email, *subjects, now),
    ).fetchone():
        return False
    if db.execute(
        "SELECT 1 FROM members WHERE (email=? OR subject IN (?,?)) AND state!='revoked'",
        (email, *subjects),
    ).fetchone():
        return False
    return db.execute(
        """SELECT 1 FROM removals AS r LEFT JOIN members AS m ON m.subject=r.subject
           LEFT JOIN invites AS i ON i.id=r.invite
           WHERE r.subject IN (?,?) OR m.email=? OR i.email=?""",
        (*subjects, email, email),
    ).fetchone() is None


def blockout(db, subject, email, now):
    db.execute("INSERT OR REPLACE INTO bans VALUES(?,?,?,0)", (subject, email, now + WEEK))
    db.execute(
        "UPDATE applications SET state='closed',updated=? WHERE subject=? AND state IN ('pending','approved','held')",
        (now, subject),
    )
    db.execute(
        """UPDATE invites SET state='revoked',payload=NULL WHERE (subject=? OR email=?)
                  AND state IN ('queued','sent','unknown')""",
        (subject, email),
    )
    pending = db.execute(
        "SELECT invite FROM members WHERE subject=? AND state='provisioning'", (subject,)
    ).fetchone()
    if pending:
        db.execute("UPDATE members SET state='revoked' WHERE subject=?", (subject,))
        db.execute("UPDATE invites SET state='revoked' WHERE id=?", (pending["invite"],))
        db.execute("INSERT OR REPLACE INTO removals VALUES(?,?)", (subject, pending["invite"]))
    event(db, now, email, "ban", "three_distinct_windows", source="moderation")


def abuse(db, store, actor, typed, now):
    """Anchor nonoverlapping windows on verified post-warning activity."""
    row = db.execute("SELECT * FROM warnings WHERE subject=?", (actor.subject,)).fetchone()
    if row is None:
        db.execute("INSERT INTO warnings VALUES(?,NULL,0,?)", (actor.subject, now))
        return False
    if row["start"] is None or now >= row["start"] + WINDOW:
        db.execute("DELETE FROM targets WHERE subject=?", (actor.subject,))
        db.execute(
            "UPDATE warnings SET start=?,struck=0,updated=? WHERE subject=?", (now, now, actor.subject)
        )
    elif row["struck"]:
        return True
    db.execute("INSERT OR IGNORE INTO targets VALUES(?,?)", (actor.subject, store.fingerprint(typed)))
    count = db.execute("SELECT count(*) FROM targets WHERE subject=?", (actor.subject,)).fetchone()[0]
    if count < 3:
        return False
    db.execute("UPDATE warnings SET struck=1 WHERE subject=?", (actor.subject,))
    db.execute("INSERT INTO strikes VALUES(?,?)", (actor.subject, now))
    recent = db.execute(
        "SELECT count(*) FROM strikes WHERE subject=? AND at>?", (actor.subject, now - WEEK)
    ).fetchone()[0]
    if recent >= 3:
        blockout(db, actor.subject, actor.email, now)
    return True


class Admission:
    def __init__(self, store, owner):
        self.store = store
        self.owner = owner

    def issue_confirmation(self, actor, session):
        with self.store.write() as (db, now):
            if db.execute("SELECT held FROM settings").fetchone()[0]:
                raise Closed("Intake is paused")
            if not budget(db, actor.subject, "intake_confirmation", now, 12, WINDOW):
                raise Busy("Try again later")
            ref = secrets.token_urlsafe(24)
            db.execute(
                "INSERT INTO intake_confirmations VALUES (?,?,?,?,?)",
                (self.store.fingerprint(ref), actor.subject, actor.email,
                 self.store.fingerprint(session), now + CONFIRMATION_SECONDS),
            )
            return ref

    def submit(self, actor, typed, submission, *, confirmation_session=None):
        typed = address(typed)
        if not isinstance(submission, str) or not 0 < len(submission) <= 100:
            raise ValueError("Invalid request reference")
        with self.store.write() as (db, now):
            if db.execute("SELECT held FROM settings").fetchone()[0]:
                raise Closed("Intake is paused")
            if confirmation_session is not None:
                submission = self.store.fingerprint(submission)
                if not db.execute(
                    """SELECT 1 FROM intake_confirmations WHERE ref=? AND subject=? AND email=?
                       AND session=? AND expires>?""",
                    (submission, actor.subject, actor.email,
                     self.store.fingerprint(confirmation_session), now),
                ).fetchone():
                    raise Closed("Start a fresh request")
            if not budget(db, actor.subject, "intake", now, 150, WINDOW):
                return Decision(Outcome.HOLD, "intake_limit")
            seen = db.execute(
                "SELECT outcome,reason FROM seen WHERE subject=? AND id=?", (actor.subject, submission)
            ).fetchone()
            banned = is_banned(db, actor.subject, actor.email, now)
            if seen and banned:
                return Decision(Outcome.SPAM, "active_ban")
            if seen:
                if seen["reason"] == "active_ban":
                    return Decision(Outcome.RESUBMIT, "ban_expired")
                return Decision(Outcome(seen[0]), seen[1])
            app = db.execute("SELECT * FROM applications WHERE email=?", (actor.email,)).fetchone()
            member = db.execute(
                "SELECT * FROM members WHERE (email=? OR subject=?) AND state!='revoked'",
                (actor.email, actor.subject),
            ).fetchone()
            invite = db.execute(
                """SELECT * FROM invites WHERE email=? AND (state IN ('queued','unknown')
                                OR (state='sent' AND expires>?))""",
                (actor.email, now),
            ).fetchone()
            matches = typed == actor.email
            recovery = None
            if matches and app and app["subject"] != actor.subject:
                authorized = db.execute(
                    """SELECT * FROM identity_recoveries WHERE email=? AND subject=?
                       AND state='authorized' AND expires>?""",
                    (actor.email, actor.subject, now),
                ).fetchone()
                if authorized and can_reconcile(db, authorized, app, now):
                    recovery = authorized
            reliable = not (
                (app and app["subject"] != actor.subject and recovery is None)
                or (invite and invite["subject"] and invite["subject"] != actor.subject)
                or (member and (member["subject"] != actor.subject or member["email"] != actor.email))
            )
            duplicate = bool(
                actor == self.owner
                or invite
                or member
                or (
                    app
                    and (
                        app["state"] in {"pending", "approved"}
                        or (app["state"] == "denied" and app["updated"] + WEEK > now)
                    )
                )
            )
            qualified = bool(
                not banned and reliable and not matches and abuse(db, self.store, actor, typed, now)
            )
            # Honor an already-qualified window when the same verified actor
            # submits their own address. This check cannot add a strike or ban.
            active_abuse_window = bool(
                matches and reliable and not banned and not duplicate
                and db.execute(
                    """SELECT 1 FROM warnings WHERE subject=? AND struck=1
                       AND start>? AND start<=?""",
                    (actor.subject, now - WINDOW, now),
                ).fetchone()
            )
            decision = classify(Evidence(
                banned, matches, qualified, duplicate, reliable,
                active_abuse_window=active_abuse_window,
            ))
            ref = app["ref"] if app else ""
            if decision.outcome == Outcome.VALID:
                if (
                    db.execute("SELECT count(*) FROM applications WHERE state='pending'").fetchone()[0]
                    >= 1500
                ):
                    raise Busy("Intake queue full")
                if recovery is not None:
                    db.execute(
                        """INSERT INTO archived_applications (ref,email,subject,state,updated,archived)
                           SELECT ref,email,subject,state,updated,? FROM applications WHERE ref=?""",
                        (now, recovery["old_ref"]),
                    )
                    db.execute("DELETE FROM applications WHERE ref=?", (recovery["old_ref"],))
                    db.execute("UPDATE identity_recoveries SET state='consumed' WHERE ref=?", (recovery["ref"],))
                    event(db, now, actor.email, "recovery_consumed", "verified_self",
                          source="identity_recovery", ref=recovery["ref"])
                ref = secrets.token_urlsafe(16)
                db.execute(
                    "INSERT OR REPLACE INTO applications VALUES(?,?,'pending',?,?)",
                    (actor.email, actor.subject, now, ref),
                )
            db.execute(
                "INSERT INTO seen VALUES(?,?,?,?,?)",
                (actor.subject, submission, now, decision.outcome, decision.reason),
            )
            event(db, now, actor.email, decision.outcome, decision.reason, ref=ref)
            return decision

    def request_recovery(self, actor, *, verified_at):
        """Open one private review item for a freshly verified applicant."""
        with self.store.write() as (db, now):
            if (
                type(verified_at) not in (int, float)
                or not 0 <= now - verified_at < RECOVERY_PROOF_SECONDS
            ):
                raise Closed("Verify your account again")
            if db.execute("SELECT held FROM settings").fetchone()[0]:
                raise Closed("Intake is paused")
            if actor.email == self.owner.email or actor.subject == self.owner.subject:
                return None
            app = db.execute("SELECT * FROM applications WHERE email=?", (actor.email,)).fetchone()
            if not app or app["subject"] in {actor.subject, self.owner.subject}:
                return None
            existing = db.execute(
                "SELECT * FROM identity_recoveries WHERE email=? AND subject=?",
                (actor.email, actor.subject),
            ).fetchone()
            if existing and existing["expires"] > now and matches_history(existing, app):
                return existing["ref"]
            if not budget(db, actor.subject, "identity_recovery", now, 3, WINDOW):
                raise Busy("Try again later")
            ref = secrets.token_urlsafe(16)
            db.execute(
                """INSERT OR REPLACE INTO identity_recoveries VALUES (?,?,?,?,?,?,?,?,'requested')""",
                (ref, actor.email, actor.subject, app["ref"], app["subject"], app["state"],
                 app["updated"], verified_at + RECOVERY_PROOF_SECONDS),
            )
            event(db, now, actor.email, "recovery_requested", "fresh_identity",
                  source="identity_recovery", ref=ref)
            return ref

    def recoveries(self, actor):
        require_owner(actor, self.owner)
        with self.store.write() as (db, now):
            return [dict(r) for r in db.execute(
                """SELECT ref,email,old_state,expires FROM identity_recoveries
                   WHERE state='requested' AND expires>? ORDER BY expires,ref""", (now,)
            )]

    def resolve_recovery(self, actor, ref):
        require_owner(actor, self.owner)
        with self.store.write() as (db, now):
            if db.execute("SELECT held FROM settings").fetchone()[0]:
                raise Closed("Intake is paused")
            recovery = db.execute(
                "SELECT * FROM identity_recoveries WHERE ref=? AND expires>?", (ref, now)
            ).fetchone()
            if recovery is None or recovery["state"] not in {"requested", "authorized"}:
                raise Closed("Refresh the recovery list")
            app = db.execute(
                "SELECT * FROM applications WHERE email=?", (recovery["email"],)
            ).fetchone()
            if not can_reconcile(db, recovery, app, now):
                raise Closed("Recovery is unavailable for this record")
            if recovery["state"] == "requested":
                db.execute("UPDATE identity_recoveries SET state='authorized' WHERE ref=?", (ref,))
                event(db, now, recovery["email"], "recovery_authorized", "owner_reconciled",
                      source="identity_recovery", ref=ref)

    def preview(self, actor):
        require_owner(actor, self.owner)
        with self.store.write() as (db, _):
            return [
                dict(r)
                for r in db.execute("""SELECT email,state,updated,ref FROM applications
                   WHERE state IN ('pending','approved') ORDER BY updated,ref""")
            ]

    def denied(self, actor):
        require_owner(actor, self.owner)
        with self.store.write() as (db, _):
            return [
                dict(r)
                for r in db.execute(
                    "SELECT email,ref FROM applications WHERE state='denied' ORDER BY updated"
                )
            ]

    def decide(self, actor, ref, action):
        require_owner(actor, self.owner)
        states = {
            "approve": ("pending", "approved"),
            "deny": ("pending", "denied"),
            "reopen": ("denied", "pending"),
        }
        before, after = states[action]
        with self.store.write() as (db, now):
            row = db.execute("SELECT * FROM applications WHERE ref=?", (ref,)).fetchone()
            if not row or row["state"] not in {before, after}:
                raise Closed("Refresh the request")
            if row["state"] == after:
                return
            if is_banned(db, row["subject"], row["email"], now):
                raise Closed("Request is unavailable")
            new_ref = secrets.token_urlsafe(16) if action == "reopen" else ref
            db.execute(
                "UPDATE applications SET state=?,updated=?,ref=? WHERE ref=?",
                (after, now, new_ref, ref),
            )
            event(db, now, row["email"], after, "owner_" + action, ref=ref)

    def appeal(self, actor):
        with self.store.write() as (db, now):
            changed = db.execute(
                "UPDATE bans SET appealed=1 WHERE subject=? AND until>? AND appealed=0",
                (actor.subject, now),
            ).rowcount
            if changed:
                event(db, now, actor.email, "appeal", "owner_review", source="moderation")

    def appeals(self, actor):
        require_owner(actor, self.owner)
        with self.store.write() as (db, now):
            return [
                dict(r)
                for r in db.execute(
                    "SELECT subject,email,until,appealed FROM bans WHERE until>?", (now,)
                )
            ]

    def lift(self, actor, subject):
        require_owner(actor, self.owner)
        with self.store.write() as (db, now):
            row = db.execute("SELECT email FROM bans WHERE subject=?", (subject,)).fetchone()
            if row:
                for table in ("bans", "strikes", "warnings", "targets"):
                    db.execute(f"DELETE FROM {table} WHERE subject=?", (subject,))
                event(db, now, row["email"], "lift", "owner_correction", source="moderation")
