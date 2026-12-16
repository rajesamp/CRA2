"""Loopback-only request intake for signed synthetic browser checks."""

from html import escape
import os
from pathlib import Path
import secrets
from string import Template
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
import httpx

from invitations.admission import Admission, Busy, Closed
from invitations.policy import Outcome, Principal

from .app import create_app
from .google import Denied, GOOGLE_ISSUERS, GOOGLE_PREFIX, GoogleIdentity, principal_key
from .sessions import ATTEMPT_SECONDS, SESSION_SECONDS, Sessions, digest

APPLICANT = "__Host-cra2-fixture-applicant"
ATTEMPT = "__Host-cra2-fixture-attempt"
TEMPLATE = Template(Path(__file__).with_name("access.html").read_text(encoding="utf-8"))
STYLE = Path(__file__).with_name("access.css").read_text(encoding="utf-8")
CALLBACK = "/request-access/callback"


def panel(title, html):
    return HTMLResponse(TEMPLATE.substitute(title=escape(title), content=html))


def form(path, label, **fields):
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'
        for name, value in fields.items()
    )
    return f'<form action="{path}" method="post">{hidden}<button>{label}</button></form>'


def cookie(response, name, value, duration):
    response.set_cookie(
        name, value, max_age=duration, path="/", secure=True, httponly=True, samesite="lax",
    )
    return response


def incoming_cookie(request, key):
    value = request.cookies.get(key, "")
    return value if 0 < len(value) <= 128 else ""


async def fields(request, *names):
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Use the request form")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 1024:
            raise HTTPException(413, "Form exceeds the size limit")
        body.extend(chunk)
    try:
        parsed = parse_qs(body.decode(), max_num_fields=len(names), strict_parsing=True)
        if set(parsed) == set(names) and all(len(x) == 1 for x in parsed.values()):
            return [parsed[n][0] for n in names]
    except ValueError:
        pass
    raise HTTPException(400, "Check the request form")


