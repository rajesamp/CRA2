# Giving ADK a private path to Sentinel

*Shipping agentic AI with CRA2 · Part 7 of 10 · November 30, 2026*

Publishing a URL solved the inbound path. The effective production policy, `run.allowedVPCEgress`, allowed only `all-traffic` for VPC egress. The live CRA2 revisions used **Direct VPC egress** through a regional subnet in `us-west1`. The subnet's routes, firewall rules, and NAT configuration then determined which outbound destinations were reachable. A request arriving at a public HTTP endpoint says very little about whether that service can call GitHub or reach a private Google API. [Direct VPC egress](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc) · [Cloud Run egress policy](https://docs.cloud.google.com/vpc/docs/configure-serverless-vpc-access)

A browser request reached the friendly URL and, on sign-in, IAP checked the visitor. An outbound connection started at the running container and followed its subnet's egress controls. An identity token addressed to another service proved who was calling it. Routing and firewall configuration still had to make that destination reachable.

## Where ADK entered the implementation

Google's Agent Development Kit (ADK) enters this story through a separate recovery workload. I kept the CRA2 review graph on LangGraph. For the ADK recovery rehearsal, I built a signed Python release that ran the checked-in input normalization and budget gates, called regional Model Armor to screen a synthetic input, invoked a private companion Sentinel, then sent the synthetic output through Model Armor. The companion returned a fixed verdict for an allowed fixture. The rehearsal exercised real network, identity, and screening dependencies. The two-model Sentinel classifier in the wider design was outside that test. [Google ADK documentation](https://google.github.io/adk-docs/) · [Regional Google API endpoints](https://docs.cloud.google.com/vpc/docs/access-regional-google-apis-endpoints)

The staging VPC had no default internet route. The ADK workload needed narrowly scoped HTTPS access to Model Armor. The companion Sentinel had its own runtime identity and a network tag that denied egress. An authenticated private call used an identity token for the receiving Cloud Run service. This let the agent call Sentinel while keeping the companion's outbound boundary independently enforceable.

The staging Terraform removed the default routes when it created the VPC. The separately defined restricted routes and HTTPS rule let selected traffic through. Sentinel received a higher-priority egress deny rule selected by its network tag.

```hcl
resource "google_compute_network" "rehearsal" {
  name                            = "connector-rehearsal"
  auto_create_subnetworks         = false
  delete_default_routes_on_create = true
}
```

[Staging Terraform network, routes, and firewall rules](recovery-source-notes.md#staging-network)

The staging probe exercised these calls in order.

![The staging probe sends a fixture to ADK. ADK screens the input with regional Model Armor, calls private Sentinel, and screens the output before replying.](diagrams/07-adk-sentinel-and-egress.svg)

<details>
<summary>Mermaid source</summary>

```text
sequenceDiagram
    participant Probe as Private probe job
    participant Agent as ADK recovery service
    participant Armor as Regional Model Armor
    participant Sentinel as Private companion Sentinel
    Probe->>Agent: Submit authorized fixture
    Agent->>Armor: Screen input via private endpoint
    Agent->>Sentinel: Request verdict with service identity token
    Sentinel-->>Agent: Return fixture verdict
    Agent->>Armor: Screen output via private endpoint
    Agent-->>Probe: Return screened result
```

</details>

This is the recovery fixture behind that sequence. A failed input screen returns before the companion call. A missing or unexpected verdict and a failed output screen each return a distinct stage for the probe to report.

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

[ADK recovery handler and private client](recovery-source-notes.md#adk-recovery-handler)

The three Sentinel names in the deployment records represented different things. The **companion Sentinel** handled a verdict. **Sentinel Cardstack** was a separate service that wrote and verified audit records. **`sentinel-egress`** was the name of a legacy VPC connector. Seeing that connector in a cloud inventory establishes neither that a Sentinel service is running nor that any current revision depends on it.

In the recovery design the higher-risk verdict path calls for agreement between two model assessments and escalation on disagreement. The staged fixture answered a narrower operational question. Could this signed agent, running under its dedicated identity and egress policy, complete the screening and private Sentinel calls? The next part follows the first 503 through to a passing rehearsal.

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · A public Cloud Run URL and a protected workspace](06-cloud-run-custom-url.md) · [Next · Rehearsing ADK, triage, and Cardstack](08-rehearsing-recovery.md)
