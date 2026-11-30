"""Owner-authenticated rehearsal routes. All applicant roles and effects are simulated."""

from html import escape
from pathlib import Path
import secrets
from string import Template
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .app import create_app
from .firestore_sessions import FirestoreSessions
from .google import Settings
from .rehearsal_store import OTHER_APPLICANT, RECIPIENT, ActionRejected, CaseMissing, Rehearsals
from .serve import serve
from .sessions import session_store_from_env

MAX_FORM_BYTES = 1024
TEMPLATE = Template(Path(__file__).with_name("access.html").read_text(encoding="utf-8"))
STYLES = Path(__file__).with_name("access.css").read_text(encoding="utf-8")


def page(title, content, *, status=200):
    return HTMLResponse(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title>'
        f'<main><h1>{title}</h1>{content}</main></html>',
        status_code=status,
    )


def action_form(path, caption, fields=""):
    return f'<form method="post" action="{path}">{fields}<button type="submit">{caption}</button></form>'


def access_screen(title, content):
    return HTMLResponse(TEMPLATE.substitute(title=escape(title), content=content))


def rehearsal_home(bound):
    if bound:
        return access_screen(
            "Enrolled owner verified",
            '<p><a class="primary" href="/request-access">Request access</a></p>'
            '<p><a href="/rehearsal">Open synthetic invitation rehearsal</a></p>'
            + action_form("/auth/logout", "End identity session"),
        )
    return access_screen(
        "Verify your Google account",
        '<p>Sign in with the authorized staging owner account.</p>'
        + action_form("/auth/start", "Sign in with Google")
        + '<p><a href="/request-access">Request access</a></p>',
    )


def case_call(method, *args, **kwargs):
    try:
        return method(*args, **kwargs)
    except CaseMissing:
        raise HTTPException(404, "Rehearsal case unavailable") from None
    except ActionRejected:
        raise HTTPException(409, "This simulated action is unavailable or the code is invalid") from None


def case_page(path, row, now):
    phase = row["phase"]
    receipts = int("receipt_id" in row)
    label = "expired" if phase == "sent" and now >= row["redeem_by"] else phase
    content = [
        '<p>Only the signed-in owner can use this rehearsal. Recipient and applicant are synthetic roles.</p>',
        f'<p>Request status: <strong>{escape(label)}</strong></p>',
    ]
    if phase == "requested":
        content.append(action_form(f"{path}/approve", "Approve synthetic request"))
    if phase == "approved":
        content.append(action_form(f"{path}/send", "Send synthetic invitation"))
    if phase == "sent" and row["sent_at"] <= now < row["redeem_by"]:
        code = escape(row["mailbox_code"])
        expiry = escape(row["redeem_by"].isoformat())
        fields = (
            f'<label>Simulated actor <select name="actor"><option value="{RECIPIENT}">Recipient</option>'
            f'<option value="{OTHER_APPLICANT}">Other applicant</option></select></label> '
            '<label>Invitation code <input name="code" required maxlength="32" autocomplete="off"></label> '
        )
        content.extend((
            f'<section><h2>Synthetic mailbox</h2><p>Invitation code: <code>{code}</code></p>'
            f'<p>Redeem before <time>{expiry}</time> (UTC).</p></section>',
            action_form(f"{path}/redeem", "Redeem synthetic invitation", fields),
        ))
    if phase in ("sent", "redeemed"):
        content.append(action_form(f"{path}/revoke", "Revoke synthetic access"))
    content.extend((
        f'<p><a href="{path}/workspace/{RECIPIENT}">Check simulated recipient access</a></p>',
        f'<section><h2>Rehearsal report</h2><p>Synthetic deliveries: {receipts}</p>'
        '<p>Real deliveries: 0 · External grants: 0</p></section>',
        '<p><a href="/request-access">Start another rehearsal</a></p>',
    ))
    return page("Synthetic invitation rehearsal", "".join(content))


