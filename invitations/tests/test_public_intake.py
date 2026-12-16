"""Exercise separate signed applicant and owner sessions on the loopback intake fixture."""

from dataclasses import replace
from html import escape
import os
import re
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
import httpx
import pytest

from invitations.identity import SECOND
from invitations.policy import Principal
from invitations.staging.google import AUTHORIZATION, GOOGLE_PREFIX, principal_key
from invitations.staging.intake import CALLBACK, create_intake_app
from invitations.staging.sessions import Sessions
from invitations.store import Store
from test_staging_identity import EMAIL, PIN, SETTINGS, keysets, provider, query, run_staging_browser

APPLICANT_EMAIL = "applicant@example.test"
APPLICANT_SUB = "01010010"
OWNER = Principal(PIN, EMAIL)
ORIGIN = "https://127.0.0.1"


def fixture_store(tmp_path, provider):
    store = Store(tmp_path / "intake", OWNER, clock=lambda: provider.now)
    with store.write() as (db, _):
        db.execute("UPDATE settings SET held=0")
    return store


def factory(settings, state, store, provider):
    app = create_intake_app(settings, state, store, transport=httpx.MockTransport(provider.http))

    @app.get("/__fixture/authorize")
    def mock_google(request: Request):
        args = query(str(request.url))
        target = args["redirect_uri"]
        assert target in {settings.callback, settings.origin + CALLBACK}
        provider.callback = target
        claims = {"sub": APPLICANT_SUB, "email": APPLICANT_EMAIL} if target.endswith(CALLBACK) else {}
        name = "Continue as test applicant" if claims else "Continue as test owner"
        complete = provider.issue(AUTHORIZATION + "?" + request.url.query, **claims)
        dest = target + "?" + urlencode(complete)
        return HTMLResponse(f'<h1>Google sign-in fixture</h1><a href="{escape(dest, quote=True)}">{name}</a>')

    return app


def login(client, path):
    start = client.post(path)
    assert start.status_code == 303 and start.headers["location"].startswith("/__fixture/authorize?")
    prompt = client.get(start.headers["location"])
    assert "Google sign-in fixture" in prompt.text
    complete = re.search(r'href="([^"]+)"', prompt.text).group(1).replace("&amp;", "&")
    return client.get(complete)


def token(client):
    response = client.get("/request-access")
    return re.search(r'name="confirmation" value="([^"]+)"', response.text).group(1)


def snapshot(store):
    with store.write() as (db, _):
        return tuple(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("applications", "invites", "members"))


def test_signed_sessions_confirmation_replay_expiry_and_local_only(tmp_path, provider, monkeypatch):
    settings = replace(SETTINGS, origin=ORIGIN)
    store = fixture_store(tmp_path, provider)
    state = Sessions(tmp_path / "owner", clock=lambda: provider.now)
    with pytest.raises(ValueError):
        create_intake_app(SETTINGS, state, store, transport=httpx.MockTransport(provider.http))
    monkeypatch.setenv("K_SERVICE", "deployment")
    with pytest.raises(ValueError):
        create_intake_app(settings, state, store, transport=httpx.MockTransport(provider.http))
    monkeypatch.delenv("K_SERVICE")
    with pytest.raises(ValueError):
        create_intake_app(settings, state, store, transport=None)

    app = factory(settings, state, store, provider)
    common = dict(base_url=ORIGIN, client=("127.0.0.1", 40001), follow_redirects=False)
    with TestClient(app, **common, headers={"Origin": ORIGIN}) as candidate, TestClient(
        app, **common, headers={"Origin": ORIGIN, "x-goog-iap-jwt-assertion": provider.assertion()},
    ) as owner, TestClient(app, **common, headers={"Origin": ORIGIN}) as other_session:
        assert candidate.get("/start").status_code == 200
        assert candidate.get("/review").status_code == 403
        assert candidate.post("/request-access/submit").status_code == 403
        assert candidate.post("/request-access/start", headers={"Origin":"https://elsewhere.test"}).status_code == 403
        assert login(candidate, "/request-access/start").status_code == 303
        stale_confirmation = token(candidate)
        assert snapshot(store) == (0, 0, 0)
        assert login(other_session, "/request-access/start").status_code == 303
        denied = other_session.post("/request-access/submit", data={
            "email": APPLICANT_EMAIL, "confirmation": stale_confirmation,
        })
        assert "Start a fresh request" in denied.text
        provider.now += 120
        expired = candidate.post("/request-access/submit", data={
            "email": APPLICANT_EMAIL, "confirmation": stale_confirmation,
        })
        assert "Start a fresh request" in expired.text
        assert snapshot(store) == (0, 0, 0)

        data = {"email": APPLICANT_EMAIL, "confirmation": token(candidate)}
        for _ in range(2):
            assert "Request received" in candidate.post("/request-access/submit", data=data).text
        assert snapshot(store) == (1, 0, 0)
        assert candidate.get("/review").status_code == 403
        assert candidate.post("/review/decision", data={"ref":"fixture","decision":"approve"}).status_code == 403
        assert owner.get("/review").status_code == 403
        assert login(owner, "/auth/start").status_code == 303
        text = owner.get("/review").text
        assert text.count(APPLICANT_EMAIL) == 1
        ref = re.search(r'name="ref" value="([^"]+)"', text).group(1)
        assert owner.post("/review/decision", data={"ref":ref,"decision":"approve"}).status_code == 303
        assert "approved" in owner.get("/review").text
        assert snapshot(store) == (1, 0, 0)


