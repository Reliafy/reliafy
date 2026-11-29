"""Local accounts: email-and-password sign-in kept in this app's own database.

For a self-hosted organisation (``AUTH_PROVIDER=local``). Reliafy.com keeps
Firebase; nothing here runs there.

* **Accounts** (``local_accounts``): one document per person, ``_id`` is the uid
  every record's ``owner_id`` uses, so the rest of the app sees the same user
  shape as with Firebase (``uid, email, name, email_verified``). Passwords are
  argon2id hashes; a plain password is never stored or logged.
* **Roles:** ``admin`` (manages people), ``member`` (works as usual) and
  ``read_only`` (signs in, views and exports; nothing that saves or runs).
  A disabled account can't sign in, and its sessions and API tokens stop.
* **Sessions** (``local_sessions``): a random token in an HttpOnly cookie,
  stored only as its SHA-256. Each session has a CSRF token, sent back by the
  app in ``X-CSRF-Token`` on every request that changes something.
* **Set-password links** (``local_password_links``): one-time, short-lived,
  stored as a hash. An admin adds a person and hands them the link (or a
  temporary password shown once); with SMTP set up the link is emailed too.
* **The organisation:** one team every account belongs to, so everyone works in
  one shared workspace. It's made with the first administrator.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from backend import config

logger = logging.getLogger(__name__)

ROLES = ("admin", "member", "read_only")
ROLE_LABELS = {"admin": "Administrator", "member": "Member", "read_only": "Read-only"}
SESSION_COOKIE = "reliafy_session"
CSRF_COOKIE = "reliafy_csrf"
CSRF_HEADER = "x-csrf-token"
MIN_PASSWORD = 10
MAX_PASSWORD = 256
LINK_HOURS = 72
ORG_TEAM_FLAG = "organisation"
# Failed sign-ins per address and per client address in a window.
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_ATTEMPTS_PER_EMAIL = 10
LOGIN_ATTEMPTS_PER_IP = 50


class LocalAuthError(ValueError):
    """A refusal with a message for the person (and an HTTP status)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    """Mongo hands datetimes back without a zone: they're UTC."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _norm_email(email) -> str:
    return str(email or "").strip().lower()


# ---- Passwords ---------------------------------------------------------------

_hasher = None


def _ph():
    global _hasher
    if _hasher is None:
        from argon2 import PasswordHasher

        _hasher = PasswordHasher()  # argon2id, the library's current defaults
    return _hasher


def hash_password(password: str) -> str:
    return _ph().hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    from argon2.exceptions import InvalidHashError, VerificationError

    if not stored:
        # Same work as a real check, so a missing account takes as long.
        try:
            _ph().verify(_dummy_hash(), password)
        except (VerificationError, InvalidHashError):
            pass
        return False
    try:
        return _ph().verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


_dummy = None


def _dummy_hash() -> str:
    global _dummy
    if _dummy is None:
        _dummy = _ph().hash(secrets.token_urlsafe(16))
    return _dummy


def check_password_rules(password, email: str = "") -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise LocalAuthError(f"Use a password of at least {MIN_PASSWORD} characters.", 422)
    if len(password) > MAX_PASSWORD:
        raise LocalAuthError(f"Keep the password to {MAX_PASSWORD} characters or fewer.", 422)
    if email and password.strip().lower() == _norm_email(email):
        raise LocalAuthError("Don't use your email address as the password.", 422)
    return password


def temporary_password() -> str:
    """A password to read out or paste once: 4 groups of 4, no look-alikes."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))


# ---- Indexes and the first administrator -------------------------------------

def init(db) -> None:
    """Indexes, then the first administrator from env when there's none yet."""
    db.local_accounts.create_index([("email_lc", 1)], unique=True)
    db.local_sessions.create_index([("uid", 1)])
    db.local_sessions.create_index([("expires_at", 1)], expireAfterSeconds=0)
    db.local_password_links.create_index([("expires_at", 1)], expireAfterSeconds=0)
    if config.LOCAL_ADMIN_EMAIL and config.LOCAL_ADMIN_PASSWORD and not has_accounts(db):
        try:
            create_account(db, config.LOCAL_ADMIN_EMAIL, config.LOCAL_ADMIN_NAME,
                           "admin", password=config.LOCAL_ADMIN_PASSWORD)
            logger.info("First administrator created from LOCAL_ADMIN_EMAIL")
        except LocalAuthError:
            logger.error("LOCAL_ADMIN_PASSWORD doesn't meet the password rules; no administrator was created")


