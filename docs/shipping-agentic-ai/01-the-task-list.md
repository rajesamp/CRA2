# From 34 tasks to the first change review

*Shipping agentic AI with CRA2 · Part 1 of 12 · November 30, 2026 · Updated December 25, 2026*

I started Change Risk Advisor 2 (CRA2) with a list of 34 tasks and a question a release engineer might actually ask. If I shorten the deadline for a checkout payment call, what happened the last time someone made a similar change? A useful answer would name the affected code, find a relevant incident, and tell me what to check before rollout. The engineer holding the release decision would still own it.

## The task list

| Tasks | What I added | How I checked it |
|---|---|---|
| 1–11 | A six-page product narrative, customer FAQ, advisory prompt, service catalog, incident corpus, retrieval, and a local Gradio chat | For a checkout configuration question, I could inspect the three retrieved passages and open their sources. |
| 12–18 | Two read-only operational tools, a LangGraph workflow, team-scoped memory, and a browser trace | I captured real tool calls over MCP and read a saved team preference in a separate session. |
| 19–25 | Guardrails around requests, evidence and answers, plus versioned caches | I exercised refusals and permitted reviews in the browser, then distinguished a fresh tool call from a cache hit. |
| 26–34 | Evaluation cases, failure analysis, fault injection, observability, and a rehearsed demo | I started a fresh process and walked through the product. The owner accepted the 34 tasks for the agreed local scope on November 24. Cloud delivery had its own evidence. |

The early dataset was small enough to know by hand. It had eight services, ten dependency edges, and sixteen synthetic incidents. Later I added thirty sanitized incident samples. A public incident used as an analogy retained its original source and service. That distinction mattered when an engineer asked whether *our* checkout service had failed before. A similar outage at another company could suggest a question, but it could not establish our history. [Original task plan](https://github.com/abhineer/Sep-Projects/blob/3e52f28ae1f430211d2df6098ab366f38ebdb86e/ChangeRiskAdvisor/tasks.md) · [Retrieval evidence](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/evidence/week1-retrieval.md) · [External evidence and provenance](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/public-evidence.md)

## Run the first case

The first test had a name and a specific input. This is the `change` object from `CHG-01`. Its three empty plan fields are part of the fixture. They let the evaluator check whether CRA2 raises the missing rollback and monitoring steps.

```json
{
  "id": "CHG-01",
  "service": "checkout-service",
  "change_type": "Config change",
  "summary": "Lower checkout-service's timeout for calls to payment-gateway from 5000 ms to 500 ms so checkout fails fast.",
  "deploy_plan": "",
  "rollback_plan": "",
  "monitoring_plan": ""
}
```

[Bundled case and expected review](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/evals/cases.json#L3-L24)

With Git and uv installed, these commands run a bundled checkout case against the pinned source. The review uses local rules and needs no model key.

```sh
git clone https://github.com/rajesamp/CRA2.git
cd CRA2
git checkout --detach 555a3d6c356d369a0f32019561891dd7fac74512
uv run --locked --python 3.13 python -m cra2 CHG-01 --mode fast
```

I reran that case while writing this article. It returned **HIGH** and routed the change for priority review. It cited CX-101, in which a shorter payment timeout left some shoppers charged without an order, and CX-102, in which retries amplified a slowdown. It also identified that the proposed change lacked both a rollback plan and a monitoring plan. The score is an uncalibrated review signal. I had a concrete question for the release owner. Would switching the binary back reconcile payments already authorized during the rollout?

## What if the model disagrees?

Suppose I send that **HIGH** case to a model for a second opinion and it returns a low score. What happens to the warning about duplicate payments?

In the December version of the core Python advisor, the first pass applies the service tier’s thresholds and any configured floor. Auto mode measures the distance to the closest threshold, rounded to two decimal places. If the call is close enough and the floor is below high, CRA2 can ask a model for a second assessment. It sets a minimum grade of medium for that uncertain case and preserves any higher grade the rules already assigned.

The numeric score can move when the two assessments are combined. The grade still has to clear the floor. The distinction matters because a reviewer sees only three comments. CRA2 sorts the rule comments and the model comments together by severity, preserving their order on a tie, then keeps the first three distinct tags. In the regression test I can supply three high-severity model comments and still find the earlier history warning in the first slot.

That describes the advisor’s scoring path. A local evidence answer in the chat can give me the incident and the questions without assigning a grade. Neither path gives me the probability that this payment will fail.

[Thresholds and grade](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/cra2/advisor.py#L189-L204) · [Auto-mode decision](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/cra2/advisor.py#L238-L246) · [Blending and ordering](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/cra2/advisor.py#L277-L296) · [Tie regression](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/tests/test_advisor_regressions.py#L127-L153) · [Local chat test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_workflow.py#L87-L90)

[Series index](../shipping-agentic-ai-with-cra2.md) · [Next · Building the agent with retrieval, LangGraph, and MCP](02-the-agent-workflow.md)
