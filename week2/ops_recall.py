"""Deterministic, offline replay of a synthetic operational recall."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class RecallCheck:
    revision: str = "OR-001 v1"
    required_minutes: int = 5
    min_verification_arrivals_per_minute: int = 20


CHECK = RecallCheck()
WINDOWS = (
    ("Incident replay", "incident"),
    ("Remediation replay", "remediation"),
)
WINDOW_LABELS = {
    "incident": "2026-12-01, 12:00–12:05 UTC",
    "remediation": "2026-12-02, 12:00–12:05 UTC",
}


@dataclass(frozen=True)
class Minute:
    oldest_message_age_seconds: int
    cpu_percent_of_request: int
    arrivals: int


@dataclass(frozen=True)
class Observation:
    revision: str
    scaling: str
    freshness_seconds: int
    cpu_target: int | None
    minutes: tuple[Minute, ...]


def _valid_number(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def _has_signal(observation, attribute):
    return len(observation.minutes) == CHECK.required_minutes and all(
        _valid_number(getattr(sample, attribute)) for sample in observation.minutes
    )


def evaluate(observation):
    """Evaluate the incident pattern independently of remediation status."""
    if observation.scaling not in {"cpu-only", "queue-aware"}:
        return "Unknown", "Scaling policy is unavailable."
    if not _valid_number(observation.freshness_seconds) or observation.freshness_seconds == 0:
        return "Unknown", "The queue freshness objective is unavailable."
    if not _has_signal(observation, "oldest_message_age_seconds"):
        return "Unknown", f"Incomplete backlog-age telemetry. Need {CHECK.required_minutes} consecutive minute summaries."
    peak_age = max(sample.oldest_message_age_seconds for sample in observation.minutes)
    if observation.scaling == "queue-aware":
        return "Not matched", f"Queue-aware scaling falls outside the CPU-only pattern. Peak backlog age was {peak_age}s."
    if not _valid_number(observation.cpu_target) or observation.cpu_target == 0:
        return "Unknown", "The CPU scaling target is unavailable."
    if not _has_signal(observation, "cpu_percent_of_request"):
        return "Unknown", f"Incomplete CPU telemetry. Need {CHECK.required_minutes} consecutive minute summaries."

    breaches = sum(
        sample.oldest_message_age_seconds > observation.freshness_seconds
        and sample.cpu_percent_of_request < observation.cpu_target
        for sample in observation.minutes
    )
    reason = (f"{breaches}/{CHECK.required_minutes} minutes above the {observation.freshness_seconds}s "
              f"freshness objective while CPU was below {observation.cpu_target}%. Peak backlog age was {peak_age}s.")
    return ("Matched" if breaches == CHECK.required_minutes else "Not matched"), reason


def closure(before, after):
    """A clean detection window alone cannot close a previously matched finding."""
    if evaluate(before)[0] != "Matched":
        return "No prior match", "Nothing to verify for this recall."
    if before.revision == after.revision or after.scaling != "queue-aware":
        return "Open", "No new queue-aware workload revision was observed."
    if not _has_signal(after, "oldest_message_age_seconds") or not _has_signal(after, "arrivals"):
        return "Awaiting verification", "Need complete backlog-age and ingress telemetry."
    if after.freshness_seconds != before.freshness_seconds:
        return "Awaiting verification", "The freshness objective changed. Review the closure criteria before verifying."
    minimum = CHECK.min_verification_arrivals_per_minute
    min_arrivals = min(sample.arrivals for sample in after.minutes)
    if min_arrivals < minimum:
        return "Awaiting verification", f"Observed as few as {min_arrivals} arrivals/min. The check requires ≥{minimum}."
    peak_age = max(sample.oldest_message_age_seconds for sample in after.minutes)
    evidence = f"Peak backlog age was {peak_age}s against a {before.freshness_seconds}s objective at ≥{min_arrivals} arrivals/min."
    if peak_age > before.freshness_seconds:
        return "Open", evidence
    return "Verified fixed", evidence


@dataclass(frozen=True)
class ReplayWorkload:
    identity: str
    team: str
    incident: Observation
    remediation: Observation


def _snapshot(revision, scaling, ages, cpus, arrivals):
    return Observation(revision, scaling, 60, 70 if scaling == "cpu-only" else None,
                       tuple(Minute(age, cpu, rate) for age, cpu, rate in zip(ages, cpus, arrivals, strict=True)))


_payments_before = _snapshot("r17", "cpu-only", (72, 84, 96, 108, 125), (28, 33, 35, 29, 32), (30,) * 5)
_reporting_before = _snapshot("r08", "cpu-only", (61, 66, 81, 88, 94), (49, 46, 50, 51, 50), (26,) * 5)
_healthy = _snapshot("r12", "cpu-only", (20, 30, 41, 35, 29), (46, 41, 40, 48, 49), (27,) * 5)
_missing = _snapshot("r03", "cpu-only", (), (), ())
SAMPLE_WORKLOADS = (
    ReplayWorkload("commerce/payments-worker", "Payments", _payments_before,
                   _snapshot("r18", "queue-aware", (26, 35, 39, 37, 33), (52, 56, 55, 60, 57), (30,) * 5)),
    ReplayWorkload("analytics/reporting-worker", "Analytics", _reporting_before,
                   _snapshot("r09", "queue-aware", (0, 0, 1, 0, 0), (5, 5, 7, 4, 5), (0, 0, 1, 0, 0))),
    ReplayWorkload("commerce/email-worker", "Messaging", _healthy, _healthy),
    ReplayWorkload("batch/archive-worker", "Data Platform", _missing, _missing),
)


INTRO = """## OpsRecall

Find where a known incident pattern is already present across workloads.
CRA reviews proposed changes. OpsRecall starts with an incident and follows the evidence through verification.

**Synthetic replay · read-only.** No live cluster or monitoring data, model calls, notifications, or production changes.

**Sample incident · OR-001.** A CPU-only autoscaler did not scale a payments consumer as its message backlog aged.
The replay looks for the same pattern in other teams’ workloads.
"""


def render_replay(window):
    """Render the selected fixed replay. No request data enters Markdown."""
    if window not in ("incident", "remediation"):
        return "Select a sample replay window."
    follow_up = window == "remediation"
    rows, counts = [], {"Matched": 0, "Not matched": 0, "Unknown": 0}
    for workload in SAMPLE_WORKLOADS:
        observation = workload.remediation if follow_up else workload.incident
        result, evidence = evaluate(observation)
        counts[result] += 1
        if follow_up:
            state, detail = closure(workload.incident, observation)
            verification = f"**{state}** · {detail}"
        else:
            verification = "Open finding" if result == "Matched" else "—"
        rows.append(f"| `{workload.identity}` · `{observation.revision}` | {workload.team} | "
                    f"**{result}** · {evidence} | {verification} |")
    return "\n".join([
        f"**Sample evidence window** · {WINDOW_LABELS[window]} · Check `{CHECK.revision}`",
        "",
        f"**{len(rows)} workloads** · **{counts['Matched']} matched** · "
        f"**{counts['Not matched']} not matched** · **{counts['Unknown']} unknown**",
        "",
        "| Workload · revision | Owner | Evaluation · evidence | Finding / verification |",
        "| --- | --- | --- | --- |",
        *rows,
        "",
        "Missing telemetry means unknown. A clean evaluation does not close a previous match. "
        "Verification requires the new queue-aware revision to keep backlog age within the original objective "
        f"for {CHECK.required_minutes} minutes at a minimum of {CHECK.min_verification_arrivals_per_minute} arrivals/min.",
    ])
