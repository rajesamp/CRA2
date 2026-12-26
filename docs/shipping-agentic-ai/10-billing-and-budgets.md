# What the $10 budget actually measured

*Shipping agentic AI with CRA2 · Part 10 of 12 · November 30, 2026*

I set **$10 per month** as the production project target. On the morning of November 30, the project's posted November subtotal was **$10.27**. The following figures are one billing snapshot. The connector rows are included in the production subtotal.

| Scope | Posted amount |
|---|---:|
| Production project, all services | $10.27 |
| ↳ `agent-connector` | $2.65 |
| ↳ `sentinel-egress` | $1.32 |
| Isolated rehearsal project, net | $0.00 |

The connector subtotal was **$3.97**. An earlier November 29 SKU review also found **$2.59 in Cloud Key Management Service (KMS)**. Key versions were part of the idle cost. Deleting a signing or encryption key to close a small budget gap would have created a different recovery problem. Deleting Sentinel's backing VM ended that VM's runtime. Billing can post earlier usage afterward, so I still needed usage dates after teardown to establish the final connector charges.

## Reproduce the planning arithmetic

Before the November deployment, my budget worksheet modeled ten billed instance-hours and 10,000 requests. This is the saved Cloud Run scenario from November 16. It used one vCPU, 2 GiB of memory, and the reference rates recorded alongside it.

```json
{
  "billed_instance_seconds": 36000,
  "requests": 10000,
  "usd_before_free_tier": 1.048,
  "usd_if_full_free_tier_available": 0.0
}
```

Using the worksheet’s prices, `36,000 × (0.000024 + 2 × 0.0000025) + 10,000 × 0.40 / 1,000,000 = $1.048`. That calculation covers Cloud Run compute and requests. Connector VMs and KMS each have their own billing rows. [Scenario, assumptions, and exclusions](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/docs/evidence/gcp-owner-2026-11-16/budget.json#L5-L26)

## Which threshold would actually fire?

Crossing $10 for the project did not necessarily trigger a 100% alert. The nine production budgets I inspected were scoped to individual services or service groups, each with its own $10 amount and actual-spend thresholds of 50%, 90%, and 100%. Several categories can each spend less than $10 while their sum exceeds the project target. A budget alerts on reported spend and leaves the services running. I could verify the configured thresholds. Inbox delivery would require a received notification at the intended address. Staging had its own project-scoped $0.50 alert budget. For December I kept the $10 production target and used the whole-project billing view to judge it. [Cloud Billing budget scopes and notifications](https://docs.cloud.google.com/billing/docs/how-to/budgets)

To inspect the equivalent alert definitions on your account, set `BILLING_ACCOUNT_ID` to its billing account ID and use an identity with permission to view budgets. This read-only query shows the amount, project and service filters, and threshold fractions side by side. A threshold of `0.9` means 90% of that particular budget. [Google Cloud budget listing reference](https://docs.cloud.google.com/sdk/gcloud/reference/billing/budgets/list)

```sh
gcloud billing budgets list --billing-account="$BILLING_ACCOUNT_ID" \
  --format='table(displayName,amount.specifiedAmount.units,budgetFilter.projects.list(),budgetFilter.services.list(),thresholdRules.thresholdPercent.list())'
```

To reconcile an idle cost, I started in the all-services project report for the billing period, grouped Compute Engine usage by SKU, and then filtered by the connector label. For a resource removed mid-month, the useful interval begins after its backing VM stops. A charge posted tomorrow can belong to yesterday’s usage. For KMS I kept the key-version costs visible separately because the production signing and encryption dependencies were still in place. The recorded November subtotal was 27 cents above target. December’s total was still open.

For me, shipping CRA2 came down to two questions I could answer with records. *Why did the advisor cite that incident?* PR #52 has a payment-line citation and an intentionally empty cache finding. *What is still running after rollback?* The release has a serving revision, the connector has a resource state, and the bill has a usage period. Following each question all the way to its source let me put a useful agent in front of a reviewer and say exactly what I still owed them operationally.

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · The VMs behind a serverless deployment](09-connectors-and-vms.md) · [Next · Why the one-second queue had to wait](11-opsrecall.md)
