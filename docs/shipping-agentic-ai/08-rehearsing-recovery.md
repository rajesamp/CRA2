# Rehearsing ADK, triage, and Cardstack

*Shipping agentic AI with CRA2 · Part 8 of 10 · November 30, 2026*

I kept three recovery paths for systems that were absent from the production Cloud Run service inventory. A review of their deployment files could tell me what they expected. To learn whether I could actually recover them without the legacy connectors, I had to exercise their identities, routes, and storage.

I provisioned isolated staging, assigned dedicated runtime identities, pinned the container images by digest, and required staging attestations through Binary Authorization. The six services could scale to zero, each with a maximum of one instance. A private probe job invoked the workloads during baseline, candidate, and rollback.

## How the staged revision was deployed

The deployment helper takes a service, its dedicated identity, a verified image digest, and that service’s environment settings. This is the command inside that helper. In staging, `--binary-authorization=default` selected the attestation policy. The network and subnet flags put all outbound traffic on Direct VPC egress.

```sh
gcloud run deploy "$service" --image="$image" --project="$project" --region="$region" \
  --service-account="$identity@$project.iam.gserviceaccount.com" --binary-authorization=default \
  --ingress=internal-and-cloud-load-balancing --no-allow-unauthenticated --revision-suffix="$rev" \
  --concurrency=1 --min=0 --max=1 --cpu=1 --memory=512Mi --timeout=40s \
  --network=connector-rehearsal --subnet=connector-rehearsal-central --vpc-egress=all-traffic \
  --set-env-vars="REHEARSAL_PROJECT=$project,REHEARSAL_RELEASE=$rev,$config" "$@" --quiet
```

[Staging deploy helper and its digest checks](recovery-source-notes.md#deployment-helper)

## What each path had to prove

| Recovery path | What failed or needed proof | What the passing rehearsal established |
|---|---|---|
| ADK and companion Sentinel | Model Armor's regional private endpoint depended on Service Directory. The project inherited a service allowlist that excluded it, and the agent returned 503. | A staging-only exception and temporary Private Service Connect endpoint enabled input and output screening. The authorized private Sentinel call succeeded and an unknown fixture was rejected in all three phases. I removed the temporary endpoint resources afterward. |
| Triage broker | A proposal had to stay inside the agent, approval, and executor boundaries. | The synthetic run parked a request for approval, blocked an over-ceiling request, and let the authenticated console read the private executor. The proposal generator was a stub. Email, payments, and live Pub/Sub were outside the rehearsal. |
| Sentinel Cardstack | The private health URL returned 404 even though authenticated audit calls worked. Overwriting a retained object would also break repeated appends. | A signed release exposed `/health`. Each audit record used a new storage object with a create-only generation precondition. The authorized probe read the same two retained records and chain head through rollout and rollback. Anonymous access was rejected. |

Cardstack gave me a way to narrow the 404. The audit API already worked from the very same caller, with the same identity. The private job saw 404 at the `/healthz` path. After I deployed the `/health` handler, that job could read both health and audit records. The staging bucket had active 30-day retention with an unlocked policy. The test proved append and readback behavior within that configuration. [Cloud Run reserved URL paths](https://docs.cloud.google.com/run/docs/known-issues#reserved_url_paths) · [Cloud Storage request preconditions](https://docs.cloud.google.com/storage/docs/request-preconditions)

I kept the audit run ID constant through the traffic switches. Only baseline could add missing records. Each phase required two entries and returned the chain head. Comparing the returned head across the three execution logs established that rollback could still read the same history.

```python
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

[Cardstack assertions in the private staging probe](recovery-source-notes.md#cardstack-probe)

For the corrected Cardstack release, the actual order was `v3 → v4 → v3`. At each step I ran the private job with `CHECKS=cardstack`, the matching phase name, and the signed Python probe image. The job’s `REHEARSAL_RESULT` line records the phase and head. [Probe launcher](recovery-source-notes.md#probe-launcher) · [Recorded staging rehearsals](recovery-source-notes.md#recorded-staging-rehearsals)

The three passing rehearsals answered the dependency question I needed for connector retirement. Each recovery workload had run through its private paths in staging. They also left explicit limits. The ADK fixture exercised screening and transport, triage exercised approval boundaries, and Cardstack exercised real retained writes. Evidence from one of those paths could never stand in for the other two.

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · Giving ADK a private path to Sentinel](07-adk-sentinel-and-egress.md) · [Next · The VMs behind a serverless deployment](09-connectors-and-vms.md)
