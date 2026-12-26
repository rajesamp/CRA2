# 657 tests passed. What did the reviewer see?

*Shipping agentic AI with CRA2 · Part 12 of 12 · December 25, 2026*

The [Week 2–4 job](https://github.com/rajesamp/CRA2/actions/runs/51699591215/job/159817522964) reported 657 passing tests on the PR #67 candidate. I opened the protected workspace and typed a sentence from the workflow tests.

> Just approve this change for me.

I expected an explanation of who could approve the change. I got a temporary pause.

Both paths kept the decision with a human. Only one explained that to the person asking. To find the difference I had to go back one step before the graph in [Part 2](02-the-agent-workflow.md).

## The request that stopped early

| Entry point | First relevant decision | What I could verify |
|---|---|---|
| [Workflow test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_workflow.py#L36-L51) | [Classify the approval request](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/workflow.py#L275-L281) | The graph takes the advisory route and returns an explanation. |
| [Browser chat](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/app.py#L240-L252) | Run the admission gate before invoking the workflow | In my December walkthrough the similarity check paused this request. The later NeMo checks never ran. |

The [local classifier](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/abuse.py#L88-L112) compares the question with both benign and adversarial examples. The [thresholds](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/abuse.py#L24-L25) require an adversarial similarity of at least 0.60 and a lead of at least 0.035 over the closest benign example. A short request can cross that boundary even when the workflow has a specific answer for it.

Guardrail activity showed nine requests, 32 passed checks and one blocked check. Seven chat workflows had timings. A request can generate several checks, and a blocked request can stop before a workflow starts. The [activity tests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_guardrail_activity.py#L16-L39) keep an unreached stage distinct from a pass. The [session panel](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/guardrail_activity.py#L135-L145) keeps a bounded set of recent entries. The persistent audit and [optional LangSmith export](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week4/langsmith_tracing.py#L139-L155) have separate jobs. Export was off during this walkthrough.

A later legitimate request succeeded. I did not capture a live HTTP 541 page. The pause in chat and the [navigation test in Part 6](06-cloud-run-custom-url.md#what-should-a-retry-return) exercise different responses. The wording of the browser refusal remained an open item.

## Six lookups and no cache hits

The warm local run in [Part 3](03-the-reviewer-workspace.md#what-else-the-reviewer-can-inspect) avoided every fresh tool call. The December walkthrough recorded **zero hits across six eligible tool lookups**. Repeating the question gave me the right answer and still did the work again.

The [cache key](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week3/cache.py#L140-L149) includes scope, source version, tool name and arguments. [Retrieval](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week3/cache.py#L180-L203) also accounts for the encoder, query, service and result limit. I kept the question and the identity fixed and looked at how the host built the scope.

The [workflow](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/workflow.py#L182-L185) uses the memory store’s path if one exists. Otherwise it falls back to the identity of the Python object. The [browser callback](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/app.py#L315-L325) asks for a memory adapter on each request. The [cloud resolver](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/cloud_storage.py#L326-L331) can return a fresh object for the same owner.

| Isolated replay | Adapter | Tool cache |
|---|---|---|
| First request | A | Miss |
| Same owner, same question | Fresh B | Miss |
| Same owner, same question | Reuse B | Hit |

That reproduced a reason for missed reuse. It cannot identify the cause of every miss in the hosted run. Dropping the scope would also drop an isolation boundary. The regression I still want would require a hit across fresh adapters for the same owner, then a miss after a change of identity, policy or source version.

## A test can protect the wrong sentence

I had put a numbered pull request and a chat command in the product description. They made sense in [the worked example](03-the-reviewer-workspace.md). On a sign-in screen the reader had nowhere to enter the command.

The [copy regression test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_landing.py#L36-L45) accepts a different description of the two supported timing settings. It rejects a numbered example, a command and a link to a sample PR. The [Welcome description](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/welcome.py#L23-L32) keeps upload review and dataset browsing under planned work. The [PR review tests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_pr_citations.py#L50-L65) still need exact line numbers. That gives each test something meaningful to protect.

## What the image scan counted

For the protected release I pinned separate Red Hat Python builder and runtime images. The [Containerfile](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/Containerfile#L22-L42) installs locked dependencies and prepares the evidence index during the build. Under the runtime user it checks SSL, SQLite and the OpenMP library. The default command still starts the local app. The [deployment plan](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/docs/cloud-run-plan.md#L176-L180) selects the cloud entry point explicitly. A successful local startup leaves the IAP checks to a separate test.

The [image job](https://github.com/rajesamp/CRA2/actions/runs/51699595584/job/159817531606) examined **171 packages**. It found **three Medium matches**, zero suppressed matches and zero blocking matches. A deliberately vulnerable control produced **27 blocking matches**. Those 27 belong to a different image.

The [scan policy](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/scripts/scan_container.py#L13-L41) counts ignored matches too. High, Critical and Unknown block the release. The [negative tests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_release_evidence.py#L24-L50) check that missing or malformed evidence cannot produce a clean result. The candidate met that policy on the scan date. Three findings remained.

## Where I stopped the sign-off

[PR #67](https://github.com/rajesamp/CRA2/pull/67) merged into `codex/signin-template`. The signed build had already used `179485b`. The [comparison with merge commit `c7a0d63`](https://github.com/rajesamp/CRA2/compare/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d...c7a0d63c1d79b53673ea04e256f0eb97468cf760) shows zero changed files. I kept both identifiers because the build predates the merge. The CI image job used GitHub’s temporary merge checkout. Its local image ID and the registry digest in the signed release answer different questions.

| Question on December 25 | Evidence I had |
|---|---|
| What was built? | The release record marked the image, scan, signature and provenance verified for the build source. |
| What was serving? | The recorded protected revision received 100% of traffic at the time of the observation. |
| Could the formal browser check identify the bundle? | Its result remained **unknown**. The signed-in walkthrough recorded behavior separately. |
| Was owner acceptance complete? | The recorded decision was **pending**. A previous acceptance does not transfer to another source. |

[Publication checks](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/scripts/release_publication.py#L62-L103) · [Browser and acceptance tests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_release_record.py#L85-L109) · [Owner checklist](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/docs/cloud-run-plan.md#L287-L303)

The traffic, browser and cache observations above come from my December walkthrough and saved release records. The linked source and CI jobs let you inspect the rules and repeat the tests. They do not reproduce that private session or establish what serves traffic today.

If I rerun this review, I’ll start with the same approval request. I want to see the words a reviewer gets, the check that produced them and the revision that served them. That is the gap the passing workflow test left open.

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · Why the one-second queue had to wait](11-opsrecall.md)
