"""Task 18: local Gradio chat with actual MCP calls and recalled policy trace."""

import argparse
import hashlib
from datetime import datetime, timezone
from time import perf_counter
from inspect import signature, unwrap
from functools import wraps
import os
from pathlib import Path
from uuid import uuid4

# Local runs use the workspace; containers provide a writable temporary path.
os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
os.environ.setdefault("GRADIO_TEMP_DIR", str(Path(__file__).with_name(".local") / "gradio"))

import gradio as gr

from cra2.secrets import configure_sdk_logging
from cra2.advisor import ADVISORY, LEVELS, _inline, CATALOG
from week1.responses import guard
from week2.memory import MemoryStore
from week2.preferences import parse_command
from week2.workflow import load_copy, respond
from week2.abuse import AbuseGate
from week2.capacity import Busy, CapacityUnavailable, MAX_WAITING, QueuedReview, REVIEW_GROUP
from week2.capacity_chat import CapacityChat
from week2 import ops_recall, recovery_view
from week2.owner_audit import OwnerAuditStore
from week2.presence import principal_from_request
from week2.guardrail_activity import (SessionActivity, admission_event, record_activity,
                                     clear_activity, recovery_stages, CSS as GUARDRAIL_CSS)
from week2.presentation import freeze_window_summary, review_summary
from week2.welcome import INTRO, ROADMAP, CSS, LOCAL_IDENTITY, EXAMPLE
from week2.incident_rollback import (CHANGE_TYPES, CHECK_VALUES, RECONCILIATION_VALUES,
                                    guarded_analyze, render as render_recovery, EMPTY as RECOVERY_EMPTY,
                                    CSS as RECOVERY_CSS)
from week3.cache import WorkflowCaches
from week4.telemetry import TelemetryStore, TelemetryUnavailable
from week4.dashboard import dashboard_view
from week4.langsmith_tracing import EXPORTER, Settings, safe_url

HOST_CACHES = WorkflowCaches()

TRACE_FIELDS = (
    "status", "request_id", "session_id", "orchestration", "memory", "events",
    "retrieved", "provider_used", "request_attempted", "risk_floor",
    "assessment_tool_citations", "source_scope", "model", "tokens", "groq_ms",
    "assessment", "response_details", "turn", "review_mode", "question", "topic",
    "rails", "admission",
    "support", "approval_declined",
    "cache",
    "spans", "duration_ms", "transport", "mcp", "telemetry_status",
    "langsmith",
)
EMPTY_TRACE = "Run a query to inspect its supporting evidence and execution details."
MAX_TRACES = 50


def cache_badge(trace):
    lookups = trace.get("cache", [])
    hits = sum(e.get("outcome") == "hit" for e in lookups)
    misses = sum(e.get("outcome") == "miss" for e in lookups)
    state = "mixed" if hits and misses else "hit" if hits else "miss" if misses else "not used"
    counts = f" · {hits} reused / {hits + misses} lookups" if lookups else ""
    return f"**Last request cache: {state}**{counts}"


def project_trace(trace):
    result = {key: trace[key] for key in TRACE_FIELDS if key in trace}
    guard(result)
    return result


