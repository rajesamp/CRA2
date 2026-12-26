# Why the one-second queue had to wait

*Shipping agentic AI with CRA2 · Part 11 of 12 · December 25, 2026*

I had two workers in **Remediation replay**. The oldest message on the payments queue reached 39 seconds. On the reporting queue it reached one second. OpsRecall marked payments **Verified fixed** and left reporting at **Awaiting verification**.

I had to look at one more column to understand why.

| Worker | Oldest message age in seconds, minute by minute | Arrivals in those same minutes |
|---|---|---|
| Payments · r18 | 26, 35, 39, 37, 33 | 30, 30, 30, 30, 30 |
| Reporting · r09 | 0, 0, 1, 0, 0 | 0, 0, 1, 0, 0 |

The reporting worker had seen one message in five minutes. I still had no evidence about what it would do under load.

These are [synthetic worker samples](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/ops_recall.py#L106-L122) bundled with CRA2. The exercise reads them locally. It makes no calls to GKE, Prometheus or a model. The payments worker here is a queue consumer. The authorization timeout in [Part 3](03-the-reviewer-workspace.md) was a separate checkout example.

## Start with the incident

The change reviewer starts with a proposed edit and looks for a precedent. For OpsRecall I started with an incident and asked where else the same failure might be developing.

Imagine a worker that scales on CPU usage. While it waits on a downstream service, messages accumulate and CPU stays below the scaling target. In the sample, an operator cares about serving messages within 60 seconds. The autoscaler is watching a different signal.

For **Incident replay**, rule `OR-001 v1` checks five consecutive one-minute summaries. On a CPU-only worker, the oldest message must be **over 60 seconds** and CPU usage **below 70% of request** in every sample. One reading at exactly 60 seconds or exactly 70% breaks the five-minute match.

| Worker | Peak age | Incident replay | What I learned |
|---|---:|---|---|
| Payments · r17 | 125 s | Matched | The original pattern is present. |
| Reporting · r08 | 94 s | Matched | A second team has the same exposure. |
| Email · r12 | 41 s | Not matched | The complete window stayed inside the objective. |
| Archive · r03 | Unknown | Unknown | Missing samples leave the question open. |

[Detection logic](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/ops_recall.py#L45-L74) · [Missing signals and boundary tests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_ops_recall.py#L8-L34)

## How a finding closes

Both affected workers moved to queue-aware scaling. That alone takes them outside a detector written for CPU-only workloads. If I closed a finding whenever that detector stopped matching, I could declare success before the first message arrived.

The [closure function](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/ops_recall.py#L77-L95) asks a different set of questions, in order.

| Check | If it fails |
|---|---|
| Did the original window match? | **No prior match** |
| Is this a different revision using queue-aware scaling? | **Open** |
| Are age and arrival readings complete for five minutes, with the original freshness objective? | **Awaiting verification** |
| Did every minute receive at least 20 messages? | **Awaiting verification** |
| Was the peak age at most 60 seconds? | **Open** |

Passing all five gives **Verified fixed** for this sample window. A busy minute cannot compensate for a quiet one. The minimum across the five minutes decides whether the age result is meaningful.

## Change one minute

Use Python 3.10 or newer. Open the root of a clean copy of the [December source](https://github.com/rajesamp/CRA2/tree/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d) at `179485b`. The Part 1 checkout predates OpsRecall. This shell example imports the replay module from that December copy and changes one sample in memory. It needs only the Python standard library.

```sh
python3 -B - <<'PY'
from dataclasses import replace
from week2.ops_recall import SAMPLE_WORKLOADS, closure, evaluate

payments, reporting = SAMPLE_WORKLOADS[:2]
for worker in (payments, reporting):
    after = worker.remediation
    print(worker.team, evaluate(after)[0], closure(worker.incident, after)[0])

after = payments.remediation
for arrivals, age in [(20, 60), (20, 61), (19, 61)]:
    first = replace(after.minutes[0], arrivals=arrivals, oldest_message_age_seconds=age)
    window = replace(after, minutes=(first, *after.minutes[1:]))
    print(arrivals, age, closure(payments.incident, window)[0])
PY
```

```text
Payments Not matched Verified fixed
Analytics Not matched Awaiting verification
20 60 Verified fixed
20 61 Open
19 61 Awaiting verification
```

Analytics owns the reporting worker. The first two rows show the same detector result and different closure decisions. In the last row the age is still 61 seconds. Lowering arrivals to 19 makes the traffic check stop verification before the peak-age check runs.

[Regression tests for both replays](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_ops_recall.py#L36-L67)

Five minutes under a synthetic load cannot tell me whether the fix lasts through a day’s traffic or whether scaling caused the improvement. They give me a precise question for the reporting team. Can we repeat the window when the worker has enough messages to exercise the change?

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · What the $10 budget actually measured](10-billing-and-budgets.md) · [Next · 657 tests passed. What did the reviewer see?](12-what-the-tests-missed.md)
