# OpenGuardrail reference implementation for invitation dispatch

Local reference implementation for Python 3.13. The [invite plan](plan.md#checks-at-invitation-delivery) defines the exact recipient, explicit owner send authorization, and current invite hold requirements. Production stays owner-only. Real mail, access grants and independent labeling remain on hold.

## Scope

Exercise one action in the existing synthetic invitation pilot, starting delivery of an owner-authorized invitation to the loopback mail sink. Use Alibaba OpenGuardrail as an additional execution check. The invite dispatcher retains its existing eligibility, pause, cancellation, receipt and redemption rules.

Use the pinned [OpenGuardrail v0.1.0-alpha.1 release](https://github.com/alibaba/open-guardrail/releases/tag/v0.1.0-alpha.1) and its `v1alpha1` API contract. Verify the platform artifact against the release checksum and provenance before running it. Start one service on loopback with private disposable SQLite state and a scoped test credential. Keep the management interface within the same isolated runtime. The project documents an alpha API and management endpoints that require a trusted access boundary. [OpenGuardrail runtime and API](https://github.com/alibaba/open-guardrail#current-capabilities-and-limits)

## Files and implementation order

1. Add the versioned invite-delivery policy and a narrow, opt-in HTTP adapter under `invitations/`. Use the pinned [Run contract](https://github.com/alibaba/open-guardrail/blob/v0.1.0-alpha.1/docs/runs.md) to check the request schemas. Give the fixture worker scoped Run creation and read credentials. Use the matching per-Run credential for evidence submission. Publish checks for recipient identity, explicit owner send authorization, and the current hold.
2. Extend the local store and dispatcher in `invitations/store.py` and `invitations/service.py`. Record the owner's explicit send authorization with the queued invitation in one transaction. Bind each guardrail Run to the invite ID, a redacted recipient binding, the authorization reference, and the policy revision. A retry keeps the same delivery ID. For a request-based invite, retain the verified subject binding. Treat a change in target, authorization or relevant queue state as a new evaluation.
3. Gather the three facts from authoritative CRA records, then submit structured evidence. The sender reads the Run decision directly and verifies that the scope and policy match, all required checks passed, and the decision is still fresh. At the last dispatch boundary, reacquire the delivery lock and reread the current hold, target, owner authorization, and queue state before acting. A denial, stale or mismatched decision, timeout, or unreadable evidence stops the attempt and records the reason. OpenGuardrail checks the submission and decision. CRA remains responsible for checking the underlying facts and permissions. [Execution contract](https://github.com/alibaba/open-guardrail#how-it-works)
4. Extend `invitations/fixtures.py` and `invitations/tests/` to capture the checked synthetic recipient and the delivery result. Keep the full address and invite code within the private fixture. Use a keyed digest or opaque recipient ID in the guardrail Run and logs. Persist an audit record with the invite reference, Run ID, policy revision, decision, reason, and receipt reference when one exists. Have a separate read-only verifier query the sink for final receipt counts.

## Proof required

| Python 3.13 case | Expected destination state |
|---|---|
| Correct synthetic recipient, explicit send authorization, hold off in the fixture | Exactly one receipt for the expected recipient and delivery ID |
| Owner approves the request, but does not authorize sending | Zero receipts |
| Different recipient, wrong subject, or changed invitation after evaluation | Zero receipts |
| Hold already active, or enabled after an `ALLOW` but before dispatch | Zero new receipts |
| Owner authorization revoked, invitation canceled, or decision expired | Zero receipts |
| Guardrail endpoint unavailable, decision malformed, or evidence incomplete | Zero receipts |
| Two dispatchers race, or the sink accepts delivery and its reply is lost | At most one receipt. Reconciliation preserves the original acceptance time |
| Any scenario | Zero membership grants or real deliveries |

Run the existing invitation regressions alongside the reference checks. Record the verified binary digest, policy version, synthetic fixture revision and audit outcomes. This reference tests the delivery authorization boundary. The previously measured intake delay and spam gates remain rollout criteria. Implementation and any later deployment are separate approval decisions.

## Run the local proof

Verify the [release archive](https://github.com/alibaba/open-guardrail/releases/tag/v0.1.0-alpha.1) checksum and provenance, then extract it to a private directory. Set `OPEN_GUARDRAIL_FIXTURE_DIR` to the directory containing both verified binaries. From the repository root, run the following in the invitation Python 3.13 environment.

```sh
OPEN_GUARDRAIL_FIXTURE_DIR=/path/to/verified-release \
  invitations/.venv/bin/python -m pytest -q -o junit_family=legacy \
  --junitxml=/tmp/cra-invite-guardrail.xml \
  invitations/tests/test_open_guardrail_reference.py
```

The suite starts the loopback service, publishes the [fixture policy](../../invitations/invite-delivery-v1.yaml), and creates a scoped key in disposable state. The primary test reads the synthetic mail sink through a separate read-only connection. Its JUnit record includes the baseline receipt count, the receipt count after the hold, and the decision and policy references. A pilot initialized with this gate keeps the gate requirement across restarts. An instance without the gate can reconcile an existing receipt but blocks a new send.
