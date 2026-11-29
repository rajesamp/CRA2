"""Simulate only the read-only GitHub responses consumed by the registered-file pilot."""
import base64
from copy import deepcopy

import httpx

from week2.github_pr import API_ROOT, REPOSITORY_ID
from week2.pr_citations import REPOSITORY, SOURCE_ID


class RecordedAPI:
    def __init__(self, number, record):
        self.calls = []
        repo = {"id": REPOSITORY_ID, "full_name": REPOSITORY}
        pr = {"number": number, "changed_files": record["file_count"],
              "base": {"sha": record["base"], "repo": repo}, "head": {"sha": record["head"], "repo": repo}}
        paths = [{"filename": path, "status": "modified"} for path in record["changed_files"]]
        checkout, = [item for item in paths if item["filename"] == SOURCE_ID]
        checkout.update(status=record["status"], patch=record["patch"], sha=record["head_blob"])
        self.pull = f"pulls/{number}"
        self.compare = f"compare/{record['base']}...{record['head']}?per_page=1"
        self.responses = {self.pull: pr, self.compare: {
            "base_commit": {"sha": record["base"]}, "merge_base_commit": {"sha": record["merge_base"]}, "files": paths}}
        for revision, version in ((record["merge_base"], record["before"]), (record["head"], record["after"])):
            entries = []
            if version:
                data = version["source"].encode()
                blob = version["blob"]
                entries.append({"path": SOURCE_ID, "type": "blob", "mode": version["mode"], "size": len(data), "sha": blob})
                self.responses[f"git/blobs/{blob}"] = {
                    "encoding": "base64", "sha": blob, "size": len(data), "content": base64.b64encode(data).decode()}
            self.responses[f"git/trees/{revision}?recursive=1"] = {"truncated": False, "tree": entries}

    def respond(self, request):
        assert request.method == "GET" and str(request.url).startswith(API_ROOT)
        assert "authorization" not in request.headers
        key = str(request.url).removeprefix(API_ROOT)
        self.calls.append(key)
        return httpx.Response(200, json=deepcopy(self.responses[key]))