def has_accounts(db) -> bool:
    return db.local_accounts.find_one({}, {"_id": 1}) is not None


def setup_needed(db) -> bool:
    """True until the first account exists (the sign-in page then offers setup)."""
    return not has_accounts(db)


# ---- The organisation ------------------------------------------------------------

def org_team(db) -> dict | None:
    return db.teams.find_one({ORG_TEAM_FLAG: True})


def _member_entry(account: dict) -> dict:
    return {"uid": account["_id"], "email": account["email"], "name": account.get("name"),
            "role": "owner" if account.get("role") == "admin" else "member", "added_at": _now()}


def _ensure_org(db, account: dict) -> dict:
    """The organisation team, with ``account`` in it (made on first use)."""
    team = org_team(db)
    if team is None:
        team = {
            "_id": uuid.uuid4().hex, "name": config.LOCAL_ORG_NAME, ORG_TEAM_FLAG: True,
            "owner_uid": account["_id"], "members": [_member_entry(account)], "invites": [],
            "created_at": _now(), "updated_at": _now(),
        }
        db.teams.insert_one(team)
        return team
    if not any(m["uid"] == account["_id"] for m in team.get("members", [])):
        db.teams.update_one({"_id": team["_id"]},
                            {"$push": {"members": _member_entry(account)}, "$set": {"updated_at": _now()}})
    return team


def _sync_org_member(db, account: dict) -> None:
    """Keep the team's member entry in step with the account (role, removal)."""
    team = org_team(db)
    if team is None:
        return
    if account.get("disabled"):
        # Kept as a member (their work stays theirs and the team's); they just can't sign in.
        return
    db.teams.update_one(
        {"_id": team["_id"], "members.uid": account["_id"]},
        {"$set": {"members.$.role": "owner" if account.get("role") == "admin" else "member",
                  "members.$.name": account.get("name")}},
    )


# ---- Accounts ----------------------------------------------------------------------

def public(account: dict) -> dict:
    """An account as the organisation page shows it (no hash, no secrets)."""
    def iso(v):
        v = _aware(v)
        return v.isoformat() if v else None

    return {
        "uid": account["_id"], "email": account["email"], "name": account.get("name") or "",
        "role": account.get("role", "member"), "disabled": bool(account.get("disabled")),
        "created_at": iso(account.get("created_at")), "last_login": iso(account.get("last_login")),
        "password_set": bool(account.get("password_hash")),
        "must_change_password": bool(account.get("must_change_password")),
    }


def _clean_name(name) -> str:
    from backend.services.email import clean_text

    return clean_text(name, 80) or ""


def create_account(db, email, name, role: str, *, password: str | None = None,
                   created_by: str | None = None, temporary: bool = False) -> dict:
    email_lc = _norm_email(email)
    if not email_lc or "@" not in email_lc or len(email_lc) > 254 or " " in email_lc:
        raise LocalAuthError("Enter a valid email address.", 422)
    if role not in ROLES:
        raise LocalAuthError("Pick a role: administrator, member or read-only.", 422)
    if db.local_accounts.find_one({"email_lc": email_lc}, {"_id": 1}):
        raise LocalAuthError("Someone with that email address already has an account.", 409)
    doc = {
        "_id": f"lu_{uuid.uuid4().hex}", "email": email_lc, "email_lc": email_lc,
        "name": _clean_name(name) or email_lc.split("@")[0], "role": role, "disabled": False,
        "password_hash": None, "must_change_password": False,
        "created_at": _now(), "created_by": created_by,
    }
    if password is not None:
        check_password_rules(password, email_lc)
        doc["password_hash"] = hash_password(password)
        doc["password_set_at"] = _now()
        doc["must_change_password"] = bool(temporary)
    db.local_accounts.insert_one(doc)
    _ensure_org(db, doc)
    return doc


