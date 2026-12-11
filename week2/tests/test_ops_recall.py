from dataclasses import replace

import pytest

from week2 import ops_recall as recall


def test_fixture_finds_cross_team_match_and_keeps_unknown_distinct():
    results = [(item.team, recall.evaluate(item.incident)[0]) for item in recall.SAMPLE_WORKLOADS]
    assert results == [
        ("Payments", "Matched"), ("Analytics", "Matched"),
        ("Messaging", "Not matched"), ("Data Platform", "Unknown"),
    ]


@pytest.mark.parametrize("missing", ["cpu_target", "freshness_seconds"])
def test_missing_threshold_is_unknown(missing):
    before = recall.SAMPLE_WORKLOADS[0].incident
    assert recall.evaluate(replace(before, **{missing: None}))[0] == "Unknown"


def test_partial_or_invalid_telemetry_is_unknown():
    before = recall.SAMPLE_WORKLOADS[0].incident
    assert recall.evaluate(replace(before, minutes=before.minutes[:-1]))[0] == "Unknown"
    invalid = replace(before.minutes[0], cpu_percent_of_request=float("nan"))
    assert recall.evaluate(replace(before, minutes=(invalid, *before.minutes[1:])))[0] == "Unknown"


def test_boundaries_require_backlog_above_and_cpu_below_thresholds():
    before = recall.SAMPLE_WORKLOADS[0].incident
    for field, value in [("oldest_message_age_seconds", 60), ("cpu_percent_of_request", 70)]:
        sample = replace(before.minutes[0], **{field: value})
        assert recall.evaluate(replace(before, minutes=(sample, *before.minutes[1:])))[0] == "Not matched"


def test_follow_up_separates_detection_from_verified_closure():
    after_load, after_quiet, healthy, _ = recall.SAMPLE_WORKLOADS
    assert recall.evaluate(after_load.remediation)[0] == "Not matched"
    assert recall.evaluate(after_quiet.remediation)[0] == "Not matched"
    assert recall.closure(after_load.incident, after_load.remediation)[0] == "Verified fixed"
    assert recall.closure(after_quiet.incident, after_quiet.remediation)[0] == "Awaiting verification"
    assert recall.closure(healthy.incident, healthy.remediation)[0] == "No prior match"


def test_verification_requires_new_revision_unchanged_objective_and_sufficient_signals():
    item = recall.SAMPLE_WORKLOADS[0]
    for changed, expected in [
        (replace(item.remediation, revision=item.incident.revision), "Open"),
        (replace(item.remediation, scaling="cpu-only"), "Open"),
        (replace(item.remediation, freshness_seconds=120), "Awaiting verification"),
        (replace(item.remediation, minutes=item.remediation.minutes[:-1]), "Awaiting verification"),
        (replace(item.remediation, minutes=(replace(item.remediation.minutes[0], oldest_message_age_seconds=61),
                                            *item.remediation.minutes[1:])), "Open"),
    ]:
        assert recall.closure(item.incident, changed)[0] == expected


def test_render_shows_auditable_window_and_ignores_unknown_input():
    initial = recall.render_replay("incident")
    assert "2 matched" in initial and "1 unknown" in initial
    assert "OR-001 v1" in initial and "12:00–12:05 UTC" in initial
    assert "Verified fixed" not in initial
    follow_up = recall.render_replay("remediation")
    assert "**Verified fixed**" in follow_up and "**Awaiting verification**" in follow_up
    assert "39s against a 60s objective at ≥30 arrivals/min" in follow_up
    assert "0 arrivals/min. The check requires ≥20." in follow_up
    assert "arbitrary" not in recall.render_replay("arbitrary")
