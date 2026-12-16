"""Loopback-only client for the pinned OpenGuardrail invitation fixture."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
import secrets
import time

import httpx


SCENE = "invite-delivery"
POLICY = Path(__file__).with_name("invite-delivery-v1.yaml")
RUNS = "/runtime/v1alpha1/runs"


@dataclass(frozen=True)
class DispatchSnapshot:
    invite_id: str
    recipient_binding: str
    authorization_ref: str
    envelope_binding: str
    recipient_matches: bool
    owner_authorized: bool
    hold_clear: bool
    hold_generation: int

    def change_set(self):
        return {
            "action": "synthetic_invite_send",
            "inviteId": self.invite_id,
            "recipientBinding": self.recipient_binding,
            "authorizationRef": self.authorization_ref,
            "envelopeBinding": self.envelope_binding,
            "holdGeneration": self.hold_generation,
        }


@dataclass(frozen=True)
class GuardrailDecision:
    allowed: bool
    run_id: str
    revision: str
    expires_at: int
    snapshot: DispatchSnapshot


class GuardrailUnavailable(Exception):
    """No usable guardrail decision returned."""


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise ValueError("Invalid identifier")
    return value


class OpenGuardrail:
    def __init__(self, origin, key, *, revision, digest, clock=time.time):
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", origin):
            raise ValueError("Use a private IPv4 loopback OpenGuardrail origin")
        self.origin = origin
        self._key = key
        self.revision = _identifier(revision)
        if not isinstance(digest, str) or not digest:
            raise ValueError("Use a published policy digest")
        self.digest = digest
        self.now = clock

    def assess(self, snapshot):
        run_id = None
        try:
            with httpx.Client(base_url=self.origin, timeout=2, trust_env=False) as client:
                response = self._request(
                    client, "POST", RUNS,
                    body={"sceneKey": SCENE, "changeSet": snapshot.change_set()},
                )
                run_id = _identifier(response["run"]["id"])
                self._check_scope(response["run"], snapshot)
                route = f"{RUNS}/{run_id}"
                policy = self._request(client, "GET", route + "/policy-revision")
                if (
                    policy["id"] != self.revision
                    or policy["digest"] != self.digest
                    or policy["status"] != "PUBLISHED"
                ):
                    raise ValueError("Unexpected policy revision")
                credential = response["submissionCredential"]
                if credential["runId"] != run_id or not credential["token"]:
                    raise ValueError("Unexpected submission credential")

                submission = self._submission(snapshot)
                receipt = self._request(
                    client, "POST", route + "/submissions",
                    token=credential["token"], body=submission,
                )
                final = self._request(client, "GET", route)
                self._check_scope(final, snapshot)
                submission_id = _identifier(final["finalSubmissionId"])
                stored = self._request(client, "GET", route + f"/submissions/{submission_id}")
                allowed = submission["verdict"] == "PASS"
                expires = final["decisionExpiresAt"]
                if (
                    final["id"] != run_id
                    or final["status"] != "FINISHED"
                    or final["latestSubmissionNo"] != 1
                    or final["result"] != submission["verdict"]
                    or final["decision"] != ("ALLOW" if allowed else "DENY")
                    or type(expires) is not int
                    or expires <= self.now()
                    or receipt["id"] != submission_id
                    or stored["id"] != submission_id
                    or stored["runId"] != run_id
                    or stored["submissionNo"] != 1
                    or stored["snapshot"] != submission
                ):
                    raise ValueError("Unexpected decision or evidence")
                return GuardrailDecision(allowed, run_id, self.revision, expires, snapshot)
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            # HTTP exception text can contain request details. Audit the safe reference only.
            raise GuardrailUnavailable(run_id) from None

    def _check_scope(self, run, snapshot):
        if (
            run["sceneKey"] != SCENE
            or run["policyRevisionId"] != self.revision
            or run["specDigest"] != self.digest
            or run["changeSet"] != snapshot.change_set()
        ):
            raise ValueError("Unexpected run scope")

    def _request(self, client, method, path, *, token=None, body=None):
        headers = {"Authorization": f"Bearer {self._key if token is None else token}"}
        if body is not None:
            headers["Idempotency-Key"] = secrets.token_hex(16)
        return client.request(method, path, headers=headers, json=body).raise_for_status().json()

    def _submission(self, snapshot):
        observed_at = datetime.fromtimestamp(self.now(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        checks = []
        for check, passed, query in (
            ("recipient", snapshot.recipient_matches, "Compared the current recipient binding"),
            ("owner-send", snapshot.owner_authorized, "Read the explicit send authorization"),
            ("hold", snapshot.hold_clear, "Read the current invitation hold"),
        ):
            verdict = "PASS" if passed else "BLOCKED"
            checks.append({
                "checkId": check,
                "verdict": verdict,
                "summary": verdict,
                "evidence": [{
                    "requirementId": "state",
                    "observedAt": observed_at,
                    "querySummary": query,
                    "resultSummary": verdict,
                }],
            })
        passed = all(check["verdict"] == "PASS" for check in checks)
        return {
            "baseSubmissionNo": 0,
            "finishRun": True,
            "verdict": "PASS" if passed else "BLOCKED",
            "summary": "Synthetic invitation delivery checks",
            "checks": checks,
        }
