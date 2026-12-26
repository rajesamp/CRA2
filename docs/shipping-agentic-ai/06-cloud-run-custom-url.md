# A public Cloud Run URL and a protected workspace

*Shipping agentic AI with CRA2 · Part 6 of 12 · November 30, 2026 · Updated December 25, 2026*

I mapped the Google-managed custom URL `change-risk-advisor-2.cloud.run` to the public `change-risk-advisor` service in `us-west1`. Readers can see the product and its examples there. The sign-in link leads to a separate Cloud Run service, `cra2-owner-demo`, protected by Identity-Aware Proxy (IAP). Cloud Run supplied the memorable hostname under its own domain. The deployment required no domain purchase or separate load balancer for that address. [Open CRA2](https://change-risk-advisor-2.cloud.run/) · [Cloud Run custom URLs](https://docs.cloud.google.com/run/docs/custom-urls)

The diagram records the November route. In the December source, the root serves sign-in and the intro has its own page.

![In November the public URL returned the intro. Sign-in redirects the browser to the owner service, where IAP authenticates the visitor before the workspace responds.](diagrams/06-cloud-run-custom-url.svg)

<details>
<summary>Mermaid source</summary>

```text
sequenceDiagram
    participant B as Browser
    participant L as Public landing service
    participant I as IAP on owner service
    participant A as Owner application
    B->>L: GET / on the custom URL
    L-->>B: 200 public intro
    B->>L: GET /signin
    L-->>B: 303 to protected service
    B->>I: Request owner workspace
    I-->>B: 302 to Google sign-in when signed out
    B->>I: Return after authorized sign-in
    I->>A: Forward request with signed assertion
    A-->>B: Return authenticated workspace
```

</details>

The public entry point, `week2.landing`, returns a fixed destination. IAP protects the other service, which runs `week2.cloud_app` and validates the assertion before opening the workspace.

```python
@api.api_route("/signin", methods=["GET", "HEAD"])
def signin():
    return RedirectResponse(destination, status_code=303)
```

[Public sign-in route](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/week2/landing.py#L54-L56)

```python
key = self.keys.get(header.get("kid"))
claims = jwt.decode(token, key, algorithms=["ES256"], audience=self.settings.audience,
    issuer=ISSUER, leeway=30,
    options={"require": ["exp", "iat", "iss", "aud", "sub", "email"], "strict_aud": True})
```

[Protected service signature and claims check](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/week2/iap.py#L135-L138)

To attach a hostname to an existing service in your own project, Cloud Run exposes the mapping separately from the revision. Here is the command form for this deployment pattern. Set `PROJECT_ID`, `PUBLIC_SERVICE`, and `CUSTOM_SUBDOMAIN` to your project, existing public service, and an available subdomain. Running it creates the mapping. [Cloud Run custom URL mapping command](https://docs.cloud.google.com/run/docs/custom-urls)

```sh
gcloud beta run domain-mappings create \
  --project="$PROJECT_ID" --region=us-west1 \
  --service="$PUBLIC_SERVICE" --domain="$CUSTOM_SUBDOMAIN.cloud.run"
```

## Following one browser session

| Request | Observed behavior |
|---|---|
| Open the public landing page | HTTP 200 with recognizable CRA2 content. |
| Follow the sign-in control | The landing service sends the browser to the protected service. |
| Open the protected service directly while signed out | HTTP 302 to Google sign-in. Knowing the service URL grants no access. |
| Open it in the enrolled owner's session | The dashboard loads and a refresh returns the signed-in user's presence. |

At the protected application boundary, the middleware verifies the signed IAP assertion, including issuer, audience, and expiry, before the Gradio application handles a request. I checked the direct service address as well as the friendly address. The public surface only needs to explain the product and start sign-in. The protected surface needs to sustain an authenticated session, including the calls made after the first HTML document loads. [IAP middleware](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/week2/iap.py) · [IAP on Cloud Run](https://docs.cloud.google.com/run/docs/securing/identity-aware-proxy-cloud-run)

You can repeat the public part from any machine with curl. These requests stop at the first response. The root should return 200, and `/signin` should return 303 with a `Location` header for the owner service. Opening the destination while signed out exercises the separate Google sign-in redirect.

```sh
curl -sSI https://change-risk-advisor-2.cloud.run/
curl -sSI https://change-risk-advisor-2.cloud.run/signin
```

In production I capped the public service and the owner service at one instance each. The public service allowed 80 concurrent requests per instance. The protected workspace allowed four. Those settings control how much work each service admits under load. They also make a burst visible to a user waiting for a free slot. They cover neither background infrastructure nor charges from a downstream service. The public URL, the signed-in session, and the billing report therefore needed separate checks.

## The same user in two tabs

In the December walkthrough I signed in and opened the workspace again in a fresh tab. The new chat and Guardrail activity were empty. That exercised two sessions under one account. Testing a different verified identity required a separate fixture.

The [IAP verifier](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/iap.py#L128-L155) checks the signed claims and who may enter. Gradio also sends a session identifier supplied by the browser. The [session boundary](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/session_boundary.py#L28-L31) combines that identifier with the verified principal and applies the scoped value to [heartbeat and queue requests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/session_boundary.py#L82-L95). The [identity test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_iap.py#L76-L84) expects 401 for invalid claims and 403 for a valid identity outside the allowlist.

The December [public routes](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/landing.py#L57-L78) map both `/` and `/login` to sign-in. **Replay intro** opens `/intro#build`. The agent cursors follow a [scripted timeline](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tour/build.js#L229-L244). The [tour controller](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tour/tour.js#L4-L30) handles returning visitors and reduced motion. The public page and protected workspace can ship separately. Reading the protected release source alone cannot identify the public bundle a visitor received.

## What should a retry return?

| Where the request stopped | Result in the December tests |
|---|---|
| A signed-in browser navigates to the workspace root during an existing sensitive or adversarial pause | CRA2’s custom HTTP 541 page shows the remaining wait. Refreshing leaves the original expiry intact. |
| A fetch, prefetch or API call arrives during that pause | The navigation middleware leaves the normal response path in place. |
| The optional local queue is full | A caller over its own quota gets 429. A different caller facing a full queue gets 503. |

The [navigation tests](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_cloud_app.py#L124-L161) exercise the nonstandard 541 response. A monitoring system that groups every 5xx together can count it as an outage. The [queue test](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/tests/test_capacity.py#L53-L72) uses one worker and two waiting positions. The [cloud factory](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week2/cloud_app.py#L63-L92) needs an explicit local capacity path to enable that ledger. The service’s concurrency setting alone tells me nothing about whether that test policy ran.

There’s another delivery contract in the repository. The Slack adapter acknowledges a command before slow work starts. A [duplicate delivery test](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/tests/test_slack.py#L115-L125) sends the command twice and leaves one job queued. The [adapter](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/slack.py#L119-L138) remembers accepted IDs for ten minutes in memory and sends busy messages outside its lock. A restart loses that protection. Slack also [denies preference writes](https://github.com/rajesamp/CRA2/blob/f109b67b1517ba007d80c5ee285a438265d54f2e/week2/slack_engine.py#L15-L23). This is a separate adapter test, outside the browser walkthrough.

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · From a passing test to a serving revision](05-releasing-the-agent.md) · [Next · Giving ADK a private path to Sentinel](07-adk-sentinel-and-egress.md)
