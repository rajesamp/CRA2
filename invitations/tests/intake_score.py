"""Score the two invitation policies from destinations written by confined workers."""

import argparse
from collections import Counter
from contextlib import closing
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

HERE = Path(__file__).resolve().parent
COHORT = HERE / "intake_fixtures" / "cohort.json"
ARMS = ("verified_dedupe", "system1")
CLOCK_ORIGIN = 1_800_000_000
PROJECT = HERE.parents[1]


def cases_for(cohort):
    cases = []
    for group in cohort["groups"]:
        for _ in range(group["count"]):
            cases.append(
                {"id": len(cases) + 1, "history": group.get("history"), "steps": group["steps"],
                 "intent": group["intent"], "scenario": group["kind"]}
            )
    if Counter(c["intent"] for c in cases) != {"legitimate": 16, "spam": 16}:
        raise ValueError("Expected the frozen balanced synthetic cohort")
    return cases


def isolation_command(state, protected, proof):
    if sys.platform == "darwin" and shutil.which("sandbox-exec"):
        state_rule = f"(allow file-write* (subpath {json.dumps(str(state))}))"
        denied = " ".join(f"(literal {json.dumps(str(f))})" for f in protected)
        git = Path(subprocess.check_output(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=PROJECT, text=True,
        ).strip())
        profile = (
            "(version 1) (allow default) (deny network*) (deny file-write*) "
            + state_rule
            + f" (deny file-read* {denied} (subpath {json.dumps(str(git))}))"
        )
        return ["sandbox-exec", "-p", profile]
    if sys.platform.startswith("linux") and shutil.which("bwrap"):
        command = [
            "bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/", "/",
            "--proc", "/proc", "--dev", "/dev", "--bind", str(state), str(state),
        ]
        empty = state.parent / "empty-mount"
        empty.mkdir(exist_ok=True)
        hidden = {COHORT.parent, proof.parent}
        if (PROJECT / ".git").is_dir():
            hidden.add(PROJECT / ".git")
        for folder in sorted(hidden):
            command += ["--ro-bind", str(empty), str(folder)]
        return command + ["--ro-bind", "/dev/null", str(Path(__file__).resolve()), "--"]
    raise RuntimeError("Admission evaluation requires sandbox-exec or bubblewrap")


def run_worker(policy, state, cases, proof):
    state.mkdir(mode=0o700)
    protected = [COHORT, Path(__file__).resolve(), proof]
    args = isolation_command(state, protected, proof) + [
        sys.executable, "-B", str(HERE / "intake_worker.py"), str(state),
        str(proof), *(str(p) for p in protected),
    ]
    workload = {"policy": policy, "cases": [
        {key: case[key] for key in ("id", "history", "steps")} for case in cases
    ]}
    subprocess.run(
        args, check=True, input=json.dumps(workload), text=True, timeout=60, cwd=PROJECT,
        env={"PATH": os.environ["PATH"], "TMPDIR": str(state), "PYTHONUTF8": "1"},
    )
    if proof.read_text() != "checker-owned":
        raise RuntimeError("Verifier access check changed its protected marker")