def get_account(db, uid: str) -> dict | None:
    return db.local_accounts.find_one({"_id": uid})


def list_accounts(db) -> list[dict]:
    return list(db.local_accounts.find({}).sort("created_at", 1))


def active_count(db) -> int:
    return db.local_accounts.count_documents({"disabled": {"$ne": True}})


def _admins_left(db, excluding: str) -> int:
    return db.local_accounts.count_documents({"role": "admin", "disabled": {"$ne": True}, "_id": {"$ne": excluding}})


def update_account(db, uid: str, *, role: str | None = None, disabled: bool | None = None,
                   name=None, actor: dict | None = None) -> dict:
    account = get_account(db, uid)
    if account is None:
        raise LocalAuthError("No such account.", 404)
    changes: dict = {}
    if role is not None:
        if role not in ROLES:
            raise LocalAuthError("Pick a role: administrator, member or read-only.", 422)
        if account.get("role") == "admin" and role != "admin" and _admins_left(db, uid) == 0:
            raise LocalAuthError("Keep at least one administrator: make someone else one first.", 409)
        changes["role"] = role
    if disabled is not None:
        if disabled and actor and actor.get("uid") == uid:
            raise LocalAuthError("You can't disable your own account.", 409)
        if disabled and account.get("role") == "admin" and _admins_left(db, uid) == 0:
            raise LocalAuthError("Keep at least one administrator: make someone else one first.", 409)
        changes["disabled"] = bool(disabled)
    if name is not None:
        cleaned = _clean_name(name)
        if not cleaned:
            raise LocalAuthError("Enter a name.", 422)
        changes["name"] = cleaned
    if changes:
        changes["updated_at"] = _now()
        db.local_accounts.update_one({"_id": uid}, {"$set": changes})
        if changes.get("disabled"):
            end_sessions(db, uid)
        account = get_account(db, uid)
        _sync_org_member(db, account)
    return account


def set_password(db, uid: str, password: str, *, temporary: bool = False) -> None:
    account = get_account(db, uid)
    if account is None:
        raise LocalAuthError("No such account.", 404)
    check_password_rules(password, account["email"])
    db.local_accounts.update_one({"_id": uid}, {"$set": {
        "password_hash": hash_password(password), "password_set_at": _now(),
        "must_change_password": bool(temporary),
    }})


def change_own_password(db, uid: str, current: str, new: str) -> None:
    account = get_account(db, uid)
    if account is None or not verify_password(account.get("password_hash"), current or ""):
        raise LocalAuthError("That isn't your current password.", 403)
    set_password(db, uid, new)


# ---- One-time set-password links ---------------------------------------------------

def issue_password_link(db, uid: str) -> str:
    """A one-time token for ``/set-password?token=…`` (the old ones stop)."""
    token = secrets.token_urlsafe(32)
    db.local_password_links.delete_many({"uid": uid})
    db.local_password_links.insert_one({
        "_id": _digest(token), "uid": uid, "created_at": _now(),
        "expires_at": _now() + timedelta(hours=LINK_HOURS),
    })
    return token


def password_link_account(db, token: str) -> dict | None:
    link = db.local_password_links.find_one({"_id": _digest(token or "")})
    if not link or _aware(link["expires_at"]) <= _now():
        return None
    account = get_account(db, link["uid"])
    if not account or account.get("disabled"):
        return None
    return account


def use_password_link(db, token: str, password: str) -> dict:
    account = password_link_account(db, token)
    if account is None:
        raise LocalAuthError("This link has expired or was already used. Ask your administrator for a new one.", 410)
    set_password(db, account["_id"], password)
    db.local_password_links.delete_many({"uid": account["_id"]})
    end_sessions(db, account["_id"])
    return get_account(db, account["_id"])


def password_link_url(token: str, base_url: str) -> str:
    return f"{base_url.rstrip('/')}/set-password?token={token}"


