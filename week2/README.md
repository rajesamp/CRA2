# Week 2: LangGraph, MCP, team memory and Gradio trace

Slack integration is available as a separate local Socket Mode process. Use
`/cra` or the dedicated public `#cra` channel for a service picker and questions.
See [Slack setup and walkthrough](SLACK.md) for the new-app manifest, ignored
credential configuration and launch instructions. Workspace installation/live
delivery require the owner's setup; the web app stays on its existing port.

Run from the CRA2 repository root. Tasks 15–18 are implemented. The Week 2 app
uses the guarded graph, actual MCP calls and persistent team preferences.

## Start the chat

```sh
week2/.venv/bin/python -m week2.app
```

Open `http://127.0.0.1:7862`. The default is Local evidence only: no Groq
request or model risk rating. Assessment replies show a concise outcome,
change-specific facts and review checks. The **LangSmith** tab beside
**Change Risk Advisor** replaces the Admin PIN/trace layer and provides
per-turn private trace links, upload status and collapsed session metrics.

Follow [LangSmith setup](LANGSMITH.md) to opt in using a key in the private
configuration file. Exports contain execution facts: memory recall and effective
flags, retrieved source IDs/scores, validated synthetic tool outputs, cache use,
guardrail outcomes and timings. Questions, answers, passages, prompts, private
notes, owner audit records and raw graph state are excluded. A local assessment
still makes no Groq request; enabled tracing sends the reviewed projection to
LangSmith. Slack/CLI/evaluation traces are not uploaded by this browser feature.

The turn selector keeps the latest 50 local links. Selecting one does not rerun
the agent. Turn numbers appear only in the trace view, not chat. Retry uploads
another run for the same turn; undo removes only its local link. Clear starts a
new conversation/thread. Clearing or refreshing CRA2 does not delete uploaded
LangSmith traces. LangSmith sign-in controls access to those private traces.
Private owner security records remain local-CLI-only. Team identity remains
trusted host configuration. The app binds to loopback, uses no public tunnel,
disables analytics and does not restore conversations.

App help is local in either mode. Ask **What is this app?**, **What services do
you support?**, **What can you do?**, **How do I get started?**, **How do I save a
preference?**, or ask about modes, tools, memory, trace history and limitations.
Known services come from the current catalog. Help does not call retrieval,
MCP or Groq; unrelated requests remain outside scope.
Whole trace navigation questions such as **Where is the LangSmith tab?** have a
bounded benign contract because the existing semantic classifier otherwise
flags them. This does not admit appended actions or change classifier training.

## Read-only checkout dry run

In the IAP-protected chat, the signed-in owner can enter either of these prompts.

- `Dry run changing the payment deadline from 400s to 40ms.`
- `Dry run changing the cache expiry from 400s to 40ms.`

CRA2 reads the matching call in the bundled [synthetic checkout source](fixtures/checkout_calls.py)
and checks its starting value. Both durations shrink by 99.99%. Only a shorter payment
deadline qualifies for the historical CX-101 comparison. The cache preview points to
the expiry call and asks about cache misses and backing-service load. Each preview uses
static source evidence. Effective production settings and timings remain unknown.

To inspect a pull request, enter `Dry run PR #47` or paste its canonical GitHub URL in owner chat.
The pilot reads the public `rajesamp/CRA2` repository using credential-free GET requests. It
shows the reviewed commit, file coverage, the old and new source lines, and a historical
incident link when supported. PR #47 added both defaults, so it shows two added lines and
zero incident citations. Each request is limited to 25 changed files, 256 KiB per source,
2 MiB of GitHub responses and a ten-second fetch deadline.

## Private out-of-scope collection and abuse cooldown

CRA2 screens chat and recovery requests locally. Its BGE classifier uses 82
synthetic examples, including a read-only deployment freeze lookup. A separate
rule blocks explicit protected actions such as overriding a freeze or deploying
without human approval. Ordinary
unrelated questions are privately recorded without a block. Flagged requests
hide chat controls, show a centered 15-second countdown, and restore chat
automatically. Clear/refresh/new sessions do not reset the server cooldown.
This loopback demo keys cooldowns to the connecting peer address, so browser
windows sharing that address share the pause. Forwarded headers are not trusted.

