# Building the agent with retrieval, LangGraph, and MCP

*Shipping agentic AI with CRA2 · Part 2 of 12 · November 30, 2026 · Updated December 25, 2026*

I used LangGraph to make the next action explicit. A pure dependency question calls the dependency tool. A change review can retrieve incident passages, inspect service health, and find upstream and downstream callers. Unsupported questions and requests with missing change details can stop before any model call. The local implementation also has a Groq-assisted assessment path. The shipped owner workspace performs its evidence review without a generative model. [Workflow and MCP execution trace](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/evidence/week2-task-15.md) · [Hosted feature description](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/README.md)

## Follow a request through the graph

These are the two local review paths I used most. A dependency lookup goes directly from team context to the tools. A change review can first retrieve history. Both paths pass through the output guard.

![Two LangGraph routes converge on the tools and output guard. The change-review route retrieves incident passages first.](diagrams/02-the-agent-workflow.svg)

<details>
<summary>Mermaid source</summary>

```text
flowchart TD
    C[Classify request] --> M[Read team context]
    M -->|Change review| R[Retrieve incident passages]
    M -->|Dependency question| T[Call selected MCP tools]
    R -->|Evidence available| T
    R -->|Stop early| G[Output guard]
    T --> A[Compose answer]
    A --> G
```

</details>

```python
builder.add_conditional_edges("memory_read", lambda s: s["route"],
                             {"done": "output_guard", "legacy": "legacy", "retrieve": "retrieve", "tools": "tools", "experiment": "experiment"})
builder.add_edge("memory_write", "output_guard")
builder.add_conditional_edges("retrieve", lambda s: s["route"],
                              {"done": "output_guard", "tools": "tools"})
builder.add_edge("legacy", "output_guard")
builder.add_edge("tools", "compose")
builder.add_edge("compose", "output_guard")
builder.add_edge("experiment", "output_guard")
builder.add_edge("output_guard", END)
```

