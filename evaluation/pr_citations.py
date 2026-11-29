"""Verify one registered file in an offline CRA2 PR recording. No network or code execution."""
import ast
import hashlib
import json
import re

from cra2 import config
from week2.dry_run import SOURCE_ID, TARGETS, payment_precedent, timing_argument


REPOSITORY = "rajesamp/CRA2"
DATA_REVISION = "591815c0db63996d4ba135cea0cf37a65629e6bf"
INCIDENT_BLOB = "aedc9192769aee540c88c878587ce560cc29ec76"
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?")


def blob_id(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def validated_lines(version, revision):
    data = version["source"].encode("utf-8")
    if (version["revision"] != revision or version["path"] != SOURCE_ID
            or version["mode"] not in {"100644", "100755"} or version["blob"] != blob_id(data)
            or len(data) > 256 * 1024 or b"\r" in data or (data and not data.endswith(b"\n"))):
        raise ValueError("Unverified file version")
    return version["source"].split("\n")[:-1]


def changed_lines(patch, before, after):
    """Check every hunk and every unchanged gap against both full LF-terminated blobs."""
    rows = patch.removesuffix("\n").split("\n")
    i = old = new = 0
    removed, added = set(), set()
    while i < len(rows):
        header = HUNK.fullmatch(rows[i])
        if header is None:
            raise ValueError("Invalid hunk header")
        old_start, old_count, new_start, new_count = header.groups()
        old_count, new_count = int(old_count or 1), int(new_count or 1)
        # A zero-length range starts just after the numbered line.
        old_start = int(old_start) - 1 if old_count else int(old_start)
        new_start = int(new_start) - 1 if new_count else int(new_start)
        if not (old <= old_start <= len(before) and new <= new_start <= len(after)
                and before[old:old_start] == after[new:new_start]):
            raise ValueError("Unverified gap between hunks")
        old, new = old_start, new_start
        i += 1
        while i < len(rows) and not rows[i].startswith("@@"):
            sign, text = rows[i][:1], rows[i][1:]
            if sign not in {" ", "+", "-"}:
                raise ValueError("Invalid or unsupported hunk line")
            if sign != "+":
                if old >= len(before) or before[old] != text:
                    raise ValueError("Hunk differs from merge-base blob")
                old += 1
                if sign == "-":
                    removed.add(old)
            if sign != "-":
                if new >= len(after) or after[new] != text:
                    raise ValueError("Hunk differs from head blob")
                new += 1
                if sign == "+":
                    added.add(new)
            i += 1
        if old != old_start + old_count or new != new_start + new_count:
            raise ValueError("Incomplete hunk")
    if before[old:] != after[new:]:
        raise ValueError("Incomplete diff")
    return removed, added


def cite(version, literal, lines, published):
    line = literal.lineno
    revision = version["revision"]
    return {"revision": revision, "path": SOURCE_ID, "line": line,
            "source_line": lines[line - 1], "value_ms": literal.value,
            "url": f"https://github.com/{REPOSITORY}/blob/{revision}/{SOURCE_ID}#L{line}" if published else None}


def incident_citation():
    # This release's canonical JSON contains one complete incident per line.
    try:
        data = (config.DATA_DIR / "incidents.json").read_bytes()
    except FileNotFoundError:
        return None
    if blob_id(data) != INCIDENT_BLOB:
        return None
    row = json.loads(data.splitlines()[1].removesuffix(b","))
    incident = payment_precedent([dict(row, source_dataset="synthetic")])
    if incident is None:
        return None
    return {"id": "CX-101", "source": "synthetic", "recorded_cause": incident["text"],
            "url": f"https://github.com/{REPOSITORY}/blob/{DATA_REVISION}/data/incidents.json#L2"}


def review(record, *, published):
    """Inputs are trusted PR metadata plus recorded blobs and an independently checked patch."""
    paths = record["changed_files"]
    if (record["repository"] != REPOSITORY or not all(re.fullmatch(r"[0-9a-f]{40}", record[k])
            for k in ("head", "base", "merge_base")) or len(set(paths)) != len(paths)
            or SOURCE_ID not in paths or record["file_count"] != len(paths) or len(paths) > 25):
        raise ValueError("Unverified PR inventory")
    old, new = record["before"], record["after"]
    if (record["status"] != ("added" if old is None else "modified")
            or record["merge_base_blob"] != (old["blob"] if old is not None else None)
            or record["head_blob"] != new["blob"]):
        raise ValueError("Unverified file change")
    before = validated_lines(old, record["merge_base"]) if old is not None else []
    after = validated_lines(new, record["head"])
    removed, added = changed_lines(record["patch"], before, after)
    base_tree = ast.parse(old["source"]) if old is not None else None
    head_tree = ast.parse(new["source"])
    findings = []
    for target in TARGETS:
        match = timing_argument(head_tree, target)
        if match is None or match[1].lineno not in added:
            continue
        value = match[1]
        prior = timing_argument(base_tree, target) if base_tree is not None else None
        if old is not None and (prior is None or prior[1].lineno not in removed or prior[1].value == value.value):
            continue
        previous = cite(old, prior[1], before, published) if prior else None
        incident = None
        if previous and target == "payment deadline" and 0 < value.value < previous["value_ms"]:
            incident = incident_citation()
        findings.append({"setting": target, "change": "added" if old is None else "modified",
                         "before": previous, "after": cite(new, value, after, published), "incident": incident})
    return {"source": "recorded GitHub PR" if published else "unpublished synthetic Git control",
            "repository": REPOSITORY, "pr": record["number"], "base": record["base"],
            "merge_base": record["merge_base"], "head": record["head"],
            "coverage": {"reviewed": [SOURCE_ID], "changed_files": len(paths),
                         "outside_pilot": [p for p in paths if p != SOURCE_ID]},
            "findings": findings}