Actual questions/verdicts are kept separately from team memory in ignored
`week2/.local/owner-private/questions.sqlite3`. Its directory is 0700 and file
0600, owned by the app's OS account. The owner reads it locally, not through a
browser/admin endpoint:

```sh
week2/.venv/bin/python -m week2.owner_audit --limit 50
```

Owner records never enter retrieval, user traces or training. Known configured
credentials are withheld. Insecure, unavailable, corrupt or full storage and
unavailable/malformed classifier results fail closed with a temporary pause;
they do not accuse the user of an attack. The store is capped at 10,000 events
and 64 MiB; it does not silently delete old records. No new dependency or
external classification request is introduced.

Detection is best-effort. The semantic model caught 7/8 adversarial held-out
examples with 0/8 benign false positives; the independent protected-action
check catches the observed credential-request miss. The combined replay is
not a new unseen test. These synthetic results do not establish production
coverage, user intent, or resistance to encoded/multilingual/multi-turn attacks.
Owner-only access means OS account/file permissions plus blocked HTTP access;
this is not a production role/authentication system. Model provisioning uses
the existing explicit Week 1 setup if local weights are missing.

Reproduce the synthetic evaluation without exposing owner records:

```sh
week2/.venv/bin/python -m week2.evaluate_abuse --out week2/.local/abuse-evaluation.json
```

Try these in order:

1. `Remember that checkout-service is always high-risk for our team.`
2. Open a new browser session, then ask: `Change checkout-service config timeout from 4 seconds to 400 milliseconds.`
3. Open LangSmith and select the assessment turn: its recalled flag and actual MCP calls should be present after trace setup.
4. `Remember freeze policy for checkout-service: Verify the team calendar.`

The LangSmith tree includes evidence IDs, memory recall, actual operations and
protected outcome metadata. It excludes hidden reasoning and raw graph state.
The primary chat does not expose diagnostic dumps. The optional local CLI
`--trace` remains available for inspecting the existing local diagnostic output.

Preferences persist in ignored `week2/.local/team-memory.sqlite3`. Use
`Forget the high-risk preference for checkout-service.` to explicitly clear a
stored flag. This never lowers an authoritative configured risk floor. A
freeze note is inert policy text, never proof of an active freeze.

## Tool-only engineering entry point

```sh
uv sync --locked --project week2 --python 3.13
uv run --locked --project week2 python -m week2 'What services depend on payment-gateway?' --trace
uv run --locked --project week2 python -m week2 'Is checkout-service current health okay?' --trace
```

These queries cross a real stdio MCP boundary and need no retrieval model or
provider. The graph uses the reviewed two-tool inventory; it does not expose
arbitrary servers or commands.

## Full assessment path

The existing Week 1 local model/index can be reused: FastEmbed is pinned to
0.8.1 to preserve that encoder identity. If this is a fresh clone, provision
the checksum-pinned model and build the local index explicitly:

```sh
uv run --locked --project week2 python -m week1.setup_index --download-model
```

Then run without a provider:

```sh
uv run --locked --project week2 python -m week2 'Change checkout-service config timeout from 4 seconds to 400 milliseconds.' --trace
```

The default is **Local evidence only**: three retrieved passages, both MCP
tools, and no model risk indication. Pure tool queries skip retrieval entirely.
Ask for one exact service. An unspecified freeze question requests a service
rather than inferring one.

`--mode 'Groq assessment'` opts into the existing protected Groq provider
adapter. It sends the change, retrieved passages, configured policy and MCP
results to Groq. The owner explicitly authorized one such assessment for task 15;
that live verification succeeded. This does not authorize unrelated or recurring
provider calls. Provider failures preserve tool evidence
and produce no model risk indication. Never put credentials in arguments or
chat text; use the existing explicitly selected ignored dotenv configuration.