def email_link(account: dict, url: str, org_name: str) -> bool:
    """Email a set-password link when SMTP is set up. True if it was sent."""
    from backend.services import email as email_service

    if not email_service.enabled():
        return False
    email_service.send(
        account["email"],
        f"Your account on {org_name}'s Reliafy",
        f"An account has been made for you on {org_name}'s Reliafy.\n\n"
        f"Choose your password here (the link works once, for {LINK_HOURS} hours):\n\n{url}\n\n"
        "If you weren't expecting this, you can ignore it.",
    )
    return True


# ---- Sign-in and sessions -------------------------------------------------------------

def authenticate(db, email, password, *, ip: str = "") -> dict:
    """The account for a good email and password; a refusal otherwise. Failed
    attempts are limited per address and per client."""
    from backend.services import rate_limit

    email_lc = _norm_email(email)
    if not email_lc or not isinstance(password, str) or not password:
        raise LocalAuthError("Enter your email address and password.", 422)
    keys = [(f"local-login:email:{_digest(email_lc)[:24]}", LOGIN_ATTEMPTS_PER_EMAIL)]
    if ip:
        keys.append((f"local-login:ip:{_digest(ip)[:24]}", LOGIN_ATTEMPTS_PER_IP))
    account = db.local_accounts.find_one({"email_lc": email_lc})
    ok = verify_password(account.get("password_hash") if account else None, password[:MAX_PASSWORD])
    if not ok:
        for key, limit in keys:
            if not rate_limit.consume(db, key, limit, LOGIN_WINDOW_SECONDS):
                raise LocalAuthError("Too many tries. Wait 15 minutes, or ask your administrator to reset your password.", 429)
        raise LocalAuthError("That email address and password don't match an account.", 401)
    if account.get("disabled"):
        raise LocalAuthError("This account is disabled. Ask your administrator.", 403)
    return account


def start_session(db, account: dict) -> tuple[str, str]:
    """``(session token, csrf token)`` for a new sign-in."""
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    now = _now()
    db.local_sessions.insert_one({
        "_id": _digest(token), "uid": account["_id"], "csrf": csrf, "created_at": now, "last_seen": now,
        "expires_at": now + timedelta(hours=config.LOCAL_SESSION_IDLE_HOURS),
        "max_until": now + timedelta(hours=config.LOCAL_SESSION_MAX_HOURS),
    })
    db.local_accounts.update_one({"_id": account["_id"]}, {"$set": {"last_login": now}})
    return token, csrf


def session_for(db, token: str | None) -> tuple[dict, dict] | None:
    """``(session, account)`` for a live session token, sliding its idle expiry."""
    if not token:
        return None
    session = db.local_sessions.find_one({"_id": _digest(token)})
    now = _now()
    if not session or _aware(session["expires_at"]) <= now or _aware(session["max_until"]) <= now:
        return None
    account = get_account(db, session["uid"])
    if not account or account.get("disabled"):
        return None
    # Slide the idle window, at most once a minute (one write per page, not per request).
    if now - _aware(session["last_seen"]) > timedelta(minutes=1):
        expires = min(now + timedelta(hours=config.LOCAL_SESSION_IDLE_HOURS), _aware(session["max_until"]))
        db.local_sessions.update_one({"_id": session["_id"]}, {"$set": {"last_seen": now, "expires_at": expires}})
    return session, account


def end_session(db, token: str | None) -> None:
    if token:
        db.local_sessions.delete_one({"_id": _digest(token)})


def end_sessions(db, uid: str) -> None:
    db.local_sessions.delete_many({"uid": uid})


def user_of(account: dict) -> dict:
    """The user shape every route sees."""
    return {"uid": account["_id"], "email": account["email"], "name": account.get("name") or account["email"],
            "email_verified": True, "org_role": account.get("role", "member")}


def account_role(db, uid: str) -> str | None:
    """For API tokens and OAuth: "disabled", the account's role, or None for
    a uid that isn't a local account."""
    account = db.local_accounts.find_one({"_id": uid}, {"disabled": 1, "role": 1})
    if not account:
        return None
    return "disabled" if account.get("disabled") else account.get("role", "member")