def test_identity_review_uses_reverified_account_and_separate_owner_session(tmp_path, provider):
    settings = replace(SETTINGS, origin=ORIGIN)
    store = fixture_store(tmp_path, provider)
    with store.write() as (db, now):
        db.execute("INSERT INTO applications VALUES (?,?,'closed',?,?)",
                   (APPLICANT_EMAIL, SECOND.subject, now - 900_000, "closed-fixture"))
    state = Sessions(tmp_path / "owner", clock=lambda: provider.now)
    common = dict(base_url=ORIGIN, client=("127.0.0.1", 40002), follow_redirects=False)
    app = factory(settings, state, store, provider)
    with TestClient(app, **common, headers={"Origin": ORIGIN}) as candidate, TestClient(
        app, **common, headers={"Origin": ORIGIN, "x-goog-iap-jwt-assertion": provider.assertion()},
    ) as owner:
        assert login(candidate, "/request-access/start").status_code == 303
        assert "Request received" in candidate.post("/request-access/recovery").text
        assert candidate.get("/review").status_code == 403
        assert login(owner, "/auth/start").status_code == 303
        # The only reference displayed is the recovery, not an approval row.
        review = owner.get("/review").text
        assert "Resolve identity conflict" in review and ">Approve<" not in review
        ref = re.search(r'name="ref" value="([^"]+)"', review).group(1)
        assert candidate.post("/review/recovery", data={"ref":ref}).status_code == 403
        assert owner.post("/review/recovery", data={"ref":ref}).status_code == 303
        assert ">Approve<" not in owner.get("/review").text

        response = candidate.post("/request-access/submit", data={
            "email":APPLICANT_EMAIL,"confirmation":token(candidate),
        })
        assert "Request received" in response.text and ">Approve<" in owner.get("/review").text
    with store.write() as (db, _):
        assert db.execute("SELECT subject FROM applications").fetchone()[0] == principal_key(GOOGLE_PREFIX + APPLICANT_SUB)
        assert db.execute("SELECT subject FROM archived_applications").fetchone()[0] == SECOND.subject
    assert snapshot(store) == (1, 0, 0)


@pytest.mark.skipif(os.environ.get("INVITATION_BROWSER") != "1", reason="opt-in loopback Chrome check")
def test_request_access_in_chrome(tmp_path, provider, record_testsuite_property):
    store = fixture_store(tmp_path, provider)
    state = Sessions(tmp_path / "owner", clock=lambda: provider.now)
    output = run_staging_browser(
        tmp_path, provider, lambda settings: factory(settings, state, store, provider), "--intake",
    )
    record_testsuite_property("intake_signin_fixture", output.strip())
    assert snapshot(store) == (1, 0, 0)
    with store.write() as (db, _):
        assert db.execute("SELECT state FROM applications").fetchone()[0] == "approved"
