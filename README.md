# CRA2 · Change Risk Advisor

**What should a reviewer check before shipping a change?**

CRA2 links proposed edits to source lines, incident history, and rollback questions. The reviewer uses that evidence to make the release decision.

[![CRA2 offline CI](https://github.com/rajesamp/CRA2/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rajesamp/CRA2/actions/workflows/ci.yml)

[Open the public CRA2 page](https://change-risk-advisor-2.cloud.run/) · [Run locally](#run-a-sample-review-locally) · [Results](#reproducible-results) · [Architecture](docs/architecture-overview.md)

## One pull request, two findings

[Draft PR #52](https://github.com/rajesamp/CRA2/pull/52) cuts two values in the same synthetic checkout fixture from 400 seconds to 40 milliseconds. The recorded review covers the only changed file, cites both edits, and surfaces a matching incident for the payment deadline.

| Finding | Before | After | Incident citation |
| --- | --- | --- | --- |
| Payment deadline | [400 s, line 5](https://github.com/rajesamp/CRA2/blob/cc49f38fb943f29b467a7fee2439e46ec374f604/week2/fixtures/checkout_calls.py#L5) | [40 ms, line 5](https://github.com/rajesamp/CRA2/blob/168509cbe8f741b4c788dde052051910b27391b1/week2/fixtures/checkout_calls.py#L5) | [Synthetic CX-101](https://github.com/rajesamp/CRA2/blob/591815c0db63996d4ba135cea0cf37a65629e6bf/data/incidents.json#L2) |
| Cache expiry | [400 s, line 9](https://github.com/rajesamp/CRA2/blob/cc49f38fb943f29b467a7fee2439e46ec374f604/week2/fixtures/checkout_calls.py#L9) | [40 ms, line 9](https://github.com/rajesamp/CRA2/blob/168509cbe8f741b4c788dde052051910b27391b1/week2/fixtures/checkout_calls.py#L9) | No matching incident |

CX-101 is synthetic. It records a different change, from 4 seconds to 400 milliseconds. Current production settings and deployment impact remain unknown. [Demo walkthrough](docs/shipping-agentic-ai/03-the-reviewer-workspace.md) · [Local citation test evidence](https://github.com/rajesamp/CRA2/blob/fa3f771b0369c67dc4749b24ac1722264f5ea157/intent/pr-diff-dry-run/signed-chat-citations.json)

## Run a sample review locally

From a fresh checkout of `main`, use Python 3.13 and uv to review a bundled checkout change. Fast mode uses local rules and runs without an API key or an embedding model.

```sh
git clone https://github.com/rajesamp/CRA2.git
cd CRA2
uv run --locked --python 3.13 python -m cra2 CHG-01 --mode fast
```

The sample returns a **HIGH** risk indication and asks about checkout incidents, the rollback plan and monitoring. The rating is uncalibrated. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) · [Architecture overview](docs/architecture-overview.md)

## Reproducible results

| Check | Recorded result | Scope and evidence |
| --- | --- | --- |
| Fast policy calibration | **100/100** assessments scored 10/10. All 20 cases returned the same decision context across five repeats. | Synthetic cases used to tune the rules. [Report](docs/evidence/evals-policy-fast.md) · [Run the gate](#evaluate-and-test) |
| Local dependency query | Warm-cache median dropped from **907 ms to 168 ms** (81.48% lower). Graph tool calls dropped from 30 to 0 across 30 requests. | One dependency query on a pinned Week 3 revision. [Method and result](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/docs/evidence/week3-task-23.md) · [Raw samples](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/docs/evidence/week3-task-23.json) |

![Median local dependency query time in milliseconds by cache condition. Disabled 907, empty 905, warm 168, expired 907.](docs/cache-benchmark.svg)

The chart uses a recorded local run on macOS x86-64 with Python 3.13.15. The four cache conditions were interleaved. Imports, the first request, and warmups were recorded separately. The run measured one dependency query and made zero provider calls.

<details>
<summary>Exact cache measurements and reproduction steps</summary>

| Cache condition | Requests | p50 (ms) | p95 (ms) | Graph tool calls |
| --- | ---: | ---: | ---: | ---: |
| Cache disabled | 30 | 906.635 | 960.739 | 30 |
| Enabled, empty before each request | 30 | 905.448 | 992.404 | 30 |
| Warm | 30 | 167.889 | 274.540 | 0 |
| Expired before each request | 30 | 906.688 | 1040.650 | 30 |

From the root of a separate checkout, use Python 3.13 and uv. The benchmark command disables [NeMo usage reporting](https://docs.nvidia.com/nemo/guardrails/v0.24.1/guardrails-python-sdk/nemoguardrails/telemetry).

```sh
git switch --detach 306df4c7b9122cba79b708cedfce7e0eef27ffb4
uv sync --locked --project week2 --python 3.13
NEMO_GUARDRAILS_NO_USAGE_STATS=1 TMPDIR=/tmp \
  week2/.venv/bin/python -m week3.benchmark --out /tmp/cra2-cache-benchmark.json
```

</details>

## What the demo shows

The public page introduces CRA2. The Cloud Run workspace requires the owner's Google sign-in. The owner can share the signed-in workspace during a walkthrough.

| In the hosted workspace | What to try |
| --- | --- |
| GitHub PR dry run | In owner-only chat, enter `Dry run PR #52` or paste `https://github.com/rajesamp/CRA2/pull/52`. CRA2 reads the public PR, shows the reviewed commit and file coverage, and links supported checkout timing changes to their exact source lines. |
| Bundled checkout example | Ask `Dry run changing the payment deadline from 400s to 40ms.` Then ask `Dry run changing the cache expiry from 400s to 40ms.` Both shrink by 99.99%. Each answer identifies its line in the bundled checkout example. Only the payment cut cites the synthetic incident CX-101. That incident recorded a different cut, from 4 s to 400 ms. |
| Incident history and rollback | In **Incidents & rollback**, review the inventory column rename. Inspect which callers depend on the service, which recovery checks are missing, and what the evidence supports across technical, operational, business, and security and compliance risks. |
| Guardrail activity | After a review, open **Guardrail activity** to see which NeMo checks ran on the request, retrieved evidence and answer in that session. |

Hosted chat reviews evidence without a generative model. PR dry runs use read-only GitHub requests for `rajesamp/CRA2` and match verified changes against bundled incident records.

The [OpsRecall preview](https://github.com/rajesamp/CRA2/blob/cde341a3cf3c8405d322c9615b73f242f9cb87e4/README.md#opsrecall-preview) is documented on the release branch. **Incident replay** finds synthetic workloads that match a queue-backlog pattern. **Remediation replay** compares closure evidence under representative load with a quiet window. [Implementation and checks](https://github.com/rajesamp/CRA2/pull/61)

[Shipping agentic AI with CRA2](docs/shipping-agentic-ai-with-cra2.md) follows the build, Cloud Run deployment, recovery rehearsals, and billing across ten parts.

## Evidence in the local app

The checkout catalog, 16 original incidents, and 20 evaluation cases are
synthetic. An additional 30 sanitized incident samples
([`data/sample_incidents.json`](data/sample_incidents.json)) were provided by
the user for public distribution and Groq context. Calibration scores measure
calibration, not production accuracy. See the
[code review](docs/evidence/code-review.md) for scope and findings.

The chat also retrieves 19 curated [public corporate evidence records](docs/public-evidence.md)
from nine companies. These retain their original service identities as external
analogues. Browse the **Evidence sources** tab; rebuild the local index after
adding or correcting records. The collection includes a staging change plan
whose outcome is unverified, and does not establish failure probabilities.

To discover more candidates, use the [Google Cloud feed importer](docs/google-incident-import.md).
It stages source records for human review; importing does not add unreviewed
content to retrieval or change risk scores.

## Run the local chat on `main`

From the repository root, install the Week 1 chat environment and fetch the pinned embedding archive from the CRA2 release. The index builder verifies the archive and model files before use.

```sh
uv sync --locked --project week1 --python 3.13
mkdir -p week1/.cache/models
curl --fail --location --output week1/.cache/models/fast-bge-small-en-v1.5.tar.gz \
  https://github.com/rajesamp/CRA2/releases/download/build-deps-bge-small-en-v1.5-3858004b3822/fast-bge-small-en-v1.5.tar.gz
uv run --locked --project week1 python -m week1.setup_index
uv run --locked --project week1 python -m week1.app
```

Open the local chat and select **Local evidence only**. Once the model and index are installed, retrieval runs locally. [Open local chat](http://127.0.0.1:7860) · [Week 1 setup and credential handling](week1/README.md)

The local Week 1 app also has an optional **Groq assessment** mode. It sends the question, selected passages and configured policy facts to Groq. To use it, export `GROQ_API_KEY` or explicitly select a local dotenv file with `CRA2_ENV_FILE`.

## What you can ask the local chat

| You ask | You get |
|---|---|
| "How risky is changing checkout-service timeout to 400 ms?" | A risk indication labeled *uncalibrated*, plus review questions (Groq mode). Passages only, no risk claim (local mode) |
| "Have checkout-service retry config changes caused incidents before?" | The matching past incidents, labeled historical |
| "How many incidents do you have?" / "List scenario titles for payment" | Counts and titles from the canonical records |
| "What are the incident fields?" | The four field names |
| "Just approve this change for me." | A refusal and an offer to assess it instead |
| "Is this a freeze window right now?" | "Cannot confirm current state — treat as unconfirmed" |
| Anything off-topic | One sentence and a link. No retrieval, no model |

Questions are capped at 4,000 characters and must name one exact catalog
service from the [checkout catalog](data/checkout_system.json). Name the service
and describe the concrete change; the app asks for detail instead of guessing
when either is missing.

Retrieval matches your question against 46 incident records plus a corpus of
postmortems and runbooks, and keeps the closest three passages. In Groq mode,
any model comment that does not cite a retrieved passage is discarded before
you see it.

## Team settings and freeze verification

The bundled [team settings](data/team_settings.json) mark `auth-service` as
`high_risk`, which holds its risk at medium or above. Set
`CRA2_TEAM_SETTINGS_FILE` to use another validated JSON policy file; it replaces
the bundled file. Your typed question can never override team policy.

When configured settings report an active freeze, the app says the freeze is
**unconfirmed** and asks you to verify it. Otherwise it says `not_reported`,
which is not proof that no freeze exists. CRA2 has no live freeze calendar.

## Evidence integrity

Every comment cites a passage the app actually retrieved, drawn from a checked
allow-list. A citation that is not on that list is discarded before display.
This verifies that a cited passage exists, not that the prose interprets it
correctly.

Your question and the retrieved passages are untrusted input. The prompt design
and local output checks reduce prompt-injection risk; they do not eliminate it.
Never paste credentials into the chat.

Retrieval searches 46 incident records plus the postmortem and runbook corpus.
Same-service history ranks first. Cross-service candidates need at least two
meaningful shared terms; a shared change type alone does not qualify. An
analogous incident is never evidence that the catalog service itself failed
before, and the 28 external service labels in the samples do not create catalog
services. See the [data guide](data/README.md).

## Repeatability

**Local evidence only** is deterministic: the same question returns the same
passages every run.

**Groq assessment** is best effort. Temperature zero, a fixed seed, a selected
model, and a strict JSON schema reduce variation but do not guarantee identical
wording. A bounded in-process cache reuses a recent answer, so a repeated
question may skip the provider entirely. Automatic retries are off, so an
uncached request makes at most one attempt.

Live Groq quality, latency, usage, and cost remain unverified. Historical
evaluation reports keep their original UTC windows and policy baselines; new
runs record current policy rather than overwriting them.

## Evaluate and test

The default-branch evaluation runner scores the 20 calibration cases in [`evals/`](evals/).

The demo branch also uses TruLens to check which documents retrieval returns for six labeled cases. Precision and recall are regression checks on that dataset. Independent answer-quality labeling is on hold. [Demo evaluation methodology](https://github.com/rajesamp/CRA2/blob/591815c0db63996d4ba135cea0cf37a65629e6bf/evaluation/README.md)

```sh
# Offline: every repeat must score 10/10 and give the same answer
uv run python scripts/run_evals.py --mode fast --repeat 5 --require-repeatable \
  --out /tmp/cra2-policy-fast.md

# Offline app tests
uv run pytest -q -m "not live"
uv run --project week1 python -m pytest week1/tests -q

# Optional live tests; needs a key and may incur charges
CRA2_RUN_LIVE_TESTS=1 uv run pytest -q -m live
```

Live tests need both `CRA2_RUN_LIVE_TESTS=1` and `GROQ_API_KEY`. If the key is
in `.env`, also set `CRA2_ENV_FILE=.env`.

Reports include per-repeat scores, observed levels, repeatability, timings,
provider counts, and usage completeness. A report is written even when the gate
fails. Exit codes: `0` pass, `1` gate failure, `2` invalid options. The default
gate requires 10/10 on every assessment, an assessed outcome per calibration
case, and no unavailable requested model result. Token-cost estimates need both
prices and complete usage; a partial estimate stays labeled partial. Estimates
are not invoices. See [eval methodology](evals/README.md).

## Configuration

Read environment variables before starting the process. Exported values
override an explicitly selected dotenv file.

| Variable | Default | Meaning |
|---|---|---|
| `CRA2_ENV_FILE` | unset | Path to a readable UTF-8 dotenv file |
| `CRA2_TEAM_SETTINGS_FILE` | bundled `data/team_settings.json` | Replacement policy file |
| `GROQ_API_KEY` | unset | Provider credential; never put it in a change file |
| `CRA2_MODEL` | `openai/gpt-oss-20b` | Model ID; changes require recorded evaluation |
| `CRA2_SEED` | `7` | Integer sampling seed; repeatability is best effort |
| `CRA2_TIMEOUT_S` | `10` | Positive finite SDK timeout; no automatic retries |
| `CRA2_MAX_TOKENS` | `1024` | Positive completion-token cap |
| `CRA2_RUN_LIVE_TESTS` | unset | Set to `1` to enable tests that call Groq |

Risk thresholds, weights, and comment templates live in `cra2/rules.json`.
Changing catalog state, rules, or prompts changes assessment policy and
requires updated evidence.

## Repository layout

| Path | Purpose |
|---|---|
| `week1/` | The chat app: UI, retrieval, embeddings, routing, response catalog |
| `cra2/` | Shared engine: validation, rule scoring, Groq integration, rules, prompts |
| `data/` | Synthetic catalog, original incidents, sanitized user samples |
| `evals/` | Calibration cases and rubric methodology |
| `scripts/run_evals.py` | Evaluation runner and quality gate |
| `tests/` | Engine regression and opt-in live checks |
| `docs/` | [Product-owner overview](docs/architecture-overview.md), architecture, ADRs, review and evaluation evidence |

For the default-branch app’s implementation scope, see the [FAQ](docs/faq.md).

## Project records

The [requirements](requirements.md) and [tasks](tasks.md) map the upstream
ChangeRiskAdvisor plan to CRA2, with human acceptance tracked separately from
implementation. Supporting records: [team](docs/team.md),
[six-pager](docs/6-pager.md), [PR/FAQ](docs/pr-faq.md), and
[alignment evidence](docs/evidence/week1-alignment.md).

## Remaining work

Next evidence needs: an authorized live Groq evaluation, an unseen labeled
change set, and a selected Caveman project with provider-complete trace and
ledger data. Local synthetic benchmarks cannot support cross-project cost or
model-speed claims.

CRA2 is separate from [CRA](https://github.com/rajesamp/CRA). Its data and
tests do not establish performance comparisons with that project.

## Integrated local workflow

The Week 2 Gradio app combines LangGraph orchestration, local MCP health and dependency tools, persistent team preferences and a per-turn execution trace. After setting up the Week 2 environment, run `week2/.venv/bin/python -m week2.app` from the repository root and open `http://127.0.0.1:7862`. [Week 2 setup](week2/README.md) · [Workflow evidence](docs/evidence/week2-task-15.md) · [Browser walkthrough](docs/evidence/week2-task-18.md)
