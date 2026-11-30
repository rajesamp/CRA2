# Two identical edits, two different reviews

*Shipping agentic AI with CRA2 · Part 3 of 10 · November 30, 2026*

In the signed-in workspace I could type `Dry run PR #52`. That PR makes two superficially identical edits in the same checkout fixture. Both values fall from 400 seconds to 40 milliseconds, a 99.99% reduction. CRA2 identifies the reviewed commit and file coverage, then links each finding to the old and new source lines. [Demo PR #52](https://github.com/rajesamp/CRA2/pull/52) · [Recorded findings and line links](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/README.md)

Here is the actual PR hunk. Both APIs take milliseconds. The call site tells the reviewer whether the new 40 ms applies to a payment authorization or to a cached quote.

```diff
@@ -5 +5 @@ def authorize_order(gateway, order):
-    return gateway.authorize(order, timeout_ms=400_000)
+    return gateway.authorize(order, timeout_ms=40)
@@ -9 +9 @@ def cache_quote(cache, key, quote):
-    cache.set(key, quote, ttl_ms=400_000)
+    cache.set(key, quote, ttl_ms=40)
```

[Before the change](https://github.com/rajesamp/CRA2/blob/cc49f38fb943f29b467a7fee2439e46ec374f604/week2/fixtures/checkout_calls.py#L4-L9) · [After the change](https://github.com/rajesamp/CRA2/blob/168509cbe8f741b4c788dde052051910b27391b1/week2/fixtures/checkout_calls.py#L4-L9)

| Edit | What the reviewer sees |
|---|---|
| Payment deadline | A link to the changed payment call and a citation to synthetic incident CX-101. That earlier incident involved a different cut, from 4 seconds to 400 milliseconds, with the same failure mechanism. |
| Cache expiry | A link to the changed cache setting. The incident field stays empty because the available evidence does not establish a matching cache incident. |

That empty field was one of my most useful acceptance tests. A system can do the arithmetic correctly and still mislead a reviewer by attaching the payment story to both lines. The hosted intake uses read-only GitHub requests scoped to the CRA2 repository. A dry run can explain a diff and ask about rollback without acquiring the ability to merge or deploy it.

## What else the reviewer can inspect

I gave the **Incidents & rollback** view an inventory column rename to walk through. A reviewer can inspect dependent callers, identify missing recovery checks, and see which technical, operational, business, and security risks have supporting evidence. With a schema change, reversing the application revision answers only part of the question. An older caller might still expect the original column. [Workspace features and example](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/README.md)

In **Guardrail activity**, a reviewer can see which NeMo checks ran on the request, the retrieved passages, and the answer. While testing the local interface, I also made cache reuse visible. On 30 warm repetitions of one dependency question, the graph made zero fresh tool calls and the median response took 168 ms. With caching disabled, 30 requests made 30 calls and the median was 907 ms. Expiring the entry restored the calls. The measured saving was local tool startup and execution time. A warm trace recorded reuse. It gave the reviewer no reason to read a cached synthetic snapshot as a fresh health observation. [Guardrail execution](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/docs/evidence/week3-task-20.md) · [Cache measurement and conditions](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/docs/evidence/week3-task-23.md)

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · Building the agent with retrieval, LangGraph, and MCP](02-the-agent-workflow.md) · [Next · What the next action needs to know](04-single-action-compaction.md)
