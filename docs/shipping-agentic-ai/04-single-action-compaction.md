# What the next action needs to know

*Shipping agentic AI with CRA2 · Part 4 of 12 · November 30, 2026 · Updated December 25, 2026*

Once the graph worked, I wanted to know how much execution history one action needed from the previous one. I implemented **Single-Action Compaction (SAC)** as an opt-in experiment in the repository. The ordinary workflow remains the default. SAC was absent from the revision serving the protected app during this case study. Its measurement record comes from local experiments. [SAC design record](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/adr-sac.md)

## One action, one validated transition

Take the payment review. After retrieval, the host keeps the actual passages, policy snapshot, original objective, and ordered record of completed actions. A deterministic reducer accepts the next validated action result and builds a compact state containing references to evidence, unresolved questions, and the permitted next action. Before dispatch, the host resolves those references again and checks their scope and digests. A reference to a general runbook still resolves to a general runbook. Changing the service or replaying an older result against a newer action history fails validation.

The host checks the exact next entry in the action ledger. If the order was retrieval, health, then dependencies, the reducer can advance the state after the validated health result only once. An unknown source ID or a result for another service stops the transition. The prior valid state remains available for inspection. That let me test compaction failures using the same payment example I had used for the original review.

The reducer counts completed actions, checks that the host ledger is exactly one entry ahead, and compares the incoming result with that entry. Only then can it construct the next state.

```python
authority = validate_semantic_context(context)
prior = validate_semantic_state(previous, authority)
count = len(prior["completed_action_ids"])
if count >= len(authority["action_results"]):
    raise ContractError("unrecorded_semantic_action")
if len(authority["action_results"]) != count + 1:
    raise ContractError("stale_semantic_state")
from week2.semantic_state import canonical_json
if canonical_json(action_result) != canonical_json(authority["action_results"][count]):
    raise ContractError("semantic_action_conflict")
candidate = _project(authority, count + 1)
return validate_semantic_transition(prior, candidate, authority)
```

[Inside reduce_state](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/week2/compaction.py#L51-L62)

![The SAC reducer advances only when the validated ledger is exactly one action ahead. A conflict preserves the previous compact state.](diagrams/04-single-action-compaction.svg)

<details>
<summary>Mermaid source</summary>

```text
flowchart TD
    A[Host ledger with validated result] --> C{Exactly the next recorded action?}
    B[Previous compact state] --> C
    C -->|Yes| P[Project next state and validate transition]
    P --> N[New state with evidence references]
    C -->|No| E[Raise ContractError and keep prior state]
```

</details>

To reproduce the stale-state case from the Part 1 checkout, use the Week 2 development environment. The test advances the ledger twice and then attempts to reuse the earlier state. A pass means the reducer rejected the replay.

```sh
uv run --locked --project week2 python -m pytest -q week2/tests/test_compaction.py -k stale_state
```

[Replay regression test](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/week2/tests/test_compaction.py#L200-L211)

## One more byte can leave less history

I expected a larger history budget to keep at least as many records. Here’s where that intuition failed. In `threshold` mode, CRA2 appends a record, measures the entire JSON array in UTF-8, and clears the **whole array** if the size exceeds the cap. It starts accumulating again on the next record. The latest observation lives in its own field.

Run this in Python 3 with the standard library. I shortened the records to two fields so the reset fits on one screen. The byte counts belong to the example.

```python
import json

actions = [
    {"action": "retrieve", "ref": "CX-101"},
    {"action": "health", "ref": "tool-2"},
    {"action": "dependencies", "ref": "tool-3"},
]

def retained(cap):
    history = []
    sizes = []
    for action in actions:
        history.append(action)
        raw = json.dumps(history, sort_keys=True, separators=(",", ":"))
        sizes.append(len(raw.encode("utf-8")))
        if sizes[-1] > cap:
            history = []
    return sizes, [row["action"] for row in history]

for cap in (72, 73, 114):
    print(cap, *retained(cap))
```

| Cap | Sizes after each append | History available to the next action |
|---:|---|---|
| 72 B | 38, 73, 42 | dependencies |
| 73 B | 38, 73, 114 | empty |
| 114 B | 38, 73, 114 | retrieve, health, dependencies |

At 72 bytes the second record triggers the reset. At 73 it fits exactly, so the third record triggers it instead. In both cases the next action still gets the dependencies observation, the same policy and the same resolved evidence. The [real builder test](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/tests/test_context_builder.py#L74-L90) uses four observations and computes its cap from the first two. Only the fourth survives in history.

Leaving `CRA2_CONTEXT_MODE` unset preserves the ordinary workflow with batched tool calls. Explicit `full` runs the experimental plan with every validated observation. It never copies an entire chat transcript. In `sac` mode the history field is absent. A compaction count of three there means three completed actions. In `threshold` it would mean three resets.

[Mode selector](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/execution.py#L52-L57) · [History construction](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/context_builder.py#L168-L210) · [Legacy routing and explicit plans](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/docs/evidence/sac-p2.md#L8-L18)

## What the experiment measured

I kept three explicit modes for the same action plan. `full` retains prior validated observation records. `threshold` clears that history when its encoded size crosses a limit. `sac` omits the retained observation history and builds each action's input afresh. The original evidence stays available in all three modes. The experimental defaults cap execution at eight actions and 30 seconds, with 32 KiB per prepared context and 1,024 output tokens. The coordinator discards late results after cancellation. An outbound request already dispatched can still consume provider resources. [Execution limits, mode behavior, and cancellation tests](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/evidence/sac-p2.md) · [Detailed limits](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/adr-sac.md)

The [state schema](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/semantic_state.py#L16-L45) allows 32 completed action IDs and 64 entries in a general reference list. The serialized state has a [16 KiB ceiling](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/semantic_state.py#L81-L89). The [coordinator defaults](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/execution.py#L29-L36) independently cap history in threshold mode at 8 KiB and total input at 128 KiB. Resolving a few short IDs can still produce 34 KiB of evidence and exceed the 32 KiB context limit. The builder stops instead of dropping a citation.

The first [70 executions](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/docs/evidence/sac-benchmark.md#L26-L40) were 35 pairs with the observer off and on. They measured the instrumentation. The later experiment passed six real-source combinations using the actual encoder and MCP subprocess tools, with fixture responses for the provider-assisted path. Separately, the fast suite ran 20 calibration cases five times with zero provider calls. Those results support repeatability and preservation of evidence boundaries. A local change used zero model actions and the provider-assisted plan allowed one. Measuring token savings would require provider usage on matched runs with repeated model actions. Input bytes, local test latency, and a cloud invoice answer three different questions. [SAC test results and measurement scope](https://github.com/rajesamp/CRA2/blob/555a3d6c356d369a0f32019561891dd7fac74512/docs/evidence/sac-p2.md)

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · Two identical edits, two different reviews](03-the-reviewer-workspace.md) · [Next · From a passing test to a serving revision](05-releasing-the-agent.md)