def trace_summary(trace):
    heading = f"Turn #{trace['turn']} · Actual execution" if "turn" in trace else "Actual execution"
    lines = [f"### {heading}", f"Status: **{trace.get('status', 'unavailable')}**",
             f"Orchestration: {trace.get('orchestration', 'unavailable')}"]
    if "review_mode" in trace:
        lines.append(f"Review mode: **{trace['review_mode']}**")
    if "question" in trace:
        lines.append("Question: " + _inline(trace["question"]))
    memory = trace.get("memory", {})
    lines.append("\n### Team preferences")
    lines.append(f"Memory: **{memory.get('status', 'not_accessed')}**")
    record = memory.get("record")
    if record:
        effective = memory["effective_policy"]
        lines += [f"Remembered high-risk flag: **{str(record['high_risk']).lower()}**",
                  f"Effective high-risk policy: **{str(effective['effective']['high_risk']).lower()}**",
                  f"Source: `{effective['sources']['high_risk']}`"]
        if effective["conflicts"]:
            lines.append("Configured policy takes precedence; see conflict details below.")
        if record["freeze_notes"]:
            lines.append("Freeze-policy note recalled as unverified policy text; see details.")
    lines.append("\n### MCP tool calls")
    calls = [event for event in trace.get("events", []) if event.get("event") == "tool_result"]
    for event in calls:
        result = event["output"]
        lines.append(f"- `{event['tool']}({event['input']['service_name']})` → **{result['status']}**")
        if result["status"] == "ok":
            if "health" in result:
                freeze = freeze_window_summary(result["freeze_window"]["reported_active"])
                lines.append(f"  Recorded health: {result['health']}. Freeze window · {freeze}")
            else:
                lines.append("  Direct dependencies: " + (", ".join(result["dependencies"]["direct"]) or "[]"))
        else:
            lines.append(f"  Protected error: `{result['error']['code']}`")
    if not calls:
        lines.append("No tool result was returned for this request.")
    reused = [e for e in trace.get("events", []) if e.get("event") == "cache_result"]
    if reused:
        lines.append("\n### Reused tool evidence")
        for event in reused:
            lines.append(f"- `{event['tool']}` · validated cache reuse; no new MCP call.")
    if trace.get("rails"):
        lines.append("\n### Guardrail checks")
        for event in trace["rails"]:
            lines.append(f"- {event['stage']}: **{event['outcome']}** ({event['engine']}).")
    lines.append("\n**Synthetic snapshots · freshness unknown · human decision required.**")
    return "\n\n".join(lines)


def chat_response(answer, trace):
    """Present outcomes from structured execution facts, never parse diagnostic prose."""
    try:
        copy = load_copy()
    except (OSError, ValueError):
        return "The request could not be assessed. No risk rating is assigned.\n\n" + ADVISORY
    key = "chat_" + trace.get("status", "unavailable")
    if key not in copy:
        return answer
    if trace.get("status") == "assessed":
        level = trace.get("assessment", {}).get("risk_level")
        if level not in LEVELS:
            return copy["chat_unavailable"] + "\n\n" + ADVISORY
        text = copy[key].format(level=level.upper())
    else:
        text = copy[key]
    if trace.get("status") in {"assessed", "evidence_only"}:
        text = "\n\n".join([text, *review_summary(trace, copy)])
    if trace.get("approval_declined"):
        text = copy["approval_continuation"] + "\n\n" + text
    if trace.get("support", {}).get("status") == "unsupported":
        text += "\n\n" + copy["unsupported_mechanism"]
    return text + "\n\n" + ADVISORY


def local_telemetry(memory_store):
    host_store = getattr(memory_store, "store", memory_store)
    path = Path(getattr(host_store, "path", Path(__file__).with_name(".local") / "team-memory.sqlite3"))
    return TelemetryStore(path.parent / "telemetry" / "requests.sqlite3")


def callback_id(request, operation):
    state = getattr(getattr(request, "request", None), "state", None)
    seed = getattr(state, "cra2_review_seed", None)
    return hashlib.sha256((operation + seed).encode()).hexdigest()[:32] if seed else uuid4().hex


def ui_reply(message, history, mode, session_id, *, memory_store=None, transport="browser",
             telemetry_store=None, request_id=None, dry_run_owner=False):
    if telemetry_store is None:
        telemetry_store = local_telemetry(memory_store)
    answer, trace = respond(message, history, mode, session_id=session_id, memory_store=memory_store, caches=HOST_CACHES,
        telemetry_store=telemetry_store, transport=transport, request_id=request_id, dry_run_owner=dry_run_owner)
    turn = 1 + sum(1 for item in (history or []) if isinstance(item, dict) and item.get("role") == "user")
    question = message if trace.get("status") != "unavailable" and isinstance(message, str) and 0 < len(message) <= 4000 else "Input withheld"
    review_mode = mode if mode in ("Local evidence only", "Groq assessment") else "Unavailable"
    projected = project_trace(dict(trace, response_details=answer, turn=turn, review_mode=review_mode, question=question))
    answer = chat_response(answer, projected)
    summary = trace_summary(projected)
    guard([answer, summary, projected])
    return answer, summary, projected


def retain_trace(traces, trace):
    """Keep bounded session snapshots; retry/branch replaces the same or later turns."""
    projected = project_trace(trace)
    earlier = [item for item in traces if item["turn"] < projected["turn"]]
    return (earlier + [projected])[-MAX_TRACES:]


