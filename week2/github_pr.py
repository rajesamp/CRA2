"""Bounded, credential-free GETs for one public repository's PR pilot."""
import base64
import json
import re

import anyio
import httpx

from week2.capacity import remaining_budget
from week2.pr_citations import REPOSITORY, SOURCE_ID, review

REPOSITORY_ID = 1391355474
API_ROOT = f"https://api.github.com/repos/{REPOSITORY}/"
MAX_BYTES = 2 * 1024 * 1024
MAX_FILE = 256 * 1024
MAX_FILES = 25


class ReviewUnavailable(Exception):
    """Only fixed, owner-visible diagnostics belong in this exception."""


def sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("Invalid revision")
    return value


def identity(pr, number):
    if pr["number"] != number or any(
        pr[side]["repo"]["id"] != REPOSITORY_ID or pr[side]["repo"]["full_name"] != REPOSITORY
        for side in ("base", "head")
    ):
        raise ReviewUnavailable("This pilot supports same-repository PRs in rajesamp/CRA2 only.")
    count = pr["changed_files"]
    if type(count) is not int or count < 0:
        raise ValueError("Invalid file count")
    if count > MAX_FILES:
        raise ReviewUnavailable(f"Incomplete review. This PR exceeds the {MAX_FILES}-file pilot limit.")
    return sha(pr["base"]["sha"]), sha(pr["head"]["sha"]), count


async def version(get, revision):
    tree = await get(f"git/trees/{revision}?recursive=1")
    if tree["truncated"] is not False:
        raise ValueError("Incomplete tree")
    entries = [entry for entry in tree["tree"] if entry["path"] == SOURCE_ID]
    if not entries:
        return None
    entry, = entries
    if (entry["type"] != "blob" or entry["mode"] not in {"100644", "100755"}
            or not 0 <= entry["size"] <= MAX_FILE):
        raise ValueError("Unsupported source")
    blob = sha(entry["sha"])
    item = await get(f"git/blobs/{blob}")
    if item["sha"] != blob or item["encoding"] != "base64" or item["size"] != entry["size"]:
        raise ValueError("Unverified blob")
    data = base64.b64decode(item["content"].replace("\n", ""), validate=True)
    if len(data) != entry["size"] or b"\0" in data:
        raise ValueError("Invalid blob data")
    return {"path": SOURCE_ID, "revision": revision, "mode": entry["mode"], "blob": blob,
            "source": data.decode("utf-8")}


async def snapshot(get, number, base, head, count):
    comparison = await get(f"compare/{base}...{head}?per_page=1")
    ancestor = sha(comparison["merge_base_commit"]["sha"])
    if comparison["base_commit"]["sha"] != base:
        raise ValueError("Incorrect comparison")
    files = comparison["files"]
    paths = [item["filename"] for item in files]
    if len(paths) != count or len(set(paths)) != count:
        raise ValueError("Incomplete comparison")
    selected = [item for item in files if SOURCE_ID in (item["filename"], item.get("previous_filename"))]
    if not selected:
        return {"pr": number, "head": head, "coverage": {"reviewed": [], "changed_files": count}, "findings": []}
    item, = selected
    if item["filename"] != SOURCE_ID or item["status"] not in {"added", "modified"}:
        raise ReviewUnavailable("Incomplete review. The checkout file was renamed, removed or has an unsupported change.")
    before = await version(get, ancestor)
    after = await version(get, head)
    if after is None:
        raise ValueError("Missing head source")
    return review({"repository": REPOSITORY, "number": number, "base": base, "merge_base": ancestor,
                   "head": head, "file_count": count, "changed_files": paths, "status": item["status"],
                   "merge_base_blob": before["blob"] if before else None, "head_blob": sha(item["sha"]),
                   "before": before, "after": after, "patch": item["patch"]}, published=True)


async def read(number, *, transport=None):
    if type(number) is not int or not 1 <= number <= 999_999_999:
        raise ValueError("Invalid PR number")
    remaining = MAX_BYTES
    try:
        with anyio.fail_after(min(10, remaining_budget() or 10)):
            async with httpx.AsyncClient(base_url=API_ROOT, transport=transport, trust_env=False,
                                         follow_redirects=False, headers={"Accept": "application/vnd.github+json",
                                                                        "Accept-Encoding": "identity"}) as client:
                async def get(path):
                    nonlocal remaining
                    async with client.stream("GET", path) as response:
                        response.raise_for_status()
                        body = bytearray()
                        async for chunk in response.aiter_bytes(32768):
                            remaining -= len(chunk)
                            if remaining < 0:
                                raise ReviewUnavailable("Incomplete review. The GitHub response exceeded the pilot size limit.")
                            body.extend(chunk)
                    return json.loads(body)

                reference = f"pulls/{number}"
                current = identity(await get(reference), number)
                for _ in range(2):
                    result = await snapshot(get, number, *current)
                    latest = identity(await get(reference), number)
                    if latest == current:
                        return result
                    current = latest
                raise ReviewUnavailable("The PR changed during review. Run the dry run again.")
    except (httpx.HTTPError, TimeoutError, KeyError, IndexError, ValueError, TypeError, SyntaxError, RecursionError):
        raise ReviewUnavailable("PR review unavailable. The GitHub snapshot or its source lines could not be verified.") from None
