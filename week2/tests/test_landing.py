"""Anonymous introduction cannot expose identity, private APIs or an open redirect."""
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from week2 import ops_recall
from week2.landing import create_app
from week2.tests.welcome_copy import assert_review_copy

TARGET = "https://protected-synthetic.a.run.app/"


@pytest.mark.parametrize("path", ["/", "/login"])
def test_signin_offers_google_authentication_and_intro_replay(path):
    class Screen(HTMLParser):
        def handle_starttag(self, tag, attrs):
            elements.append((tag, dict(attrs)))

    elements = []
    client = TestClient(create_app(TARGET), follow_redirects=False)
    response = client.get(path)
    assert response.status_code == client.head(path).status_code == 200
    assert response.content == client.get("/login").content
    assert "Sign in with Google" in response.text and "Replay intro" in response.text
    assert_review_copy(response.text)
    assert "/intro-assets/" not in response.text and "data-cra2-intro" not in response.text
    assert "script-src" not in response.headers["content-security-policy"]
    assert "Request access" not in response.text and "set-cookie" not in response.headers
    Screen().feed(response.text)
    assert [attrs.get("href") for tag, attrs in elements if tag == "a"] == ["/signin", "/intro#build"]
    assert [attrs.get("href") for tag, attrs in elements if tag == "link"] == ["/styles.css"]
    assert all(tag not in {"form", "input", "script", "iframe"} for tag, _ in elements)


def test_overview_allows_rephrasing_but_rejects_walkthroughs():
    copy = "Compare payment deadline and cache expiration changes on GitHub."
    assert_review_copy(copy)
    for example in (
        "Try PR #816", "Pull request <b>#27</b>", "Dry-run PR", "Owner-only chat",
        '<a href="https://github.com/rajesamp/CRA2/pull/901">Try this change</a>',
    ):
        with pytest.raises(AssertionError, match="example PRs"):
            assert_review_copy(f"<p>{copy}</p><p>{example}</p>")


def test_public_intro_and_fixed_signin_have_no_private_content():
    client = TestClient(create_app(TARGET))
    page = client.get("/login")
    assert page.status_code == 200 and "Sign in with Google" in page.text
    assert "Understand the change" in page.text
    assert page.text.count('class="cra-version">Planned') == 2
    assert "demo" not in page.text.casefold()
    assert TARGET not in page.text and "@" not in page.text and "Logged in users" not in page.text
    assert "set-cookie" not in page.headers and "default-src 'none'" in page.headers["content-security-policy"]
    assert client.get("/styles.css").headers["content-type"].startswith("text/css")
    redirect = client.get("/signin?next=https://attacker.example.test", follow_redirects=False)
    assert redirect.status_code == 303 and redirect.headers["location"] == TARGET
    assert redirect.headers["cache-control"] == "no-store"
    assert client.head("/").status_code == 200


def test_optional_intro_enables_the_build_and_returns_to_signin():
    client = TestClient(create_app(TARGET))
    page = client.get("/intro")
    assert page.status_code == 200 and '<html lang="en" data-cra2-intro>' in page.text
    assert 'data-intro-skip href="/login"' in page.text and 'content="0;url=/login"' in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "script-src" not in client.get("/login").headers["content-security-policy"]
    for asset in ("tour.js", "build.js", "signal.js", "tour.css", "build.css"):
        path = "/intro-assets/" + asset
        assert path in page.text
        result = client.get(path)
        assert result.status_code == 200 and result.content
        assert ("javascript" if asset.endswith(".js") else "text/css") in result.headers["content-type"]
    assert client.get("/intro-assets/index.html").status_code == 404
    assert client.get("/intro-assets/landing.py").status_code == 404


@pytest.mark.parametrize("window", ["incident", "remediation"])
def test_intro_replays_match_the_offline_opsrecall_workloads(window):
    page = TestClient(create_app(TARGET)).get("/intro").text
    assert f'href="#ops-{window}"' in page
    scene = page.split(f'<section id="ops-{window}"', 1)[1].split("</section>", 1)[0]
    assert "OpsRecall" in scene and "Synthetic" in scene
    rows = scene.split('<ul class="workloads">', 1)[1].split("</ul>", 1)[0].split("</li>")[:-1]
    for row, workload in zip(rows, ops_recall.SAMPLE_WORKLOADS, strict=True):
        sample = getattr(workload, window)
        ages = [minute.oldest_message_age_seconds for minute in sample.minutes]
        outcome, _ = ops_recall.evaluate(sample)
        if window == "remediation" and ops_recall.evaluate(workload.incident)[0] == "Matched":
            outcome, _ = ops_recall.closure(workload.incident, sample)
        assert f"<small>{sample.revision}</small>" in row and f"<strong>{outcome}</strong>" in row
        if ages:
            assert f'data-ages="{" ".join(map(str, ages))}"' in row
            assert f"<b>{max(ages)}s</b>" in row
        else:
            assert "No data" in row


@pytest.mark.parametrize("path", ["/config", "/users", "/docs", "/openapi.json", "/gradio_api/queue/join",
    "/gradio_api/queue/data", "/gradio_api/file=/app/data/team_settings.json", "/upload",
    "/request-access", "/../week2/cloud_app.py"])
def test_public_entrypoint_cannot_route_to_private_features(path):
    client = TestClient(create_app(TARGET))
    for method in (client.get, client.post):
        assert method(path).status_code == 404


@pytest.mark.parametrize("target", ["", "http://protected-synthetic.a.run.app", "https://evil.example.test",
    "https://protected-synthetic.a.run.app.evil.test", "https://user:secret@protected-synthetic.a.run.app",
    "https://protected-synthetic.a.run.app:443", "https://protected-synthetic.a.run.app/?next=evil", "https://protected-synthetic.a.run.app/#evil"])
def test_signin_target_configuration_fails_closed(target):
    with pytest.raises(ValueError):
        create_app(target)
