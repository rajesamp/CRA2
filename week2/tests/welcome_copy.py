"""Check the review description independently of its production template."""
from html.parser import HTMLParser
import re


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            assert not re.search(r"/pull/\d+\b", href, re.I), "Keep example PRs out of overview links"


def assert_review_copy(markup):
    parser = _Text()
    parser.feed(markup)
    parser.close()
    text = " ".join(" ".join(parser.parts).casefold().split())
    # An example in the README or a chat test is fine. A numbered walkthrough
    # on either product overview would direct visitors to a specific test PR.
    assert not re.search(
        r"\b(?:pr|pull request)\s*#?\s*\d+\b|\bdry[ -]run (?:pr|pull request)\b"
        r"|\bowner[ -]only chat\b|/pull/\d+\b", text
    ), "Keep example PRs and owner commands out of overview copy"
    assert re.search(r"\bpayment (?:timeout|deadline)\b", text)
    assert re.search(r"\bcache (?:expiry|expiration|ttl)\b", text)
    assert "github" in text
