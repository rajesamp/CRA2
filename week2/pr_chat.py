"""Owner chat command and evidence presentation for the two checkout timing settings."""
from decimal import Decimal
import re

from week2.pr_citations import REPOSITORY, SOURCE_ID

NUMBER = r"[1-9][0-9]{0,8}"
COMMAND = re.compile(
    rf"(?:please\s+)?(?:dry[ -]run\s+)?(?:pr\s+#?({NUMBER})|"
    rf"https://github\.com/{re.escape(REPOSITORY)}/pull/({NUMBER})/?)", re.I | re.ASCII)


def requested(active):
    return bool(re.search(r"\bdry[ -]run\b", active) and re.search(r"\bpr\b|\bpull request\b|/pull/", active)
                or re.match(r"(?:https?://\S+/pull/|pr\s+#)", active))


def number(question):
    match = COMMAND.fullmatch(question.strip())
    return int(match[1] or match[2]) if match else None


def evidence(report):
    rows = []
    for finding in report["findings"]:
        for side in ("before", "after"):
            cite = finding[side]
            if cite:
                rows.append({"chunk_id": f"{cite['revision']}:{SOURCE_ID}:{cite['line']}", "text": cite["source_line"]})
        incident = finding["incident"]
        if incident:
            rows.append({"chunk_id": incident["id"], "text": incident["recorded_cause"]})
    return rows


def line_link(cite):
    label = f"{SOURCE_ID}:{cite['line']}"
    if cite["url"]:
        return f"[{label}]({cite['url']})"
    return f"`{label}` at `{cite['revision']}`"


def render(report):
    subject = f"{REPOSITORY} PR #{report['pr']}" if report["pr"] else "Local Git control"
    coverage = report["coverage"]
    paragraphs = [f"**Read-only dry run · {subject}**  \nReviewed commit `{report['head']}`. "
                  f"Pilot coverage: {len(coverage['reviewed'])} of {coverage['changed_files']} changed files."]
    for finding in report["findings"]:
        setting, old, new = finding["setting"], finding["before"], finding["after"]
        parts = [f"**{setting.capitalize()}**"]
        if old:
            parts += [f"{old['value_ms']:,} ms → {new['value_ms']:,} ms.",
                      f"Previous line: {line_link(old)}. Changed line: {line_link(new)}."]
            if 0 < new["value_ms"] < old["value_ms"]:
                decrease = Decimal(100) * (old["value_ms"] - new["value_ms"]) / old["value_ms"]
                parts.append(f"The interval is {decrease:.6g}% shorter.")
                parts.append("Checkout could stop waiting while the gateway is still authorizing a charge."
                             if setting == "payment deadline" else
                             "Earlier expiry could increase cache misses and load on the backing service.")
        else:
            parts.append(f"Added at {new['value_ms']:,} ms. No previous value. Added line: {line_link(new)}.")
        incident = finding["incident"]
        if incident:
            parts.append(f"[Synthetic incident {incident['id']}]({incident['url']}) records this cause: "
                         f"{incident['recorded_cause'].rstrip('.')}.")
        else:
            parts.append("No matching incident in this pilot.")
        paragraphs.append("  \n".join(parts))
    if not report["findings"]:
        paragraphs.append("No supported timing change could be verified.")
    paragraphs.append("Current production settings and deployment impact are unknown.")
    return "\n\n".join(paragraphs)
