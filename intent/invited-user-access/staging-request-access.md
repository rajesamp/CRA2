# Staging Request access

Scope: add **Request access** to the sign-in template and rehearse the full
invitation flow with synthetic accounts. The live workspace stays owner-only;
real invites and independent labeling remain on hold.

This slice implements the owner-only rehearsal in the
[staging plan](cloud-run-staging-plan.md) using the
[accepted invitation spec](spec.md). It is not public registration: only the
rehearsal app exposes the page. Behind IAP, visitors see how to sign in; only a
bound, enrolled staging owner can submit a request. The form uses a fixed test
recipient and accepts no email or free text. Opening the page never creates a
record.

1. Add the CRA-branded sign-in and request views in the rehearsal target, not
   the default identity image or production intro. Reuse the existing protected
   case creation route and current Google sign-in.
2. Exercise the link, identity binding, request, approval, simulated delivery,
   single-use redemption, access and revocation in Chrome on Python 3.13 with
   signed fixtures and a loopback Firestore emulator. Verify that anonymous,
   unbound and cross-origin requests cannot write and the default app has no
   request page.
3. Run the invitation suite, including restart/expiry, and record the results.
   No real deliveries, role grants, or changes to production are part of this
   rehearsal. Hosted staging still follows the identity and isolation gates in
   the staging plan.

## Local verification · 2026-11-30

- Python 3.13.15: 103 invitation tests passed, none skipped. The suite ran
  with Chrome and the loopback Firestore emulator. The provider and IAP
  assertions were signed fixtures; Google, real delivery and cloud IAM were
  not contacted by the rehearsal.
- In Chrome, the staging link opened the request page before Google
  verification without offering a submission. The verified owner started a
  case, approved it with zero deliveries, explicitly sent one synthetic invite,
  saw a different applicant rejected, redeemed as the test recipient, and saw
  access denied again after revocation.
- API checks verified an unauthenticated, changed-identity, or cross-origin
  attempt could not create a case. Opening the form alone did not create one.
  Existing tests covered restart persistence, exact 600-second expiry,
  duplicate send and single-use redemption.
- All 20 public intro tests passed on Python 3.13, including 404 responses to
  GET and POST on `/request-access`. Neither the public intro nor the live
  workspace was changed or redeployed.
