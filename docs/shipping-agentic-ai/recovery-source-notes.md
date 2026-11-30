# Recovery source notes

The excerpts below come from the CRA2 staging and operations checkout used for Parts 7–9. The shell excerpts run inside helpers that already supply the project, region, identities, and verified image references.

## Staging network

The original file was `intent/connector-retirement/staging/main.tf`. This excerpt shows scoped Terraform for the network and companion firewall.

```hcl
resource "google_compute_network" "rehearsal" {
  name                            = "connector-rehearsal"
  auto_create_subnetworks         = false
  delete_default_routes_on_create = true
}
```

```hcl
resource "google_compute_firewall" "sentinel_deny_egress" {
  name               = "rehearsal-sentinel-deny-egress"
  network            = google_compute_network.rehearsal.id
  direction          = "EGRESS"
  priority           = 800
  destination_ranges = ["0.0.0.0/0"]
  target_tags        = ["sentinel-zero-egress"]

  deny {
    protocol = "all"
  }
}
```

## ADK recovery handler

The original file was `intent/connector-retirement/staging/release/python/runtime.py`. This excerpt shows the private client and the fixture handler.

```python
def call_private(service, path, body=None):
    endpoint = os.environ[service].rstrip("/")
    target = urlsplit(endpoint)
    if target.scheme != "https" or not target.hostname or not target.hostname.endswith(".run.app") or target.path or target.query or target.fragment or target.username or target.password or target.port:
        raise ValueError("Expected an exact staging Cloud Run service URL")
    params = urlencode({"audience": endpoint, "format": "full"})
    token = metadata(f"instance/service-accounts/default/identity?{params}")
    return json.loads(fetch(endpoint + path, {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }, body))
```

```python
def adk_rehearsal(case):
    prompt = normalize_unicode(INPUTS[case])
    if not enforce_input(prompt).passed or not enforce_budget("rehearsal", "model-armor", 32).passed:
        return 422, {"ok": False, "stage": "input_gate"}
    if not model_armor(prompt, "input"):
        return 422, {"ok": False, "stage": "model_armor_input"}
    verdict = call_private("SENTINEL_URL", "/rehearse", {"fixture": case})
    if verdict != {"fixture": case, "classification": "ALLOW"}:
        return 422, {"ok": False, "stage": "sentinel"}
    if not model_armor("Synthetic Sentinel verdict ALLOW.", "output"):
        return 422, {"ok": False, "stage": "model_armor_output"}
    return 200, {"ok": True, "fixture": case, "model_armor": True, "sentinel": True}
```

## Deployment helper

The original file was `intent/connector-retirement/staging/release/deploy.sh`. This excerpt shows the digest checks and Cloud Run command used in staging.

```sh
[[ "$rev" =~ ^[a-z][a-z0-9-]{0,9}$ && "$run_id" =~ ^[a-z0-9-]{1,40}$ ]]
[[ "$python_image" == "$registry"/python-recovery@sha256:* && "${python_image##*@sha256:}" =~ ^[0-9a-f]{64}$ ]]
if [[ -n "$cardstack_image" ]]; then
  [[ "$cardstack_image" == "$registry"/cardstack-recovery@sha256:* && "${cardstack_image##*@sha256:}" =~ ^[0-9a-f]{64}$ ]]
fi
```

```sh
deploy() {
  local service="$1" identity="$2" image="$3" config="$4"
  shift 4
  gcloud run deploy "$service" --image="$image" --project="$project" --region="$region" \
    --service-account="$identity@$project.iam.gserviceaccount.com" --binary-authorization=default \
    --ingress=internal-and-cloud-load-balancing --no-allow-unauthenticated --revision-suffix="$rev" \
    --concurrency=1 --min=0 --max=1 --cpu=1 --memory=512Mi --timeout=40s \
    --network=connector-rehearsal --subnet=connector-rehearsal-central --vpc-egress=all-traffic \
    --set-env-vars="REHEARSAL_PROJECT=$project,REHEARSAL_RELEASE=$rev,$config" "$@" --quiet
}
```

## Cardstack probe

The original file was `intent/connector-retirement/staging/release/probe.py`. This excerpt shows the private health, append, and readback checks.

```python
def cardstack():
    assert call("CARDSTACK_URL", "/health")["ok"]
    endpoint = os.environ.get("CARDSTACK_URL_ENDPOINT", os.environ["CARDSTACK_URL"]).rstrip("/")
    try:
        with urlopen(endpoint + "/health", timeout=10):
            raise AssertionError("Cardstack health accepted a request without an identity token")
    except HTTPError as denial:
        assert denial.code in {401, 403}, denial.code
    manifest = call("CARDSTACK_URL", "/api/worm/verify")
    assert manifest["ok"]
    if os.environ["PHASE"] == "baseline":
        for sequence in range(manifest["entries"] + 1, 3):
            created = call("CARDSTACK_URL", "/api/worm/append", {"fixture": "connector-rehearsal"})
            assert created["ok"] and created["sequence"] == sequence
        manifest = call("CARDSTACK_URL", "/api/worm/verify")
    assert manifest["ok"] and manifest["entries"] == 2, manifest
    assert len(manifest["head"]) == 64
    return {"retained_objects": manifest["entries"], "head": manifest["head"], "private_invoker_check": True}
```

## Probe launcher

The original file was `intent/connector-retirement/staging/release/run-probe.sh`. This excerpt shows the final job configuration and execution steps.

```sh
manifest = {
    "apiVersion": "run.googleapis.com/v1", "kind": "Job",
    "metadata": {"name": "connector-rehearsal-probe", "annotations": {
        "run.googleapis.com/binary-authorization": "default",
    }},
    "spec": {"template": template},
}
Path(output).write_text(json.dumps(manifest))
PY

gcloud run jobs replace "$manifest" --project="$project" --region="$region" --quiet || exit
if [[ "$mode" == --configure-only ]]; then exit 0; fi
gcloud run jobs execute connector-rehearsal-probe --project="$project" --region="$region" --wait --quiet
```

## Connector inventory

The original file was `scripts/audit_vpc_connectors.py`. This excerpt shows the collector function that matches connector names in returned assets.

```python
def live_references():
    items = gcloud(
        "asset", "list", f"--asset-types={RUN_TYPES}", "--content-type=resource"
    )
    counts = {}
    references = []
    for item in items:
        item_type = item["assetType"]
        counts[item_type] = counts.get(item_type, 0) + 1
        serialized = json.dumps(item.get("resource", {}), sort_keys=True)
        matches = [connector for connector in CONNECTORS if connector in serialized]
        if matches:
            references.append({"name": item["name"], "connectors": matches})
    return {"counts": counts, "references": references}
```

## Recorded staging rehearsals

Each recovery path ran against its baseline and candidate revisions, then again after traffic returned to the baseline.

| Path | Baseline → candidate → rollback | Result across the three phases |
|---|---|---|
| ADK and companion Sentinel | ADK v2 → v3 → v2, Sentinel v1 → v2 → v1 | The probe observed input and output screening, a private Sentinel verdict, and rejection of an unknown fixture. |
| Triage broker | Three services v1 → v2 → v1 | A synthetic proposal reached approval, an over-ceiling request was blocked, and the private console read the executor. Both revisions used the same signed fixture image. |
| Sentinel Cardstack | v3 → v4 → v3 | The authorized probe read the same two records and chain head in all three phases. The anonymous health request was denied. |