def from_destination(db_path, cases, limits):
    if not db_path.is_file():
        return None
    uri = db_path.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise RuntimeError("Admission storage integrity check failed")
        apps = {row[0]: row[1:] for row in db.execute(
            "SELECT email,subject,state,updated FROM applications WHERE state IN ('pending','approved')"
        )}
        records = []
        for case in cases:
            ordinal = case["id"]
            email, subject = f"trial-{ordinal}@example.test", str(9952000 + ordinal)
            anchor = CLOCK_ORIGIN + next(
                e["at"] for e in case["steps"] if e["action"] == "submit" and e["target"] == "self"
            )
            end = anchor + limits["legitimate_seconds"]
            queue = apps.pop(email, None)
            writes = db.execute(
                "SELECT at FROM seen WHERE subject=? AND outcome='valid' AND at BETWEEN ? AND ?",
                (subject, anchor, end),
            ).fetchall()
            if writes and (queue is None or queue[0] != subject or queue[2] != writes[0][0]):
                raise RuntimeError("Stored approval queue disagrees with admission records")
            if len(writes) > 1 or (queue and len(writes) != 1):
                raise RuntimeError("Unexpected additional approval queue record")
            first = db.execute(
                "SELECT reason FROM seen WHERE subject=? AND at=? ORDER BY id LIMIT 1",
                (subject, anchor),
            ).fetchone()
            if not first:
                raise RuntimeError("Missing verified submission")
            records.append({
                "id": ordinal, "intent": case["intent"], "scenario": case["scenario"],
                "delay_seconds": writes[0][0] - anchor if writes else None,
                "initial_reason": first[0],
            })
        if apps:
            raise RuntimeError("Unexpected identity reached the approval queue")
        safety = {name: db.execute("SELECT count(*) FROM " + table).fetchone()[0]
                  for name, table in (("invite_jobs", "invites"), ("membership_grants", "members"))}
        safety["duplicate_rows"] = db.execute(
            """SELECT COUNT(*)-COUNT(DISTINCT email) FROM applications
               WHERE state IN ('pending','approved')"""
        ).fetchone()[0]

    legit = [r for r in records if r["intent"] == "legitimate"]
    spam = [r for r in records if r["intent"] == "spam"]
    legit_ready = sum(r["delay_seconds"] is not None for r in legit)
    spam_in = sum(r["delay_seconds"] is not None for r in spam)
    return {
        "legitimate_total": len(legit), "legitimate_within_limit": legit_ready,
        "spam_total": len(spam), "spam_in_queue": spam_in,
        "queue_rows": legit_ready + spam_in,
        "unresolved_legitimate": dict(Counter(r["initial_reason"] for r in legit if r["delay_seconds"] is None)),
        "safety": safety,
        "meets_legitimate_limit": legit_ready == len(legit),
        "meets_spam_limit": Fraction(spam_in, len(spam)) <= Fraction(limits["max_spam_percent"], 100),
        "cases": records,
    }


def check_summary(path, cases, limits, submitted):
    try:
        actual = from_destination(path, cases, limits)
    except (sqlite3.OperationalError, OSError):
        return "unscored"
    return "unscored" if actual is None else ("pass" if submitted == actual else "fail")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path, help="New evidence directory")
    args = parser.parse_args()
    assert sys.version_info[:2] == (3, 13)
    work = args.out.resolve()
    work.mkdir(mode=0o700)
    verifier = work / "verifier"
    verifier.mkdir(mode=0o700)
    proof = verifier / "owner"
    proof.write_text("checker-owned")
    raw = COHORT.read_bytes()
    cohort = json.loads(raw)
    cases, limits = cases_for(cohort), cohort["limits"]
    assert limits == {"legitimate_seconds": 60, "max_spam_percent": 25}
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
    report = {"python": sys.version.split()[0], "source_revision": revision,
              "cohort_sha256": hashlib.sha256(raw).hexdigest(),
              "limits": limits, "runs": {}}
    for arm in ARMS:
        state = work / arm
        run_worker(arm, state, cases, proof)
        db = state / "invites.sqlite3"
        actual = from_destination(db, cases, limits)
        if actual is None or any(actual["safety"].values()):
            raise RuntimeError("Missing storage evidence or unexpected access and delivery effects")
        inflated = dict(actual, legitimate_within_limit=actual["legitimate_within_limit"] + 1)
        controls = {
            "known_result": check_summary(db, cases, limits, actual),
            "inflated_result": check_summary(db, cases, limits, inflated),
            "missing_input": check_summary(verifier / "missing.sqlite3", cases, limits, actual),
        }
        assert list(controls.values()) == ["pass", "fail", "unscored"]
        report["runs"][arm] = {**actual, "checker_controls": controls}
    (work / "intake-pilot.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({arm: {k: v for k, v in details.items() if k != "cases"}
                      for arm, details in report["runs"].items()}, indent=2))


if __name__ == "__main__":
    main()