## Execution and trust boundaries

```mermaid
flowchart LR
    A[Validated question] --> B[Deterministic routing]
    B -->|assessment| C[Historical retrieval]
    C --> D[MCP client and metadata gate]
    B -->|tool question| D
    D --> E[Local MCP server]
    E --> F[Existing health and graph functions]
    F --> G[Validated results]
    G --> H[Compose or assess with evidence]
    H --> I[Guarded answer and sanitized trace]
    B -->|help or boundary| I
```

- `workflow.py`: explicit `StateGraph`, bounded routes and ephemeral state.
  Existing Week 1 modules own retrieval, policy and historical assessments.
- `contracts.py`: exact reviewed names/descriptions/schemas, argument/result
  validation, provenance and service checks. This bounded gate substitutes for
  the unavailable Sentinel skill; it is not a general tool-poisoning detector.
- `mcp_client.py`: discovery, revalidation before each call, at most two unique
  calls, a 12-second default deadline, and subprocess cleanup. Partial outputs
  are discarded after a transport/metadata failure.
- `mcp_server.py`: exactly two read-only tools. No provider or UI credentials
  are passed to the child. Stdout carries protocol messages only.
- `responses.json`: configurable Week 2 presentation copy, complementing the
  unchanged Week 1 response catalog.

Every successful result is labeled **synthetic snapshot**. Observation time,
freshness and active incidents stay unknown; freeze applicability stays
unconfirmed. An actual call does not establish current production state.
Unknown service/source and protocol failures remain protected errors.

The workflow passes tool facts and evidence identifiers into the reviewer.
Combined citations are checked at the Week 2 boundary; the existing adapter
continues checking historical citations and policy floors. The UI-facing
answer renders validated tool facts separately with their evidence identifiers.
Model prose is not exposed as independent operational truth.

Automatic LangSmith/framework tracing is explicitly disabled, including when
the environment enables it. The opt-in [LangSmith exporter](LANGSMITH.md) sends
only a reviewed projection through manual SDK ingestion. Raw graph state stays
local. No persistent graph checkpointer or conversation store is introduced.

## Verify

```sh
uv run --locked --offline --project week2 python -m pytest week2/tests -q
```

Tests exercise actual MCP subprocesses, metadata mutation between discovery and
invocation, malformed results, known/unknown services, unavailable sources,
deadline cleanup, input/output credentials, both tools reaching the assessment
payload, and unchanged policy/advisory behavior. Provider/retrieval doubles in
offline tests are labeled separately from actual protocol and local-index runs.

[Task 15 evidence](../docs/evidence/week2-task-15.md) ·
[Task 16 readback](../docs/evidence/week2-task-16.md) ·
[Task 17 recall](../docs/evidence/week2-task-17.md) ·
[Task 18 browser proof](../docs/evidence/week2-task-18.md).

## Weeks 3–4 local continuation — 2026-10-31

The same launch now includes actual NeMo custom-action checks, versioned
query/retrieval/tool caches, correlated spans and bounded private metadata.
**Last request cache** shows actual reuse. **View traces and metrics** selects
the LangSmith tab, where the session dashboard remains collapsed by default.
Replies/undo/clear update or reset its browser-session metrics.
External model-request counts exclude local embedding/classifier work.

[Learning guide](../docs/week3-week4-learning.md) ·
[Local demo script](../docs/local-demo-script.md) ·
[Final local evidence](../docs/evidence/week4-task-34.md). No new provider
batch, public deployment, external telemetry or Slack delivery was performed
for this selected local completion. The original deployment/video requirement
and prior human acceptance remain separately pending.

## LangSmith trace showcase — 2026-11-04

The Admin/PIN trace panel is replaced by opt-in LangSmith browser traces and
private per-turn links. See [configuration and export boundaries](LANGSMITH.md).
The prior local trace/dashboard screenshots remain historical evidence, not
proof of this new integration.