def trace_choices(traces):
    return [(f"Turn #{item['turn']} · {item['review_mode']}", item["turn"]) for item in traces]


def select_trace(turn, traces):
    """Viewing a snapshot never invokes the workflow or rereads team memory."""
    trace = next((item for item in traces if item["turn"] == turn), None)
    if trace is None:
        return EMPTY_TRACE, {}, "", gr.update(label="Agent trace", open=False)
    label = f"Agent trace · Turn #{trace['turn']} · {trace['review_mode']}"
    return trace_summary(trace), trace, trace.get("response_details", ""), gr.update(label=label, open=True)


def langsmith_view(turn=None, traces=None):
    """Only links and protected upload status reach the browser, never trace data."""
    trace = next((t for t in (traces or []) if t.get("turn") == turn), None)
    status = EXPORTER.status(trace) if trace else {"status": "not_configured"}
    if trace is None:
        try:
            if Settings.read() is not None:
                status = {"status": "ready"}
        except ValueError:
            status = {"status": "unavailable"}
    messages = {
        "not_configured": "LangSmith tracing is off. Session metrics are available below.",
        "ready": "Tracing is configured. Ask a question to create a trace.",
        "queued": "Uploading this turn to LangSmith…",
        "resolving_link": "Trace submitted to LangSmith. Resolving its private link…",
        "submitted": "Trace submitted to LangSmith. Sign in to your LangSmith workspace to view it.",
        "unavailable": "Trace upload is unavailable. Check the local LangSmith configuration. Your assessment is unaffected.",
        "queue_full": "Trace upload was skipped because the upload queue is full. Your assessment is unaffected.",
        "expired": "Local upload status has expired. Open LangSmith to find this conversation's traces.",
    }
    text = messages.get(status.get("status"), "No LangSmith trace is available for this turn.")
    if trace:
        mode = trace.get("review_mode") if trace.get("review_mode") in {"Local evidence only", "Groq assessment"} else "Unavailable"
        text = f"**Turn #{int(trace['turn'])} · {mode}**\n\n" + text
    url = safe_url(status.get("url"))
    if url:
        text += f"\n\n[Open this trace in LangSmith]({url})"
    text += "\n\n[Open LangSmith](https://smith.langchain.com) · Execution facts only; question text, prompts and private notes are excluded."
    return text, gr.update(active=status.get("status") in {"queued", "resolving_link"})


def protected_reply(history, mode, session_id, *, transport="browser"):
    answer = "That request was blocked. Please try again after the temporary pause."
    trace = project_trace({"status": "security_blocked", "request_id": uuid4().hex,
        "session_id": session_id, "turn": 1 + sum(1 for item in (history or []) if isinstance(item, dict) and item.get("role") == "user"),
        "review_mode": mode if mode in ("Local evidence only", "Groq assessment") else "Unavailable",
        "question": "Request withheld", "response_details": answer, "orchestration": "not_started",
        "memory": {"status": "not_accessed"}, "retrieved": [], "events": [],
        "provider_used": False, "request_attempted": False, "transport":transport,
        "mcp":{"attempted":0,"failed":0,"status":"not_accessed"}})
    return answer, trace_summary(trace), trace


def guarded_ui_reply(message, history, mode, session_id, *, gate, client, memory_store=None, transport="browser",
                     telemetry_store=None, request_id=None, dry_run_owner=False):
    admission = gate.admit(message, client)
    if admission["blocked"]:
        result = protected_reply(history, mode, session_id,transport=transport)
        if (admission.get("reason") == "unavailable" and not admission.get("cooldown")
                and isinstance(message, str) and len(message) <= 4000 and parse_command(message)):
            answer = "Preference was not changed by this attempt. The admission check is unavailable."
            result[2]["response_details"] = answer
            result = answer, result[1], result[2]
    else:
        result = ui_reply(message, history, mode, session_id, memory_store=memory_store, transport=transport,
                      telemetry_store=telemetry_store, request_id=request_id, dry_run_owner=dry_run_owner)
    if result[2]["status"] == "out_of_scope":
        if not gate.record_out_of_scope(message, client, admission["verdict"]):
            result = protected_reply(history, mode, session_id,transport=transport)
            admission = {"blocked": True, "reason": "unavailable"}
    result[2]["admission"] = admission_event(admission)
    return result