async def redemption_fields(request):
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Use the rehearsal form")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_FORM_BYTES:
            raise HTTPException(413, "Rehearsal form is too large")
        body.extend(chunk)
    try:
        fields = parse_qs(body.decode("utf-8"), strict_parsing=True, max_num_fields=2)
        if set(fields) == {"actor", "code"}:
            actor, code = fields["actor"], fields["code"]
            if len(actor) == len(code) == 1 and len(code[0]) == 32:
                return actor[0], code[0]
    except ValueError:
        pass
    raise HTTPException(400, "Invalid rehearsal form")


def rehearsal_routes(store, owner, scope, current_iap, has_owner_session):
    router = APIRouter()

    @router.get("/access.css")
    def styles(_principal=Depends(current_iap)):
        return Response(STYLES, media_type="text/css")

    @router.get("/request-access")
    def request_access(request: Request, principal=Depends(current_iap)):
        if not has_owner_session(request, principal):
            content = (
                '<p>This is a staging rehearsal, not public registration. '
                'Verify the authorized owner account, then choose Request access.</p>'
                + action_form("/auth/start", "Sign in with Google")
            )
        else:
            path = f"/rehearsal/{secrets.token_urlsafe(16)}/request"
            content = (
                '<p>Synthetic applicant: <strong>recipient@example.test</strong></p>'
                '<p>This does not send email or grant access to the live workspace.</p>'
                + action_form(path, "Submit synthetic request")
            )
        return access_screen("Request access", content + '<p><a href="/">Back to staging home</a></p>')

    cases = APIRouter(prefix="/rehearsal")

    @cases.get("")
    def index(principal=Depends(owner)):
        path = f"/rehearsal/{secrets.token_urlsafe(16)}/request"
        return page("Synthetic invitation rehearsal", action_form(path, "Create synthetic request"))

    @cases.get("/{case_id}")
    def show(case_id: str, principal=Depends(owner)):
        row = case_call(store.read, principal, scope, case_id)
        return case_page(f"/rehearsal/{case_id}", row, store.now())

    @cases.get("/{case_id}/workspace/{actor}")
    def workspace(case_id: str, actor: str, principal=Depends(owner)):
        row = case_call(store.read, principal, scope, case_id)
        allowed = actor == RECIPIENT and row["phase"] == "redeemed"
        result = "Simulated recipient access granted" if allowed else "Simulated recipient access denied"
        return page(result, f'<p><a href="/rehearsal/{case_id}">Return to rehearsal</a></p>',
                    status=200 if allowed else 403)

    @cases.post("/{case_id}/redeem")
    async def redeem(case_id: str, request: Request, principal=Depends(owner)):
        actor, code = await redemption_fields(request)
        await run_in_threadpool(case_call, store.apply, principal, scope, case_id, "redeem",
                                actor=actor, code=code)
        return RedirectResponse(f"/rehearsal/{case_id}", status_code=303)

    @cases.post("/{case_id}/{action}")
    def change(case_id: str, action: str, principal=Depends(owner)):
        if action == "request":
            case_call(store.request, principal, scope, case_id)
        elif action in ("approve", "send", "revoke"):
            case_call(store.apply, principal, scope, case_id, action)
        else:
            raise HTTPException(404, "Unknown rehearsal action")
        return RedirectResponse(f"/rehearsal/{case_id}", status_code=303)

    router.include_router(cases)
    return router


def create_rehearsal_app(settings, sessions, store, **kwargs):
    if settings.mode != "enrolled":
        raise ValueError("The rehearsal requires an explicitly enrolled owner")
    return create_app(
        settings, sessions,
        owner_routes=lambda *proofs: rehearsal_routes(store, *proofs),
        owner_home=rehearsal_home,
        **kwargs,
    )


def from_env():
    settings = Settings.from_env()
    if settings.mode != "enrolled":
        raise ValueError("The rehearsal requires an explicitly enrolled owner")
    sessions = session_store_from_env()
    if not isinstance(sessions, FirestoreSessions):
        raise ValueError("The rehearsal requires the durable staging database")
    return create_rehearsal_app(settings, sessions, Rehearsals(sessions.client))


if __name__ == "__main__":
    serve("invitations.staging.rehearsal:from_env")
