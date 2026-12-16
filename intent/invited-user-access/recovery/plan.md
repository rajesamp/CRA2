# CRA Request access implementation plan

December 10 draft. The owner approved local implementation and testing on December 15. The starting revision is `798ffd8`. The verified synthetic pilot found that both policies missed the 60-second legitimate-request limit and the 25% spam limit.

## Approval scope

Approval covers an isolated local branch, plan and regression commits, implementation, and Python 3.13 synthetic verification. Production remains owner-only. Any push, PR, Cloud Run or IAP change, real email or access grant, or independent labeling requires separate authorization.

## Implementation order

1. Freeze the paired scoring fixtures and add the failing expiry and stale-identity regressions. Keep fixture intent labels and the checker outside the application’s write access.
2. Fix retry handling in admission and the request UI. Once a ban expires, replay of a previously blocked request tells the applicant to start a fresh submission. A replay creates no queue row or strike. A fresh verified submission is screened against current state and can create one pending request. Preserve idempotency for successful requests and test just before, exactly at, and just after expiry, including restart and parallel writers.
3. Add a separate recovery item when a freshly verified Google subject conflicts with a historical record. The signed owner can reconcile a terminal record only when the new proof still matches and no active or uncertain invite, membership, or ban exists. Archive the old request and preserve its original identity and evidence. A fresh eligible submission can enter the approval queue under the new subject. Prior data, codes, memberships and owner rights cannot transfer. Exercise wrong-account, stale proof, active access, concurrent resolution and non-owner attempts.
4. Test an account-bound one-use form confirmation and bounded submission rates in an isolated admission service. Keep objective abuse separate from normal retries, typos, and shared networks. Score paired, held-out synthetic cases, including spam that completes the same confirmation as legitimate users. If either policy still misses the limits, report public intake as unready.
5. Prove the local browser flow from Request access through signed synthetic Google verification, explicit submission, and owner review. Page loads and identity callbacks create no queue item. Anonymous and non-owner sessions cannot read or edit the queue. Owner approval sends no mail and grants no access. Compare the workspace click-to-sign-in path against the fixture with the new link.

## Verification

The planned changes are confined to the invitation admission, policy and storage modules, the test-only admission browser entry point, and the associated tests and local CI draft. Run the Python 3.13 invitation suite, landing and IAP checks, and offline Week 2–4 regressions. Use a separate checker to reconstruct queue outcomes from storage and test a known pass, an inflated result, and unavailable evidence. Require zero duplicate rows, mail jobs, or access grants, with evidence tied to the source revision.

All legitimate requests must reach the owner's approval queue within 60 simulated seconds of verified self-submission. No more than 25% of verified spam can reach it in the same window. Waiting for owner recovery counts toward elapsed time, and the recovery queue does not count as approval-ready. A local pass supports a separate release decision.
