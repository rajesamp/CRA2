# Owner-only dry runs on GitHub pull requests

**Owner-approved pilot plan · November 29, 2026.** Starting point is the merge of CRA2 PR #47 at `e8a795d`. The offline citation milestone for `rajesamp/CRA2` merged in PR #48. The owner-chat integration is available for local verification.

## What the owner should see

The owner enters “Dry run PR #123” in the protected chat, or pastes its canonical GitHub PR URL. CRA2 identifies the reviewed commit, explains each supported timing change, and links to the exact edited line. When historical evidence supports the same failure mechanism, the answer includes a second link to the incident in the versioned CRA2 dataset.

For example, if a PR changes a verified checkout authorization call from `timeout_ms=400_000` to `timeout_ms=40`, the reply should read “The payment deadline drops from 400 seconds to 40 milliseconds, a 99.99% reduction. Checkout could stop waiting while the gateway is still authorizing a charge.” Beside it, show the changed line and the synthetic CX-101 record. That incident recorded a **4 s to 400 ms** cut. Production latency and the outcome of deploying the PR remain unknown. [CX-101 in the released dataset](https://github.com/rajesamp/CRA2/blob/591815c0db63996d4ba135cea0cf37a65629e6bf/data/incidents.json#L2)

For an identical reduction in a cache TTL, link the expiry assignment or argument and flag possible cache misses and backing-service load. Show “No matching incident in this pilot.” If both changes appear in one PR, give each its own finding and evidence.

## Implementation sequence

1. **Prove the citation before writing the chat integration.** Start with one allowlisted repository and one same-repository PR. Resolve the server-configured repository and PR number through GitHub. Record repository ID, base SHA, head SHA, and merge-base SHA. Obtain the complete changed-file list and compare the merge base to the head, matching GitHub’s three-dot view. Verify the path, file type, blob identity and relevant hunk text against immutable source on both sides. Track old and new line numbers independently. An addition can prove a new value even when there is no old value to compare. [GitHub PR files](https://docs.github.com/en/rest/pulls/pulls#list-pull-requests-files) · [PR comparison semantics](https://docs.github.com/en/pull-requests/reference/branches#three-dot-and-two-dot-git-diff-comparisons)
2. **Prove what changed.** Refactor the fixture-specific reader in `week2/dry_run.py` so the existing chat fixture and the new PR reader can supply source to the same analyzer. For the pilot, register two explicit Python call signatures, their units and their service ownership in trusted CRA2 configuration. Parse both versions as data. Pair the same unambiguous call across revisions and require the edited hunk to intersect the value-bearing argument. For a multiline call, link the changed argument line. Render the head permalink as `blob/<full-head-sha>/<path>#L<line>` and offer the merge-base line for the previous value. An unchanged nearby call, an unexplained variable or a prose mention cannot establish a timing change. [Current analyzer](https://github.com/rajesamp/CRA2/blob/591815c0db63996d4ba135cea0cf37a65629e6bf/week2/dry_run.py#L39) · [GitHub permanent links](https://docs.github.com/en/repositories/working-with-files/using-files/getting-permanent-links-to-files)
3. **Attach the incident to the individual finding.** Normalize old and new durations, then match service, operation, setting and direction against the released CRA2 dataset. A shorter checkout payment authorization deadline can qualify for CX-101. A TTL change, a longer deadline, a new call with no prior value, or a missing or conflicting incident row cannot. Link the verified incident row (or a stable record view) at the dataset revision. Keep measured code facts, recorded incident facts and predicted impact distinguishable in the reply.
4. **Connect owner-only chat.** Validate the server-verified IAP owner and run the input guard before any repository access. Resolve the PR number or validated URL against the configured repository using a fixed GitHub API origin. For private access, use a selected-repository GitHub App installation with read-only Pull requests and Contents permissions. Keep credentials server-side. Treat PR titles, comments, paths and code as untrusted data. Apply the existing NeMo context and output checks to selected evidence. Use static parsing only. Limit durable telemetry to outcome/counts and authorized revision identifiers. Keep private snippets and raw diffs out of logs, trace exports, memory and the incident dataset. Reviews are displayed inside CRA2. [Current owner and guardrail routing](https://github.com/rajesamp/CRA2/blob/591815c0db63996d4ba135cea0cf37a65629e6bf/week2/workflow.py#L220) · [GitHub content reads at a revision](https://docs.github.com/en/rest/repos/contents#get-repository-content)
5. **Handle incomplete evidence explicitly.** Recheck the PR’s base and head after collecting evidence. If either moves, discard the mixed snapshot and retry once. A second change returns “PR changed during review.” Mark unsupported paths and show the reviewed file count against the PR total. Proposed starter limits are 25 changed files, 256 KiB per source file, 2 MiB total source and a 10-second fetch budget. Report incomplete coverage for truncated diffs, excess limits, unavailable source, forks, binary files, symlinks, and unsupported renames or deletions. Withhold findings that lack verified source. A timeout, denied repository, or rate limit yields an unavailable review. Each review stays bound to the displayed commit.

## Acceptance on Python 3.13

| Case | Required observation |
| --- | --- |
| Historical PR #47 | GitHub lists the fixture as added. The head contains the 400,000 ms defaults at lines 5 and 9. No before/after reduction and no incident citation. [Actual payment line](https://github.com/rajesamp/CRA2/blob/591815c0db63996d4ba135cea0cf37a65629e6bf/week2/fixtures/checkout_calls.py#L5) · [Actual cache line](https://github.com/rajesamp/CRA2/blob/591815c0db63996d4ba135cea0cf37a65629e6bf/week2/fixtures/checkout_calls.py#L9) |
| Payment and cache reductions, separately and together | Every displayed head link resolves to the exact edited line and value. Every prior value resolves to the merge base. Only the payment finding cites CX-101. Opening the incident link shows the historical values. |
| Shifted lines, multiline argument, unchanged context, variable or two plausible callers | Resolve the changed token after line shifts. If ownership, value or pairing is ambiguous, identify the missing evidence and withhold the incident. |
| Changed head, mismatched hunk, incomplete pagination or budget exhaustion | Never combine revisions or describe a partial review as complete. A tampered hunk cannot produce a verified citation. |
| Anonymous or non-owner request, unapproved repository, or flagged selected evidence | An unauthorized request makes zero repository calls. Flagged content is withheld and the session guardrail view records the outcome. |

Run these as deterministic tests using recorded GitHub responses alongside the existing Week 2–4 checks. Then run the same cases through signed local chat. Before enabling the feature on Cloud Run, have the owner open the links from a review of one approved real PR containing a supported change and compare each citation to GitHub. Pass requires correct links for every supported finding and zero CX-101 citations on the negative controls. These checks use public development controls. Independent labeling and user invitations remain on hold.

## First milestone and open decision

The first deliverable is a Python 3.13 test that replays #47 and two paired payment/cache edits, and produces a receipt with the PR, immutable revisions, changed line, old/new values, coverage and incident ID when supported. The verified GitHub path is the preferred input for this pilot. An ordinary pasted hunk carries line positions, but its claimed PR identity cannot be checked from the hunk alone.

The initial repository assumption is `rajesamp/CRA2`. Before connecting another repository, the owner names it and confirms the service and call signatures whose semantics CRA2 may use. Planning does not grant repository access or authorize a rollout.

## Reproduce the offline citation tests

From the repository root, use the Week 2 Python 3.13 environment and Git.

```sh
week2/.venv/bin/python -m pytest -q week2/tests/test_pr_citations.py
week2/.venv/bin/python -m evaluation.probe_pr_citations --out /tmp/cra2-pr-citations.json
```

The [#47 recording](../../evaluation/fixtures/pr47-checkout.json) contains the observed PR revisions, nine-file inventory and the registered checkout file. Its source and hunk were reconstructed from the pinned Git objects. The remaining eight paths appear in the coverage report. The cut cases use disposable local commits built from that source. Their revision, path and line resolve inside those Git repositories. Only published revisions receive GitHub URLs.

The tests resolve both sides of each cut independently with Git, check the cited incident row against the pinned dataset, and compare a fresh run to the [retained receipt](offline-citations.json). This replay runs entirely offline.

## Verify the signed owner chat locally

Use the Week 2 environment on Python 3.13, the synthetic index, Node, Playwright and Chrome.
From a checkout with PR #47 in its Git history, run the following after setting the
`CRA2_PLAYWRIGHT_MODULE` path if needed.

```sh
week2/.venv/bin/python -m evaluation.probe_pr_chat_browser --live-pr47
```

With the flag, a local signed owner submits #47’s canonical URL and CRA2 reads public GitHub.
The browser check compares both rendered links to the pinned source, verifies the two additions
and expects zero incident citations. Without the flag, the same check uses the recorded API.

The second submission always uses a simulated GitHub API backed by unpublished local Git
commits. The browser check compares all four rendered before-and-after links with those
commits and reads CX-101 from the published dataset revision. Only the payment section may
cite it. The synthetic links are inspected locally. Neither a remote positive-control PR
nor a deployment is part of this check. Anonymous and uninvited HTTP requests must return
401 and 403 before the repository reader is called.

[Signed local browser results](signed-chat-citations.json)
