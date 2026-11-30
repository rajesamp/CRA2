# A public Cloud Run URL and a protected workspace

*Shipping agentic AI with CRA2 · Part 6 of 10 · November 30, 2026*

I mapped the Google-managed custom URL `change-risk-advisor-2.cloud.run` to the public `change-risk-advisor` service in `us-west1`. Readers can see the product and its examples there. The sign-in link leads to a separate Cloud Run service, `cra2-owner-demo`, protected by Identity-Aware Proxy (IAP). Cloud Run supplied the memorable hostname under its own domain. The deployment required no domain purchase or separate load balancer for that address. [Open CRA2](https://change-risk-advisor-2.cloud.run/) · [Cloud Run custom URLs](https://docs.cloud.google.com/run/docs/custom-urls)

![The public URL returns the intro. Sign-in redirects the browser to the owner service, where IAP authenticates the visitor before the workspace responds.](diagrams/06-cloud-run-custom-url.svg)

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

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · From a passing test to a serving revision](05-releasing-the-agent.md) · [Next · Giving ADK a private path to Sentinel](07-adk-sentinel-and-egress.md)