def create_intake_app(settings, owner_sessions, store, *, transport):
    """Provide fixture routes with independent applicant and signed owner sessions."""
    if (
        os.environ.get("K_SERVICE")
        or urlsplit(settings.origin).hostname != "127.0.0.1"
        or settings.mode != "enrolled"
        or not isinstance(transport, httpx.MockTransport)
    ):
        raise ValueError("Use an enrolled, loopback-only synthetic identity fixture")

    owner = Principal(settings.owner_pin, settings.owner_email)
    # Store checks the configured owner at creation. Check the app uses that identity.
    with store.write() as (db, _):
        if tuple(db.execute("SELECT owner_sub,owner_email FROM settings").fetchone()) != (
            owner.subject, owner.email,
        ):
            raise ValueError("Fixture owner mismatch")
    admission = Admission(store, owner)
    attempts = Sessions(store.directory / "applicant-attempts", clock=store.clock)
    scope = "fixture-applicant-" + settings.scope_key
    callback_url = settings.origin + CALLBACK

    def applicant(request):
        sid = incoming_cookie(request, APPLICANT)
        with store.write() as (db, now):
            row = db.execute(
                "SELECT subject,email,proved FROM intake_sessions WHERE sid=? AND expires>?",
                (digest(sid), now),
            ).fetchone() if sid else None
        return (Principal(row["subject"], row["email"]), sid, row["proved"]) if row else None

    def owner_routes(enrolled_owner, _scope, _iap, _owner_session):
        router = APIRouter()

        @router.get("/access.css")
        def styles():
            return Response(STYLE, media_type="text/css")

        @router.get("/start")
        def landing(request_access: bool = True):
            html = '<p><a href="/">Sign in with Google</a></p>'
            if request_access:
                html += '<p><a href="/request-access">Request access</a></p>'
            return panel("Change Risk Advisor", html)

        @router.get("/request-access")
        def access(request: Request):
            current = applicant(request)
            signin = form("/request-access/start", "Sign in with Google")
            if current is None:
                return panel("Request access", signin)
            actor, sid, _ = current
            try:
                confirmation = admission.issue_confirmation(actor, sid)
            except (Busy, Closed):
                return PlainTextResponse("Request intake unavailable. Try again later.", 503)
            return panel(
                "Request access",
                f"<p>Verified Google account {escape(actor.email)}</p>"
                '<form action="/request-access/submit" method="post">'
                f'<input type="hidden" name="confirmation" value="{escape(confirmation, quote=True)}">'
                f'<label>Your email <input name="email" type="email" maxlength="254" '
                f'value="{escape(actor.email, quote=True)}" required></label>'
                "<button>Submit request</button></form>"
                + form("/request-access/recovery", "Request identity review")
                + form("/request-access/start", "Verify Google account again"),
            )

        @router.post("/request-access/start")
        def start_applicant(request: Request):
            sid, attempt = attempts.start(incoming_cookie(request, ATTEMPT), "applicant", scope)
            # Use the standard Google parameters and the fixture's local provider.
            # The test host serves the provider and only the mock transport can exchange its code.
            with httpx.Client(transport=transport, trust_env=False) as client:
                destination = GoogleIdentity(settings, client).authorization_url(
                    attempt.state, attempt.nonce, attempt.challenge, callback=callback_url,
                )
            response = RedirectResponse("/__fixture/authorize?" + urlsplit(destination).query, 303)
            previous = incoming_cookie(request, APPLICANT)
            if previous:
                with store.write() as (db, _now):
                    db.execute("DELETE FROM intake_sessions WHERE sid=?", (digest(previous),))
            cookie(response, APPLICANT, "", 0)
            return cookie(response, ATTEMPT, sid, ATTEMPT_SECONDS)

        @router.get(CALLBACK)
        def applicant_callback(request: Request):
            query = request.query_params
            states, codes, issuer = (
                query.getlist("state"), query.getlist("code"), query.getlist("iss"),
            )
            if (
                "error" in query or len(states) != 1 or not 0 < len(states[0]) <= 128
                or len(codes) != 1 or not 0 < len(codes[0]) <= 2048 or not codes[0].isascii()
                or (issuer and (len(issuer) != 1 or issuer[0] not in GOOGLE_ISSUERS))
            ):
                raise Denied()
            sid = incoming_cookie(request, ATTEMPT)
            nonce, verifier = attempts.consume(sid, states[0], "applicant", scope)
            with httpx.Client(transport=transport, trust_env=False, follow_redirects=False) as client:
                claims = GoogleIdentity(settings, client).verify_code(
                    codes[0], verifier, nonce, callback=callback_url,
                )
            attempts.forget(sid)
            try:
                actor = Principal(principal_key(GOOGLE_PREFIX + claims["sub"]), claims["email"])
            except ValueError:
                raise Denied() from None
            if not actor.email.endswith(".test") or owner.email == actor.email or owner.subject == actor.subject:
                raise Denied()
            fresh = secrets.token_urlsafe(32)
            with store.write() as (db, now):
                db.execute("DELETE FROM intake_sessions WHERE expires<=?", (now,))
                db.execute(
                    "INSERT INTO intake_sessions VALUES (?,?,?,?,?)",
                    (digest(fresh), actor.subject, actor.email, now, now + SESSION_SECONDS),
                )
            response = RedirectResponse("/request-access", 303)
            cookie(response, ATTEMPT, "", 0)
            return cookie(response, APPLICANT, fresh, SESSION_SECONDS)

        @router.post("/request-access/submit")
        async def submit(request: Request):
            current = await run_in_threadpool(applicant, request)
            if current is None:
                raise Denied()
            actor, sid, _ = current
            email, confirmation = await fields(request, "email", "confirmation")
            try:
                decision = await run_in_threadpool(
                    admission.submit, actor, email, confirmation, confirmation_session=sid,
                )
            except Closed:
                return panel("Start a fresh request", '<p><a href="/request-access">Request access</a></p>')
            except Busy:
                return PlainTextResponse("Request intake is busy. Try again later.", 503)
            except ValueError as exc:
                raise HTTPException(400, "Check the request form") from exc
            if decision.outcome == Outcome.RESUBMIT:
                title = "Start a fresh request"
            elif decision.outcome == Outcome.CORRECT:
                title = "Use your verified email"
            elif decision.reason == "intake_limit":
                return PlainTextResponse("Request intake is busy. Try again later.", 503)
            else:
                title = "Request received"
            return panel(title, '<p><a href="/request-access">Return to Request access</a></p>')

        @router.post("/request-access/recovery")
        def recover(request: Request):
            current = applicant(request)
            if current is None:
                raise Denied()
            actor, _, verified_at = current
            try:
                admission.request_recovery(actor, verified_at=verified_at)
            except Closed:
                return panel("Verify your Google account", form("/request-access/start", "Verify Google account again"))
            except Busy:
                return PlainTextResponse("Identity review is busy. Try again later.", 503)
            return panel("Request received", '<p><a href="/request-access">Return to Request access</a></p>')

        @router.get("/review")
        def review(_=Depends(enrolled_owner)):
            contents = ["<h2>Pending requests</h2>"]
            for row in admission.preview(owner):
                contents.append(f'<article><p>{escape(row["email"])} · {escape(row["state"])}</p>')
                if row["state"] == "pending":
                    contents.append(form("/review/decision", "Approve", ref=row["ref"], decision="approve"))
                    contents.append(form("/review/decision", "Deny", ref=row["ref"], decision="deny"))
                contents.append("</article>")
            contents.append("<h2>Identity recovery</h2>")
            for row in admission.recoveries(owner):
                contents.append(
                    f'<article><p>{escape(row["email"])}</p>'
                    + form("/review/recovery", "Resolve identity conflict", ref=row["ref"])
                    + "</article>"
                )
            return panel("Owner review", "".join(contents))

        @router.post("/review/decision")
        async def decide(request: Request, _=Depends(enrolled_owner)):
            ref, decision = await fields(request, "ref", "decision")
            if decision not in {"approve", "deny"}:
                raise HTTPException(400, "Choose approve or deny")
            try:
                await run_in_threadpool(admission.decide, owner, ref, decision)
            except Closed as exc:
                raise HTTPException(409, "Request is unavailable") from exc
            return RedirectResponse("/review", 303)

        @router.post("/review/recovery")
        async def reconcile(request: Request, _=Depends(enrolled_owner)):
            (ref,) = await fields(request, "ref")
            try:
                await run_in_threadpool(admission.resolve_recovery, owner, ref)
            except Closed as exc:
                raise HTTPException(409, "Recovery is unavailable") from exc
            return RedirectResponse("/review", 303)

        return router

    def owner_home(bound):
        if bound:
            return panel("Enrolled owner verified", '<p><a href="/review">Owner review</a></p>')
        return panel("Verify your Google account", form("/auth/start", "Sign in with Google"))

    app = create_app(settings, owner_sessions, transport=transport,
                     owner_routes=owner_routes, owner_home=owner_home)

    @app.middleware("http")
    async def loopback_only(request, call_next):
        if request.client is None or request.client.host != "127.0.0.1":
            return PlainTextResponse("Use the loopback fixture", 403)
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path == "/auth/start" and response.status_code == 303:
            response.headers["location"] = "/__fixture/authorize?" + urlsplit(response.headers["location"]).query
        return response

    return app