def cooldown_view(gate, client):
    seconds, reason = gate.remaining(client)
    if reason == "adversarial":
        text = f"Adversary actions noted. Chat blocked for {seconds} secs."
    elif reason == "sensitive":
        text = f"Sensitive input blocked. Chat paused for {seconds} secs."
    else:
        text = f"Security check unavailable. Chat paused for {seconds} secs."
    markup = '<div role="alert" aria-live="polite" style="min-height:490px;display:flex;align-items:center;justify-content:center;text-align:center;font-size:1.4rem;font-weight:600;padding:2rem">' + text + '</div>'
    return gr.update(value=markup if seconds else "", visible=bool(seconds)), gr.update(visible=not seconds), gr.update(active=bool(seconds))


def request_client(request):
    host = request.client.host if request is not None and request.client is not None else None
    if not isinstance(host, str) or not host or len(host) > 200:
        raise ValueError("Trusted client identity unavailable")
    return host


def build_app(*, memory_store=None, abuse_gate=None, identity_resolver=None, memory_resolver=None,
              telemetry_store=None, identity_view=None, local_capacity=None):
    configure_sdk_logging()
    if memory_resolver is not None and (identity_resolver is None or memory_store is not None or telemetry_store is None):
        raise ValueError("Cloud storage requires a verified identity and explicit telemetry store")
    store = MemoryStore() if memory_store is None and memory_resolver is None else memory_store
    if telemetry_store is None:
        telemetry_store = local_telemetry(store)
    gate = AbuseGate() if abuse_gate is None else abuse_gate
    identity = identity_resolver or request_client
    chat_interface = CapacityChat if local_capacity is not None else gr.ChatInterface

    def metered(operation):
        def decorate(fn):
            if local_capacity is None:
                return fn
            parameters = signature(fn)
            @wraps(fn)
            def wrapped(*args, **kwargs):
                request = parameters.bind(*args, **kwargs).arguments["request"]
                state = request.request.state
                handoff = getattr(state, "cra2_queued_review", None)
                if getattr(state, "cra2_direct_review", None) == operation:
                    return fn(*args, **kwargs)
                if not isinstance(handoff, QueuedReview):
                    raise gr.Error("Review capacity is temporarily unavailable.", print_exception=False)
                try:
                    return handoff.run(operation, request, lambda: fn(*args, **kwargs))
                except Busy as error:
                    raise gr.Error(f"{error} Retry in {error.retry_after} seconds.", print_exception=False) from None
                except CapacityUnavailable:
                    raise gr.Error("Review capacity is temporarily unavailable.", print_exception=False) from None
            return wrapped
        return decorate

    @metered("chat")
    def reply(message, history, mode, session_id, traces, request: gr.Request, activity=None):
        client = identity(request)
        try:
            dry_run_owner = principal_from_request(request).is_owner
        except ValueError:
            dry_run_owner = False
        memory = memory_resolver(client) if memory_resolver is not None else store
        answer, _, trace = guarded_ui_reply(message, history, mode, session_id, gate=gate, client=client,
                                           memory_store=memory, telemetry_store=telemetry_store, request_id=callback_id(request, "chat"),
                                           dry_run_owner=dry_run_owner)
        updated = retain_trace(traces, trace)
        display, poll = langsmith_view(trace["turn"], updated)
        choices = gr.update(choices=trace_choices(updated), value=trace["turn"], interactive=True)
        return answer, display, updated, choices, *cooldown_view(gate, client), cache_badge(trace), dashboard_view(updated,True), poll, *record_activity(activity, "chat", trace)

    def cooldown(request: gr.Request):
        try:
            return cooldown_view(gate, identity(request))
        except (ValueError, AttributeError):
            return gr.update(value="Security check unavailable.", visible=True), gr.update(visible=False), gr.update(active=False)

    def show_identity(request: gr.Request):
        return identity_view(request) if identity_view is not None else LOCAL_IDENTITY

    @metered("recovery")
    def recovery(service, kind, summary, plan, compatibility, rehearsal, reconciliation, request: gr.Request, activity=None):
        started = perf_counter()
        review = callback_id(request, "recovery")
        try:
            client = identity(request)
        except (ValueError, AttributeError):
            return recovery_view.delivery(render_recovery(RECOVERY_EMPTY), request), *record_activity(activity, "recovery", RECOVERY_EMPTY)
        html, report = guarded_analyze((service, kind, summary, plan, compatibility, rehearsal, reconciliation),
                                      gate=gate, client=client, review_id=review)
        report = dict(report, request_id=review, operation="recovery",
                      duration_ms=round((perf_counter() - started) * 1000, 3),
                      created_at=datetime.now(timezone.utc).isoformat())
        if report["status"] == "ok" and any(s["outcome"] != "allow" for s in recovery_stages(report)):
            report["status"] = "unavailable"
            html = render_recovery(RECOVERY_EMPTY)
        try:
            telemetry_store.write(report)
        except TelemetryUnavailable:
            report["telemetry_status"] = "unavailable"
            if report["status"] == "ok":
                html = render_recovery({"status": "unavailable", "message":
                    "The review record could not be confirmed. No recovery conclusion is available."})
        return recovery_view.delivery(html, request), *record_activity(activity, "recovery", report)

    def reset_trace():
        display, poll = langsmith_view()
        return display, [], gr.update(choices=[], value=None, interactive=False), "**Last request cache:** no lookup yet", "", poll, uuid4().hex

    def undo_trace(traces):
        updated = traces[:-1]
        turn = updated[-1]["turn"] if updated else None
        display, poll = langsmith_view(turn, updated)
        choices = gr.update(choices=trace_choices(updated), value=turn, interactive=bool(updated))
        return display, updated, choices, cache_badge(updated[-1]) if updated else "**Last request cache:** no lookup yet", dashboard_view(updated,True), poll

    with gr.Blocks(title="CRA2 · Change risk advisor", analytics_enabled=False) as demo:
        gr.Markdown("### CRA · Change Risk Advisor")
        if local_capacity is not None:
            gr.HTML('<p id="cra2-capacity-message" role="alert" hidden></p>', js_on_load=None)
        session_id = gr.State(value=lambda: uuid4().hex)
        trace_history = gr.State(value=[])
        guardrail_state = gr.State(value=SessionActivity())
        timer = gr.Timer(value=.5, active=False)
        trace_timer = gr.Timer(value=2, active=False)
        with gr.Tabs(selected="welcome") as app_tabs:
            with gr.Tab("Welcome", id="welcome"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=3, min_width=300):
                        gr.HTML(INTRO, css_template=CSS, js_on_load=None)
                        start_review = gr.Button("Start a change review →", variant="primary", size="lg")
                    with gr.Column(scale=1, min_width=240):
                        identity_display = gr.HTML(LOCAL_IDENTITY if identity_view is None else
                            '<section class="cra-presence"><h2>Logged in users</h2><p>Loading verified identity…</p></section>',
                            css_template=CSS, js_on_load=None, elem_id="logged-in-users")
                        identity_refresh = gr.Button("Refresh users", size="sm")
                        gr.Markdown(f"**Try a review**\n\n“{EXAMPLE}”\n\n"
                                    "Keep credentials and sensitive production data out of CRA.")
                gr.HTML(ROADMAP, css_template=CSS, js_on_load=None)
            with gr.Tab("Change Risk Advisor", id="review"):
                with gr.Column() as conversation:
                    mode = gr.State(value="Local evidence only")
            with gr.Tab("Incidents & rollback", id="recovery"):
                gr.Markdown("## Incident history & rollback analysis\n\n"
                            "**Prototype · bundled records only.** Find related incidents, inspect potential caller exposure "
                            "and identify recovery evidence gaps. All form answers are unverified declarations. "
                            "This workspace cannot execute a rollback or approve a deployment.")
                with gr.Column(elem_classes=["cra2-recovery-field"]):
                    with gr.Row():
                        recovery_service = gr.Dropdown(choices=sorted(CATALOG),
                                                      value="inventory-service", label="Service")
                        recovery_kind = gr.Dropdown(choices=list(CHANGE_TYPES), value="Schema migration", label="Change type")
                    recovery_summary = gr.Textbox(label="Proposed change", lines=2, max_length=2000,
                        value="Rename the stock column and update order-service readers.")
                    recovery_plan = gr.Textbox(label="Proposed rollback plan", lines=2, max_length=1500,
                        placeholder="Prior artifact/configuration, recovery trigger, responsible owner and stop conditions")
                    with gr.Row():
                        recovery_compatibility = gr.Dropdown(choices=list(CHECK_VALUES), value="Unknown", label="Previous version compatibility")
                        recovery_rehearsal = gr.Dropdown(choices=list(CHECK_VALUES), value="Unknown", label="Recovery rehearsal")
                        recovery_reconciliation = gr.Dropdown(choices=list(RECONCILIATION_VALUES), value="Unknown", label="State and side-effect reconciliation")
                recovery_run = gr.Button("Analyze recorded evidence", variant="primary")
                recovery_receipt = gr.Textbox(visible=False)
                gr.HTML(recovery_view.VIEW, css_template=RECOVERY_CSS, js_on_load=None, elem_id="recovery-report")
            with gr.Tab("OpsRecall", id="opsrecall"):
                gr.Markdown(ops_recall.INTRO)
                recall_window = gr.Radio(
                    choices=list(ops_recall.WINDOWS), value="incident", label="Evidence window",
                    elem_id="opsrecall-window",
                )
                recall_report = gr.Markdown(ops_recall.render_replay("incident"), elem_id="opsrecall-report")
                recall_window.input(
                    ops_recall.render_replay, inputs=recall_window, outputs=recall_report,
                    queue=False, api_name="opsrecall_replay", api_visibility="private",
                )
            with gr.Tab("Guardrail activity", id="guardrails"):
                guardrail_display = gr.HTML(SessionActivity().html(), css_template=GUARDRAIL_CSS,
                                            js_on_load=None, elem_id="guardrail-activity")
                guardrail_clear = gr.Button("Clear session activity", size="sm")
                gr.Markdown("Clearing this view does not clear security pauses or private audit records.")
            with gr.Tab("LangSmith",id="langsmith"):
                gr.Markdown("## LangSmith traces")
                turn_selector = gr.Dropdown(label="Trace turn", choices=[], value=None,
                    interactive=False, allow_custom_value=False, elem_id="agent-trace-turns",
                    info="Select a turn to open its LangSmith trace. Uploads require local configuration.")
                trace_display = gr.Markdown(langsmith_view()[0], elem_id="langsmith-trace")
                trace_refresh = gr.Button("Refresh trace status")
                with gr.Accordion("Session metrics", open=False):
                    dashboard_refresh = gr.Button("Refresh run dashboard")
                    dashboard = gr.Markdown("Run a query to view this session's metrics.",elem_id="run-dashboard")
        with conversation:
            cache_status = gr.Markdown("**Last request cache:** no lookup yet", elem_id="cache-status")
            notice = gr.HTML(visible=False, elem_id="security-notice")
            with gr.Group(elem_id="chat-controls") as controls:
                chatbot = gr.Chatbot(label="CRA2 conversation", height=490, elem_id="agent-chat")
                chat_interface(reply, chatbot=chatbot, additional_inputs=[mode, session_id, trace_history, guardrail_state],
                    additional_outputs=[trace_display, trace_history, turn_selector, notice, controls, timer, cache_status, dashboard, trace_timer, guardrail_state, guardrail_display], save_history=False, cache_examples=False,
                    flagging_mode="never", api_visibility="private", api_name="ui_response", concurrency_limit=1,
                    description="Name the service and describe the proposed change. Never enter credentials.",
                    analytics_enabled=False)
            chatbot.clear(reset_trace, outputs=[trace_display, trace_history, turn_selector, cache_status, dashboard, trace_timer, session_id], queue=False, api_visibility="private")
            chatbot.undo(undo_trace, inputs=[trace_history], outputs=[trace_display, trace_history, turn_selector, cache_status, dashboard, trace_timer], queue=False, api_visibility="private")
            gr.Markdown("Ask **What is this app?**, **What services do you support?**, or **How do I get started?** View execution traces in the **LangSmith** tab.")
            audit_notice = ("Flagged requests are logged as private audit events."
                            if memory_resolver is not None else
                            "Out-of-scope questions and flagged requests are recorded privately for app-owner review.")
            gr.Markdown(audit_notice)
            open_dashboard = gr.Button("View traces and metrics")
        open_dashboard.click(lambda: gr.Tabs(selected="langsmith"),outputs=app_tabs,queue=False,api_visibility="private")
        start_review.click(lambda: gr.Tabs(selected="review"), outputs=app_tabs, queue=False, api_visibility="private")
        identity_refresh.click(show_identity, outputs=identity_display, queue=False, api_visibility="private")
        recovery_fields = [recovery_service, recovery_kind, recovery_summary, recovery_plan,
                           recovery_compatibility, recovery_rehearsal, recovery_reconciliation]
        recovery_receipt.change(None, inputs=recovery_receipt, outputs=None,
                                js="value => window.cra2Recovery.deliver(value)", queue=False,
                                api_name="apply_recovery_receipt", api_visibility="private")
        recovery_run.click(recovery, inputs=[*recovery_fields, guardrail_state],
            outputs=[recovery_receipt, guardrail_state, guardrail_display], api_visibility="private", concurrency_limit=1,
            js=recovery_view.submit_js(local_capacity is not None))
        guardrail_clear.click(clear_activity, inputs=guardrail_state, outputs=[guardrail_state, guardrail_display],
                              queue=False, api_visibility="private")
        demo.load(show_identity, outputs=identity_display, queue=False, api_visibility="private")
        dashboard_refresh.click(lambda traces: dashboard_view(traces, True),inputs=[trace_history],outputs=dashboard,queue=False,api_visibility="private")
        for event in (trace_refresh.click, turn_selector.input, trace_timer.tick):
            event(langsmith_view, inputs=[turn_selector, trace_history], outputs=[trace_display, trace_timer], queue=False, api_visibility="private")
        timer.tick(cooldown, outputs=[notice, controls, timer], queue=False, api_visibility="private")
        demo.load(cooldown, outputs=[notice, controls, timer], queue=False, api_visibility="private")
    # ChatInterface generates separate wrappers for the UI and named API.
    # Match the original callback so submit, retry and option selection join
    # the same execution group as recovery, independent of their function IDs.
    for binding in demo.fns.values():
        if binding.fn and unwrap(binding.fn) in (unwrap(reply), unwrap(recovery)):
            binding.concurrency_id = REVIEW_GROUP
        elif local_capacity is not None and any(event == "load" for _, event in binding.targets):
            # Session initialization and the identity view must work even when
            # both long-lived browser connections are occupied.
            binding.queue = False
    return demo.queue(max_size=MAX_WAITING)