[Route table in the LangGraph workflow](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/week2/workflow.py#L435-L444)

## What retrieval actually returned

In the original Week 1 run, I indexed 46 incident records, six synthetic postmortems, and five runbooks. After splitting the documents into overlapping passages, the index held 68 vectors of 384 dimensions. I recorded the corpus and encoder fingerprints. That gave a failed lookup two distinct places to investigate. The incident might be missing from the corpus, or the query encoder might no longer match the one that built the index. [Index and checkout retrieval results](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/evidence/week1-retrieval.md)

For a proposed checkout timeout change from four seconds to 400 milliseconds, the local trace returned one CX-101 postmortem passage and two passages from the checkout configuration runbook. I could open the incident to see what had happened and the runbook to see what an operator ought to check. The graph then collected current-context fields from its two tools. [Recorded request and MCP trace](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/evidence/week2-task-15.md)

## Three passages can be two documents

The December retrieval code takes 160 words at a time and repeats the last 30 in the next window. That keeps a sentence near the boundary in context. It also gives one long runbook several chances to turn up in the first three hits. The index assigns each passage a stable address such as `CX-101#chunk-001`. When two similarity scores tie, the chunk ID determines their order.

Try scoring three hits from documents **A, A, C** against references **A, B**. The evaluator keeps the first three chunks, then collapses duplicate document IDs. It has two results, A and C. One result is relevant, so precision is 1/2. It found one of the two references, so recall is also 1/2. Taking the next chunk to fill the gap would change the measurement.

The reference labels and the tests came from the same author. I use them to catch regressions. A passing score tells me whether the retriever can still find those sources. It leaves open whether an engineer found the answer useful.

[Chunking](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week1/retrieval.py#L215-L231) · [Similarity and tie-breaking](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week1/retrieval.py#L539-L558) · [Evaluation contract](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/evaluation/README.md#L14-L25) · [Scoring tests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/evaluation/test_score.py#L21-L43)

## Tools, memory, and citations

**A tool result carries its evidence limits.** The host called `check_system_health` and `get_dependency_graph` through the Model Context Protocol (MCP) over standard input and output. The tools read labeled synthetic snapshots. An unknown incident count stayed unknown. A reported freeze produced a request for verification. At discovery and again before invocation, the client checked the descriptors of its two reviewed tools. That was the narrow substitute I used when the planned Sentinel metadata screening integration was unavailable. [Tool contracts and recorded calls](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/evidence/week2-task-15.md)

**Memory has an owner.** In the local implementation, SQLite stores explicit team preferences under a team and service key. A preference can flag a service for attention. An authoritative configured risk floor still applies, and a saved freeze note has no power to establish whether a freeze is active today. Reloading the preference in another session tested persistence. Querying from a different team tested isolation. [Team memory implementation](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/week2/memory.py)

**The answer has to earn its citations.** The host can check a proposed source ID against the passages actually retrieved for this request. The trace distinguishes retrieval, tool execution, reuse, and provider attempts. The owner can inspect guardrail activity for a session. The LangSmith integration exported selected execution facts and source IDs while keeping raw questions, passages, and identity out of the export. [Trace verification](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/docs/evidence/langsmith-traces.md)

A dependency edge also has a direction. In the [synthetic catalog](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/data/checkout_system.json#L3-L19), checkout calls the payment gateway and the gateway calls the notification service. A reviewer asking who calls the gateway should see checkout as a direct caller. The [tool contract](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/contracts.py#L108-L129) checks that the direct neighbors belong to the corresponding reachable set. A valid graph still describes the recorded catalog.

For the optional model path, I can return a severe comment with just one citation, `fabricated`. The [regression test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_workflow.py#L110-L117) expects insufficient evidence and no risk indication. The [adapter](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/workflow.py#L451-L467) checks source membership and applies a severity floor. A real citation can still sit beside a sentence that misreads it.

## The write succeeded and the reply got lost

In the December cloud implementation, imagine a preference update A that reaches storage. The response gets lost. In another tab I save B for the same service. When A arrives again, blindly retrying the write would put the older value back.

| Step | What the storage adapter can check |
|---|---|
| A arrives | Bind the request ID to the scope, service and proposed changes. Write against the generation that was read. |
| B arrives | Record the previous receipt in the journal before replacing the value. |
| A returns | Match the original operation and its receipt. Leave B’s value alone. |

The [redelivery test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_audit_correlation.py#L21-L37) expects two mutations and four audit events, one request and one commit per mutation. The [journal](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/preference_journal.py#L121-L144) and the [conditional write](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/preference_journal.py#L156-L182) involve separate objects. If proof of a write is missing, the result can remain unconfirmed.

Even a perfectly delivered preference can lose to policy. One [test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_preferences.py#L75-L89) stores a request to clear an existing high-risk flag. The effective flag stays true and the conflict is visible. On the return path, the [output guard](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/workflow.py#L527-L537) rereads memory and policy and checks source versions when caching is in use. That extra read can cost time. It catches a review that went stale while the tools ran.

## Run the tool-only path

From the Part 1 checkout, install the locked Week 2 environment and ask about payment dependencies. This first lookup needs neither an encoder download nor a provider key.

```sh
uv sync --locked --project week2 --python 3.13
uv run --locked --project week2 python -m week2 'What services depend on payment-gateway?' --trace
```

[Week 2 setup and trace commands](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/week2/README.md#L113-L114)

Look for `checkout-service` under direct dependents and `provider_used: false` in the trace. For a change review on a fresh clone, the next command downloads the checksum-pinned encoder and builds the local index. Then try the timeout question against it.

```sh
uv run --locked --project week2 python -m week1.setup_index --download-model
uv run --locked --project week2 python -m week2 'Change checkout-service config timeout from 4 seconds to 400 milliseconds.' --trace
```

When I rebuilt the index from the Part 1 commit, setup reported **76 documents and 87 chunks**. That checkout includes 19 additional public incident records. The encoder still produced 384-dimensional vectors, and the timeout review still surfaced the CX-101 passage. The earlier 68-chunk count belongs to the original Week 1 run.

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · From 34 tasks to the first change review](01-the-task-list.md) · [Next · Two identical edits, two different reviews](03-the-reviewer-workspace.md)
