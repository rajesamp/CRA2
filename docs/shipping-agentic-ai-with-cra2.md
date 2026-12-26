# Shipping agentic AI with CRA2

*A twelve-part engineering series · November 30 – December 25, 2026*

I started Change Risk Advisor 2 (CRA2) with 34 tasks and a checkout timeout. By the time an engineer could open a public URL, sign in, and ask about a real pull request, I had three different systems to account for. The hosted product reviewed evidence with a bounded workflow. Single-Action Compaction ran as a repository experiment. An isolated staging project exercised ADK and Sentinel recovery. This series follows their separate release histories, including the managed VM that showed up on the bill after the web apps went quiet.

**Following along.** Start with Part 1’s pinned checkout for the local review, MCP trace, and SAC test. The production excerpts link to their release revision. The staging examples link to the source excerpts used in the recovery rehearsals. Shell blocks identify whether they run on a laptop, in release CI, or inside a provisioned staging project.

## Two experiments you can run on a laptop

- **[Give the agent one more byte](shipping-agentic-ai/04-single-action-compaction.md#one-more-byte-can-leave-less-history).** The next action sees one history record at 72 bytes. What will it see at 73?
- **[Decide which queue recovered](shipping-agentic-ai/11-opsrecall.md#change-one-minute).** A worker with a 39-second peak passes verification. A worker with a one-second peak has to wait. Change a single minute and watch the decision change.

**Which source should I use?** [The SAC experiment](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/docs/adr-sac.md#L3-L24) lives on the repository’s main line. [The December workspace](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/workflow.py#L566-L584) came from the separate [PR #67 release branch](https://github.com/rajesamp/CRA2/pull/67). Its graph has no SAC execution node. Parts 11 and 12 cover the December replay and walkthrough. The service may have changed since then.

## The twelve parts

1. **[From 34 tasks to the first change review](shipping-agentic-ai/01-the-task-list.md)** — Build a runnable checkout review from a product brief and inspect the two incidents behind its first risk assessment.
2. **[Building the agent with retrieval, LangGraph, and MCP](shipping-agentic-ai/02-the-agent-workflow.md)** — Follow one request through a local index, two read-only tools, team memory, and an evidence check.
3. **[Two identical edits, two different reviews](shipping-agentic-ai/03-the-reviewer-workspace.md)** — Use a real pull request to test citations, then open the incident, rollback, and guardrail views.
4. **[What the next action needs to know](shipping-agentic-ai/04-single-action-compaction.md)** — Implement Single-Action Compaction (SAC) and test which evidence survives each action boundary.
5. **[From a passing test to a serving revision](shipping-agentic-ai/05-releasing-the-agent.md)** — Connect evaluation failures to code changes, image digests, signed builds, and a reversible rollout.
6. **[A public Cloud Run URL and a protected workspace](shipping-agentic-ai/06-cloud-run-custom-url.md)** — Follow a visitor from the Google-managed custom URL through sign-in and into the owner application.
7. **[Giving ADK a private path to Sentinel](shipping-agentic-ai/07-adk-sentinel-and-egress.md)** — Trace outbound traffic under the production policy and distinguish three resources with Sentinel in the name.
8. **[Rehearsing ADK, triage, and Cardstack](shipping-agentic-ai/08-rehearsing-recovery.md)** — Exercise signed releases in isolated staging and read the evidence from baseline, candidate, and rollback.
9. **[The VMs behind a serverless deployment](shipping-agentic-ai/09-connectors-and-vms.md)** — Find the connector VMs on the bill, inspect Terraform ownership, and follow a partially completed retirement.
10. **[What the $10 budget actually measured](shipping-agentic-ai/10-billing-and-budgets.md)** — Reconcile connector and key-management charges, the posted project total, and what a budget alert can tell you.
11. **[Why the one-second queue had to wait](shipping-agentic-ai/11-opsrecall.md)** — Reproduce an incident across two teams, then decide whether either fix has seen enough work to count.
12. **[657 tests passed. What did the reviewer see?](shipping-agentic-ai/12-what-the-tests-missed.md)** — Trace an approval request that never reached the workflow, a cache that missed six times, and a release that still needed a human decision.

## Find a technique

| Question | Where I worked through it |
|---|---|
| Can the model lower the rule-based grade? | [Risk floors and comment ordering](shipping-agentic-ai/01-the-task-list.md#what-if-the-model-disagrees) |
| Are three passages three independent sources? | [Retrieval scoring and citation checks](shipping-agentic-ai/02-the-agent-workflow.md#three-passages-can-be-two-documents) |
| What survives a retry or a policy change? | [Preference receipts and stale answers](shipping-agentic-ai/02-the-agent-workflow.md#the-write-succeeded-and-the-reply-got-lost) |
| Did the line change or was it just added? | [Diff coverage, timing units and rollback](shipping-agentic-ai/03-the-reviewer-workspace.md#where-did-the-old-value-come-from) |
| How do I know the evaluator can fail? | [Testing the grader](shipping-agentic-ai/05-releasing-the-agent.md#the-grader-needs-a-failing-case) |
| What changes between sign-in, a browser retry and Slack? | [Session identity and admission](shipping-agentic-ai/06-cloud-run-custom-url.md#the-same-user-in-two-tabs) |

[Open CRA2](https://change-risk-advisor-2.cloud.run/) · [Browse the pinned source](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/README.md)
