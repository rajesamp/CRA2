"""Inspect two known checkout call sites without importing or running the target."""
import ast
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import re

from cra2 import config
from cra2.incidents import load_incidents


SOURCE = Path(__file__).with_name("fixtures") / "checkout_calls.py"
SOURCE_ID = "week2/fixtures/checkout_calls.py"
TARGETS = {
    "payment deadline": (r"\bpayment(?:[ -]gateway)?[ -](?:deadline|timeout)\b",
                         "authorize_order", "gateway.authorize", "timeout_ms"),
    "cache expiry": (r"\bcache[ -](?:expiry|expiration|ttl)\b",
                     "cache_quote", "cache.set", "ttl_ms"),
}
DURATION = r"(\d{1,9}(?:\.\d{1,6})?)\s*(milliseconds?|ms|seconds?|s)\b"
PAIR = re.compile(r"(?<![\w.,+\-])" + DURATION + r"\s*(?:to\s+|→\s*|->\s*)" + DURATION)


def requested(text, *, implicit=False):
    if re.search(r"\bdry[ -]run\b", text):
        return True
    return bool(implicit and PAIR.search(text) and any(re.search(target[0], text) for target in TARGETS.values())
                and re.search(r"\b(?:chang(?:e|ing)|shorten(?:ing)?|reduc(?:e|ing)|cut(?:ting)?|set)\b", text))


def milliseconds(value, unit):
    return Decimal(value) * (1000 if unit.startswith("s") else 1)


def display(value):
    return format(value.normalize(), ",f")


def timing_argument(tree, target):
    """Return the unique registered call and literal value without executing source."""
    _, function, method, keyword = TARGETS[target]
    definitions = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and node.name == function]
    if len(definitions) != 1:
        return None
    definition = definitions[0]
    matches = [node for node in ast.walk(definition) if isinstance(node, ast.Call) and ast.unparse(node.func) == method]
    if len(matches) != 1:
        return None
    call, = matches
    if not any(isinstance(stmt, (ast.Return, ast.Expr)) and stmt.value is call for stmt in definition.body):
        return None
    values = [arg.value for arg in call.keywords if arg.arg == keyword]
    if len(values) == 1 and isinstance(values[0], ast.Constant) and type(values[0].value) is int:
        return call, values[0]
    return None


def call_site(target):
    source = SOURCE.read_text(encoding="utf-8")
    match = timing_argument(ast.parse(source), target)
    if match is None:
        raise ValueError("Missing or ambiguous checkout call site")
    call, value = match
    return value.value, {"chunk_id": f"{SOURCE_ID}:{call.lineno}", "text": ast.get_source_segment(source, call)}


def payment_precedent(rows=None):
    if rows is None:
        rows = load_incidents(config.DATA_DIR)
    for row in rows:
        cause = row["root_cause"]
        if (row["incident_id"] == "CX-101" and row["source_dataset"] == "synthetic"
                and row["service"] == "checkout-service" and row["change_type"] == "Config change"
                and re.search(r"\btimeout for payment-gateway calls cut\b", cause, re.I)):
            return {"chunk_id": "data/incidents.json#CX-101", "text": cause}
    return None


@dataclass(frozen=True)
class Preview:
    message: str
    evidence: tuple = ()

    def render(self):
        lines = [self.message]
        if self.evidence:
            site, *incidents = self.evidence
            lines.append(f"Synthetic checkout source at `{site['chunk_id']}`\n\n`{site['text']}`")
            for incident in incidents:
                lines.append(f"The synthetic incident at `{incident['chunk_id']}` records the following.\n\n"
                             f"{incident['text'].rstrip('.')}.")
            lines.append("Production settings and latency are unknown.")
        return "\n\n".join(lines)


def inspect_change(text):
    services = re.findall(r"\b[\w-]+-(?:service|api|worker|frontend|gateway)\b", text)
    if any(service not in {"checkout-service", "payment-gateway"} for service in services):
        return Preview("The dry run covers the bundled checkout fixture. Provide a setting from that fixture.")
    targets = [name for name, target in TARGETS.items() if re.search(target[0], text)]
    pairs = PAIR.findall(text)
    if len(targets) != 1 or len(pairs) != 1 or len(re.findall(DURATION, text)) != 2:
        return Preview("Choose one checkout setting (payment deadline or cache expiry) and give one "
                       "current and proposed duration, such as 400s to 40ms.")
    target, = targets
    old, unit, new, new_unit = pairs[0]
    before, after = milliseconds(old, unit), milliseconds(new, new_unit)
    if min(before, after) <= 0:
        return Preview("Use positive durations for this preview.")
    baseline, site = call_site(target)
    if before != baseline:
        return Preview(f"The {target} call uses {baseline:,} ms in the fixture. The proposed starting "
                       f"value is {display(before)} ms. Confirm the baseline before using this preview.", (site,))
    change = f"Read-only dry run · {target}\n\n{display(before)} ms → {display(after)} ms."
    if before == after:
        return Preview(change + " These durations are equivalent.", (site,))
    shorter = after < before
    percent = abs(after - before) * 100 / before
    change += f" The interval is {display(percent.quantize(Decimal('0.000001')))}% {'shorter' if shorter else 'longer'}."
    evidence = [site]
    if target == "cache expiry":
        effect = ("Entries expire sooner. Check the cache hit rate and load on the backing service." if shorter
                  else "Entries can remain cached longer. Check how stale a quote may become.")
        effect += " This pilot has no matched historical incident for cache expiry."
    elif shorter:
        incident = payment_precedent()
        if incident:
            evidence.append(incident)
        effect = ("Checkout could stop waiting while the gateway is still authorizing a charge. "
                  "Check late authorizations against completed orders before rollout.")
        if incident is None:
            effect += " No matching payment incident was verified."
    else:
        effect = "Checkout can wait longer for authorization. Check the caller's deadline."
    return Preview(change + "\n\n" + effect, tuple(evidence))
