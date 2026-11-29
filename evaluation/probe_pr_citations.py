"""Replay the captured #47 file and three unpublished Git controls, entirely offline."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from evaluation.pr_citations import REPOSITORY, SOURCE_ID, review


RECORDING = Path(__file__).with_name("fixtures") / "pr47-checkout.json"


def git(directory, *args):
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_ALLOW_PROTOCOL="", GIT_AUTHOR_NAME="CRA2 control", GIT_AUTHOR_EMAIL="control@example.invalid",
               GIT_COMMITTER_NAME="CRA2 control", GIT_COMMITTER_EMAIL="control@example.invalid",
               GIT_AUTHOR_DATE="2026-11-29T00:00:00Z", GIT_COMMITTER_DATE="2026-11-29T00:00:00Z")
    return subprocess.check_output(["git", "-C", str(directory), *args], env=env).decode("utf-8")


def local_control(directory, before, after):
    """Build two actual commits, with no remote, so each control line can resolve via git show."""
    directory.mkdir()
    git(directory, "init", "-q", "--template=", "--object-format=sha1")
    path = directory / SOURCE_ID
    path.parent.mkdir(parents=True)
    versions = []
    for name, source in (("baseline", before), ("proposed", after)):
        path.write_bytes(source.encode("utf-8"))
        git(directory, "add", "--", SOURCE_ID)
        git(directory, "commit", "-qm", name)
        revision = git(directory, "rev-parse", "HEAD").strip()
        mode, _, blob = git(directory, "ls-tree", revision, "--", SOURCE_ID).split("\t")[0].split()
        versions.append({"revision": revision, "mode": mode, "blob": blob, "path": SOURCE_ID,
                         "source": git(directory, "cat-file", "blob", blob)})
    old, new = versions
    base, head = old["revision"], new["revision"]
    merge_base = git(directory, "merge-base", base, head).strip()
    patch = git(directory, "diff", "--no-ext-diff", "--no-textconv", merge_base, head, "--", SOURCE_ID)
    return {"repository": REPOSITORY, "number": None, "base": base, "merge_base": merge_base, "head": head,
            "merge_base_blob": git(directory, "rev-parse", f"{merge_base}:{SOURCE_ID}").strip(),
            "changed_files": [SOURCE_ID], "file_count": 1, "status": "modified", "head_blob": new["blob"],
            "before": old, "after": new, "patch": patch[patch.index("@@ "):]}


def probe(directory):
    historical = json.loads(RECORDING.read_bytes())
    results = {"recorded_pr_47": review(historical, published=True)}
    source = historical["after"]["source"]
    for name, fields in (("payment_cut", ["timeout_ms"]), ("cache_cut", ["ttl_ms"]),
                         ("both_cuts", ["timeout_ms", "ttl_ms"])):
        after = source
        for field in fields:
            after = after.replace(f"{field}=400_000", f"{field}=40")
        record = local_control(directory / name, source, after)
        results[name] = review(record, published=False)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        results = probe(Path(directory))
    args.out.write_text(json.dumps(results, indent=2) + "\n")