def main(argv=None):
    if os.environ.get("K_SERVICE"):
        raise RuntimeError("Cloud Run requires the authenticated week2.cloud_app entrypoint")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1",
        help="Use 0.0.0.0 explicitly when running behind the deployment's authentication gateway")
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "7862"))
    parser.add_argument("--memory-file", type=Path, help="Trusted host configuration; must be inside CRA2 or /tmp")
    parser.add_argument("--audit-file", type=Path, help="Trusted owner-only audit path inside CRA2 or /tmp")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    # Forwarded headers must not spoof cooldown identity. Cloud authentication
    # and verified principal identity are separate deployment requirements.
    os.environ["FORWARDED_ALLOW_IPS"] = ""
    store = MemoryStore() if args.memory_file is None else MemoryStore(args.memory_file)
    root = Path(__file__).resolve().parents[1]
    blocked = [str(root)]
    selected = os.environ.get("CRA2_ENV_FILE")
    if selected:
        blocked.append(str(Path(selected).expanduser().resolve()))
    gate = AbuseGate(store=OwnerAuditStore(args.audit_file)) if args.audit_file is not None else None
    build_app(memory_store=store, abuse_gate=gate).launch(server_name=args.host, server_port=args.port, head=recovery_view.HEAD,
        theme=gr.themes.Soft(primary_hue="teal", neutral_hue="slate"),
        share=False, inbrowser=False, blocked_paths=blocked, show_error=False,
        enable_monitoring=False, run_history=False, mcp_server=False,
        footer_links=[], max_file_size="1mb")


if __name__ == "__main__":
    main()
