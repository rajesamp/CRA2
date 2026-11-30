# Shipping agentic AI with CRA2

*A ten-part engineering series · November 30, 2026*

I started Change Risk Advisor 2 (CRA2) with 34 tasks and a checkout timeout. By the time an engineer could open a public URL, sign in, and ask about a real pull request, I had three different systems to account for. The hosted product reviewed evidence with a bounded workflow. Single-Action Compaction ran as a repository experiment. An isolated staging project exercised ADK and Sentinel recovery. This series follows their separate release histories, including the managed VM that showed up on the bill after the web apps went quiet.

**Following along.** Start with Part 1’s pinned checkout for the local review, MCP trace, and SAC test. The production excerpts link to their release revision. The staging examples link to the source excerpts used in the recovery rehearsals. Shell blocks identify whether they run on a laptop, in release CI, or inside a provisioned staging project.

## The ten parts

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

To try the product, open the public intro. The source repository includes the checkout example used throughout the series. [Open CRA2](https://change-risk-advisor-2.cloud.run/) · [Browse the pinned source](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/README.md)
