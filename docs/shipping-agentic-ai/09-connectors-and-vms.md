# The VMs behind a serverless deployment

*Shipping agentic AI with CRA2 · Part 9 of 10 · November 30, 2026*

The production web services used Direct VPC egress, yet Cloud Billing showed Compute Engine CPU and memory under the label `serverless-vpc-access`. Filtering by its two values identified `agent-connector` and `sentinel-egress`, both in `us-central1`. Google bills connector instances as VMs, and those managed VMs are hidden from the ordinary VM inventory. Scaling a Cloud Run service to zero does nothing to retire an independently provisioned connector. The production network address translation (NAT) gateway served CRA2's separate `us-west1` subnet, so I left it in place. [Serverless VPC Access pricing and labels](https://cloud.google.com/vpc/pricing)

![Regional topology. The serving apps use the western subnet and NAT. The two central-region legacy connectors account for separate managed VM usage.](diagrams/09-connectors-and-vms.svg)

<details>
<summary>Mermaid source</summary>

```text
flowchart TD
    A["CRA2 web services (us-west1)"] --> S[Direct VPC subnet]
    S -->|Internet traffic| N[Cloud NAT]
    AC["agent-connector (us-central1)"] --> V[Managed connector VMs]
    SE["sentinel-egress (us-central1)"] -->|Before VM teardown| V
    V --> U[Compute Engine CPU and memory]
```

</details>

I checked references in the serverless asset inventory before reading the Terraform states. This loop counts each asset type and retains only hits for the two connector names. Counts matter because an empty result is hard to interpret if the expected service and revision types were absent.

```python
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

[Read-only connector reference collector](recovery-source-notes.md#connector-inventory)

## Terraform ownership and the deletion sequence

I checked live serverless references, deployment and recovery code, and Terraform ownership before attempting retirement. Among 18 state files inspected, the runtime stack owned `agent-connector` and exported `vpc_connector_id`. I found no Terraform owner for `sentinel-egress` in those states. The full runtime plan proposed 17 additions and three unrelated changes alongside the connector deletion. I held it. The separately reviewed agent plan covered one destruction and the output becoming null. Sentinel had to disappear and both apps had to pass before that plan could run.

The first Sentinel delete request passed caller authorization. Google then denied the VPC Access service agent's downstream Deployment Manager delete under `gcp.restrictServiceUsage`. A temporary **production-project-only** policy exception let teardown begin. A later operation-status call still received a policy denial. The connector operation ended in `ERROR`, while subsequent audit events showed successful deletion of its backing VM, instance group, and deployment. I recorded the connector state, the backing-resource deletion events, and posted usage independently. None of the three records established the other two. [Google's documented connector dependency](https://docs.cloud.google.com/vpc/docs/configure-serverless-vpc-access) · [VM uptime billing](https://cloud.google.com/products/compute/pricing)

## What happened to the temporary policy

I also made an operational mistake. In a second maintenance window, I relied on a workstation timer for the policy rollback. The workstation suspended. Google's 30-minute admin grant expired on schedule, and the temporary project policy outlived it. A separately approved rollback-only grant removed that exact override. I checked all 51 original allowed services, verified that Deployment Manager again returned the expected 403, and confirmed grant withdrawal after roughly 15 seconds. The uncovered failure mode was a laptop going to sleep between a successful policy write and its scheduled reversal. Expiring a person's permission and reversing a policy written with it are separate operations.

As of the November 30 check, the `sentinel-egress` record still showed `ERROR`, `agent-connector` showed `READY`, and I had not applied the agent removal. Both CRA2 apps remained up. NAT and KMS stayed in place.

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · Rehearsing ADK, triage, and Cardstack](08-rehearsing-recovery.md) · [Next · What the $10 budget actually measured](10-billing-and-budgets.md)
