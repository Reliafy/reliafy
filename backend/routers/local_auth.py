"""Local accounts over HTTP (``AUTH_PROVIDER=local``): sign-in, sign-out, the
first administrator, set-password links, and the organisation page's API.

Every route answers 404 unless local accounts are on, so a Firebase
deployment (reliafy.com) has none of them.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from backend import config
from backend import local_accounts as la
from backend.auth import get_current_user
from backend.db import get_session
from backend.request_ip import client_ip

logger = logging.getLogger(__name__)
router = APIRouter()


def _local_only() -> None:
    if not config.LOCAL_AUTH:
        raise HTTPException(status_code=404, detail="Not Found")


def _json_only(request: Request) -> None:
    """Sign-in forms post JSON: a cross-site HTML form can't, so this (with
    SameSite cookies) keeps another site from signing a browser in or out."""
    if not (request.headers.get("content-type") or "").lower().startswith("application/json"):
        raise HTTPException(status_code=415, detail="Send JSON.")


def _refused(exc: la.LocalAuthError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


def _cookie_kwargs() -> dict:
    return {"secure": config.SESSION_COOKIE_SECURE, "samesite": "lax", "path": "/",
            "max_age": int(config.LOCAL_SESSION_MAX_HOURS * 3600)}


def _signed_in(response: Response, db, account: dict) -> dict:
    token, csrf = la.start_session(db, account)
    response.set_cookie(la.SESSION_COOKIE, token, httponly=True, **_cookie_kwargs())
    response.set_cookie(la.CSRF_COOKIE, csrf, httponly=False, **_cookie_kwargs())
    return _session_view(account)


def _session_view(account: dict) -> dict:
    return {
        "user": {
            "uid": account["_id"], "email": account["email"], "name": account.get("name") or "",
            "role": account.get("role", "member"),
            "must_change_password": bool(account.get("must_change_password")),
        },
    }


def _base_url(request: Request) -> str:
    return config.PUBLIC_BASE_URL or str(request.base_url).rstrip("/")


# ---- Sign-in -----------------------------------------------------------------------

@router.get("/api/auth/local/status", dependencies=[Depends(_local_only)])
def status(db=Depends(get_session)) -> dict:
    """Public: whether the first administrator still has to be set up."""
    return {"setup_needed": la.setup_needed(db), "organisation": config.LOCAL_ORG_NAME}


@router.post("/api/auth/local/setup", dependencies=[Depends(_local_only), Depends(_json_only)])
def setup(request: Request, response: Response, email: str = Body(...), password: str = Body(...),
          name: str = Body(default=""), db=Depends(get_session)):
    """The one-time setup: the first administrator, while there are no accounts."""
    if not la.setup_needed(db):
        return JSONResponse(status_code=409, content={"detail": "Setup is already done: sign in instead."})
    try:
        account = la.create_account(db, email, name, "admin", password=password)
    except la.LocalAuthError as exc:
        return _refused(exc)
    logger.info("First administrator created through the setup page")
    return _signed_in(response, db, account)


@router.post("/api/auth/local/login", dependencies=[Depends(_local_only), Depends(_json_only)])
def login(request: Request, response: Response, email: str = Body(...), password: str = Body(...),
          db=Depends(get_session)):
    try:
        account = la.authenticate(db, email, password, ip=client_ip(request))
    except la.LocalAuthError as exc:
        if exc.status in (401, 429):
            logger.info("Local sign-in refused")
        return _refused(exc)
    return _signed_in(response, db, account)


@router.post("/api/auth/local/logout", dependencies=[Depends(_local_only)])
def logout(request: Request, response: Response, db=Depends(get_session)) -> dict:
    la.end_session(db, request.cookies.get(la.SESSION_COOKIE))
    response.delete_cookie(la.SESSION_COOKIE, path="/")
    response.delete_cookie(la.CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/api/auth/local/session", dependencies=[Depends(_local_only)])
def session(user: dict = Depends(get_current_user), db=Depends(get_session)):
    account = la.get_account(db, user["uid"])
    return _session_view(account)


@router.post("/api/auth/local/password", dependencies=[Depends(_local_only)])
def change_password(request: Request, response: Response, current: str = Body(...), new: str = Body(...),
                    user: dict = Depends(get_current_user), db=Depends(get_session)):
    """Change your own password. Every other sign-in of yours ends."""
    try:
        la.change_own_password(db, user["uid"], current, new)
    except la.LocalAuthError as exc:
        return _refused(exc)
    la.end_sessions(db, user["uid"])
    return _signed_in(response, db, la.get_account(db, user["uid"]))


@router.get("/api/auth/local/password-link", dependencies=[Depends(_local_only)])
def password_link(token: str, db=Depends(get_session)):
    account = la.password_link_account(db, token)
    if account is None:
        return JSONResponse(status_code=410, content={
            "detail": "This link has expired or was already used. Ask your administrator for a new one."})
    return {"email": account["email"], "name": account.get("name") or ""}


@router.post("/api/auth/local/password-link", dependencies=[Depends(_local_only), Depends(_json_only)])
def use_password_link(response: Response, token: str = Body(...), password: str = Body(...),
                      db=Depends(get_session)):
    try:
        account = la.use_password_link(db, token, password)
    except la.LocalAuthError as exc:
        return _refused(exc)
    return _signed_in(response, db, account)


# ---- The organisation page (administrators) ----------------------------------------

def _admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("org_role") != "admin":
        raise HTTPException(status_code=403, detail="Only an administrator can manage people.")
    return user


def _account_checks(db) -> str | None:
    """A reason no more accounts may be active (an extension's limit), or None."""
    from backend import extensions

    for check in extensions.account_checks():
        try:
            reason = check(db)
        except Exception:  # noqa: BLE001 - a broken check never blocks the page
            logger.exception("account check failed")
            continue
        if reason:
            return reason
    return None


def _credential(request: Request, db, account: dict, method: str) -> dict:
    """A way in for ``account``: a one-time link (emailed too when SMTP is set
    up) or a temporary password, shown once."""
    if method == "password":
        temp = la.temporary_password()
        la.set_password(db, account["_id"], temp, temporary=True)
        la.end_sessions(db, account["_id"])
        return {"temporary_password": temp}
    token = la.issue_password_link(db, account["_id"])
    url = la.password_link_url(token, _base_url(request))
    return {"link": url, "link_hours": la.LINK_HOURS, "emailed": la.email_link(account, url, config.LOCAL_ORG_NAME)}


@router.get("/api/org/users", dependencies=[Depends(_local_only)])
def list_users(user: dict = Depends(_admin), db=Depends(get_session)) -> dict:
    accounts = [la.public(a) for a in la.list_accounts(db)]
    return {"users": accounts, "organisation": config.LOCAL_ORG_NAME,
            "roles": [{"id": r, "label": la.ROLE_LABELS[r]} for r in la.ROLES],
            "limit": _account_checks(db)}


@router.post("/api/org/users", dependencies=[Depends(_local_only), Depends(_json_only)])
def add_user(request: Request, email: str = Body(...), name: str = Body(default=""),
             role: str = Body(default="member"), method: str = Body(default="link"),
             user: dict = Depends(_admin), db=Depends(get_session)):
    if (reason := _account_checks(db)):
        return JSONResponse(status_code=409, content={"detail": reason})
    try:
        account = la.create_account(db, email, name, role, created_by=user["uid"])
    except la.LocalAuthError as exc:
        return _refused(exc)
    logger.info("Local account added")
    return {"user": la.public(la.get_account(db, account["_id"])),
            **_credential(request, db, account, method)}


@router.patch("/api/org/users/{uid}", dependencies=[Depends(_local_only), Depends(_json_only)])
def update_user(uid: str, role: str | None = Body(default=None), disabled: bool | None = Body(default=None),
                name: str | None = Body(default=None), user: dict = Depends(_admin), db=Depends(get_session)):
    current = la.get_account(db, uid)
    if current is None:
        return JSONResponse(status_code=404, content={"detail": "No such account."})
    if disabled is False and current.get("disabled") and (reason := _account_checks(db)):
        return JSONResponse(status_code=409, content={"detail": reason})
    try:
        account = la.update_account(db, uid, role=role, disabled=disabled, name=name, actor=user)
    except la.LocalAuthError as exc:
        return _refused(exc)
    return {"user": la.public(account)}


@router.post("/api/org/users/{uid}/reset", dependencies=[Depends(_local_only)])
def reset_user(request: Request, uid: str, method: str = Body(default="link", embed=True),
               user: dict = Depends(_admin), db=Depends(get_session)):
    account = la.get_account(db, uid)
    if account is None:
        return JSONResponse(status_code=404, content={"detail": "No such account."})
    if account.get("disabled"):
        return JSONResponse(status_code=409, content={"detail": "Enable the account first."})
    return {"user": la.public(account), **_credential(request, db, account, method)}


@router.get("/api/org/diagnostics", dependencies=[Depends(_local_only)])
def diagnostics_bundle(days: int = 7, user: dict = Depends(_admin), db=Depends(get_session)) -> Response:
    """The diagnostic bundle (backend/diagnostics.py) as a download. It holds
    no data; its README lists what's inside."""
    from datetime import datetime, timezone

    from backend import diagnostics

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Response(content=diagnostics.build(days, db), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="reliafy-diagnostics-{stamp}.zip"',
                             "Cache-Control": "no-store"})
