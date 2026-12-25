"""Renaming and adjusting saved items, the workspace's changes, and the caller's account and
upgrade link.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from functools import partial
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import config
from backend.services import dataset_reading
from backend.services import billing as billing_service
from backend.services import datasets as datasets_service
from backend.services import models as models_service
from backend.services import time_zones
from backend.services import workspace_changes as changes_service
from backend.services import recurrent as recurrent_service
from backend.services import samples as samples_service
from backend.services import subscriptions

from backend.mcp.context import _db, _reader, _url
from backend.mcp.plans import PRO_PRICE, _PLAN_NAMES, _cap, _in_days, _upgrade_path

from backend.mcp.actions.datasets import (
    _RAllFailed, _RC, _RE, _RI, _RInvert, _RM, _RMUnit, _RMeanings, _RN, _RNotUsed, _ROneStream, _RRecordEnd, _RS,
    _RTL, _RTR, _RUnit, _RX, _RX2, _RX2Unit, _RXL, _RXR, _RZ, _RZUnits, _reading_given, _reading_out,
)
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Metadata: rename / annotate (#135)
# ---------------------------------------------------------------------------
# Name and notes only — never the data or the fit — and, like the deletes,
# owner-only and never a shared sample.

_NAME_MAX, _NOTES_MAX = 200, 5000
_NewName = Annotated[Optional[str], Field(max_length=_NAME_MAX, description="A new name (omit to keep it).")]
_NewNotes = Annotated[Optional[str], Field(max_length=_NOTES_MAX,
                                           description="New notes, replacing any there are; \"\" clears them. "
                                                       "Omit to keep them.")]


def _details(name: str | None, notes: str | None) -> tuple[str | None, str | None]:
    """Validated (name, notes): at least one given, and a name isn't blank."""
    if name is None and notes is None:
        raise ToolError("Nothing to change: give a new name, notes, or both.")
    if name is not None:
        name = name.strip()
        if not name:
            raise ToolError("name can't be blank.")
    return name, (notes.strip() if notes is not None else None)


def _changed(name: str | None, notes: str | None) -> list[str]:
    return [k for k, v in (("name", name), ("notes", notes)) if v is not None]


def update_model(
    ctx: Context,
    model_id: Annotated[str, Field(description=(
        "One of the user's own model ids (list kind models) — life or recurrent."))],
    name: _NewName = None,
    notes: _NewNotes = None,
    params: Annotated[Optional[list[dict[str, Any]]], Field(description=(
        "A model saved from parameters only: its new numbers, [{name, value}] (SurPyval names: alpha, "
        "beta; failure_rate; mu, sigma), with distribution. Saved as a new version; the earlier is kept "
        "(spec.versions) and missions worked out on it say so."))] = None,
    distribution: Annotated[Optional[str], Field(description="With params: weibull, exponential, lognormal, "
                                                           "normal or gamma.")] = None,
    unit: Annotated[Optional[str], Field(description="With params: its life's unit (hours, flight hours, "
                                                   "landings, months...).")] = None,
) -> dict[str, Any]:
    """Rename one of the user's own models (life or recurrent) or set its notes; or, for a life model
    saved from parameters, its unit and numbers as a new version (params). Never a fit to data,
    never a sample."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    if params is not None or unit is not None:
        if params is None or not distribution:
            raise ToolError("Send params with distribution (and unit) to edit a model saved from parameters.")
        m = models_service.get_model(db, model_id, _auth._owners(uid))
        if m is None:
            raise ToolError("Model not found.")
        if samples_service.is_sample(m.owner_id):
            raise ToolError(f"“{m.name}” is a shared sample model, not yours — it can't be edited.")
        if m.owner_id != uid:
            raise ToolError("Only the model's owner can edit its parameters.")
        try:
            m = models_service.update_params(db, m.id, uid, distribution, params, unit)
        except models_service.ModelNotFound:
            raise ToolError("Model not found.") from None
        if name is not None:
            m = models_service.rename_model(db, m.id, _details(name, None)[0], uid)
        spec = m.spec or {}
        return {"updated": ["params", *(["name"] if name is not None else [])], "model_id": m.id, "kind": "life",
                "name": m.name, "version": spec.get("version"), "unit": (m.results or {}).get("unit"),
                "url": _url(f"/models/m/{m.id}")}
    name, notes = _details(name, notes)
    m = models_service.get_model(db, model_id, _auth._owners(uid))
    service, kind = models_service, "life"
    if m is None:
        m, service, kind = recurrent_service.get_model(db, model_id, _auth._owners(uid)), recurrent_service, "recurrent"
    if m is None:
        raise ToolError("Model not found.")
    if samples_service.is_sample(m.owner_id):
        raise ToolError(f"“{m.name}” is a shared sample model, not yours — it can't be renamed or annotated.")
    if name is not None:
        m = service.rename_model(db, m.id, name, uid)
    if notes is not None:
        m = service.set_notes(db, m.id, notes, uid)
    return {"updated": _changed(name, notes), "model_id": m.id, "kind": kind, "name": m.name,
            "notes": (m.spec or {}).get("notes"),
            "url": _url(f"/models/m/{m.id}" if kind == "life" else f"/models/recurrent/{m.id}")}


def adjust_model(
    ctx: Context,
    model_id: Annotated[str, Field(description=(
        "A single-distribution non-repairable model (list kind models), the user's or a sample."))],
    hazard_ratio: Annotated[Optional[float], Field(gt=0, description=(
        "Known hazard ratio: this many times the hazard at every age, same shape (1.5 harsher, 0.8 "
        "milder). Or life_scale."))] = None,
    life_scale: Annotated[Optional[float], Field(gt=0, description=(
        "Lasts this many times as long, bounds included: 0.67 about 2/3 as long; 16 for an ageing test whose "
        "acceleration factor to use is taken as 16. Any distribution but the Beta."))] = None,
    reason: Annotated[Optional[str], Field(description=(
        "Where the factor comes from, kept on the model: 'rate doubles every 10 °C, 60 to 20 °C'."))] = None,
    name: Annotated[Optional[str], Field(description="Name; default '<name> (×1.5 hazard)'.")] = None,
    save: Annotated[bool, Field(description="False: preview only, nothing saved.")] = True,
) -> dict[str, Any]:
    """Adjust for conditions: a new model with a known hazard ratio (SurPyval's hr) or a known factor on its
    life (an acceleration factor), recording the original, which is unchanged; usable wherever a model is.
    Gives B10 and mean life before and after, 90% one-sided lower bounds holding the factor fixed."""
    from backend.services import model_adjust

    user, db = _auth._caller(ctx), _db()
    model = models_service.get_model(db, model_id, _auth._owners(user["uid"]))
    if model is None:
        raise ToolError("Model not found (list kind models).")
    try:
        before = model_adjust.preview(db, model, _auth._owners(user["uid"]), hazard_ratio, life_scale)
        if not save:
            return {"saved": False, **before}
        _cap(db, user, "models", "models")
        doc = model_adjust.adjust(db, model, _auth._owners(user["uid"]), user["uid"], hazard_ratio, life_scale, name,
                                  reason)
    except model_adjust.AdjustError as exc:
        raise ToolError(str(exc)) from None
    return {"saved": True, **model_adjust.summary(doc, before["before"]), "assumes": before["assumes"],
            "unit": before["unit"], "url": _url(f"/models/m/{doc.id}")}


def update_dataset(
    ctx: Context,
    dataset_id: Annotated[str, Field(description="One of the user's own dataset ids (list kind datasets).")],
    name: _NewName = None,
    notes: _NewNotes = None,
    x_col: _RX = None, xl_col: _RXL = None, xr_col: _RXR = None, c_col: _RC = None, n_col: _RN = None,
    tl_col: _RTL = None, tr_col: _RTR = None, i_col: _RI = None, m_col: _RM = None, e_col: _RE = None,
    s_col: _RS = None, x2_col: _RX2 = None, x2_unit: _RX2Unit = None,
    z_cols: _RZ = None, not_used: _RNotUsed = None, c_meanings: _RMeanings = None, c_invert: _RInvert = None,
    all_failed: _RAllFailed = None, one_stream: _ROneStream = None, unit: _RUnit = None, m_unit: _RMUnit = None, z_units: _RZUnits = None,
    record_end: _RRecordEnd = None,
) -> dict[str, Any]:
    """Rename one of the user's own datasets, set its notes, or change its reading (x_col, c_col, …, z_cols:
    later fits use it; models already made keep theirs); never the data, never a sample."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    given = _reading_given(x_col=x_col, xl_col=xl_col, xr_col=xr_col, c_col=c_col, n_col=n_col, tl_col=tl_col,
                           tr_col=tr_col, i_col=i_col, m_col=m_col, e_col=e_col, s_col=s_col, z_cols=z_cols,
                           not_used=not_used, c_meanings=c_meanings, c_invert=c_invert, all_failed=all_failed, one_stream=one_stream,
                           unit=unit, m_unit=m_unit, z_units=z_units, x2_col=x2_col, x2_unit=x2_unit, record_end=record_end)
    if name is None and notes is None and not given:
        raise ToolError("Nothing to change: give name, notes, or the reading (x_col, c_col, …, z_cols).")
    if name is not None or notes is not None:
        name, notes = _details(name, notes)
    ds = datasets_service.get_dataset(db, dataset_id, _auth._owners(uid))
    if ds is None:
        raise ToolError("Dataset not found.")
    if samples_service.is_sample(ds.owner_id):
        raise ToolError(f"“{ds.name}” is a shared sample dataset, not yours — it can't be renamed or annotated.")
    if name is not None or notes is not None:
        ds = datasets_service.update_details(db, ds.id, uid, name=name, notes=notes)
        if ds is None:
            raise ToolError("Dataset not found.")
    out = {"updated": _changed(name, notes) if (name is not None or notes is not None) else [],
           "dataset_id": ds.id, "name": ds.name, "notes": ds.notes, "url": _url(f"/data/{ds.id}")}
    if given:
        current, _ = dataset_reading.for_dataset_db(db, ds, _auth._owners(uid))
        try:
            ds = datasets_service.set_reading(db, ds, dataset_reading.merged(current, given), uid)
        except dataset_reading.ReadingError as exc:
            raise ToolError(str(exc)) from None
        out["updated"] = [*out["updated"], "reading"]
        out["reading"] = _reading_out(*dataset_reading.for_dataset(ds))
    return out


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------

# ---- list kind workspace_changes (#41): what changed over a period -------------------------

def _absolute_urls(value):
    """The summary with every app path as a full link."""
    if isinstance(value, list):
        return [_absolute_urls(v) for v in value]
    if isinstance(value, dict):
        return {k: (_url(v) if k in ("url", "evidence_url") and isinstance(v, str) and v.startswith("/")
                    else _absolute_urls(v)) for k, v in value.items()}
    return value


def workspace_changes(
    ctx: Context,
    since: Annotated[Optional[str], Field(description=(
        "'last_visit' (since the user last opened Reliafy) or a date, e.g. '2026-09-01'. Overrides days."))] = None,
    days: Annotated[Optional[int], Field(ge=1, le=changes_service.MAX_DAYS, description=(
        "Look back this many days (default 30)."))] = None,
) -> dict[str, Any]:
    """What changed in the user's workspace over a period (days, or since a date or the
    last visit), computed from what Reliafy stores, never estimated: new and changed items, refits whose B10 or MTTF
    moved, fleet forecasts that moved and alerts that fired (Pro), RCM evidence changes, simulations that moved.
    Start from `sentence`; report not_compared as unknown."""
    user, db = _auth._caller(ctx), _db()
    try:
        period = changes_service.resolve_period(db, user["uid"], since=since, days=days,
                                                tz=time_zones.zone(time_zones.of_owner(db, user["uid"])))
    except changes_service.PeriodError as exc:
        raise ToolError(str(exc)) from exc
    # Fleets are Pro over MCP (_FLEET_TOOLS): a plan without them gets the rest.
    fleets = user.get("mcp_plan", "pro") == "pro"
    from backend.maintenance.recent_work import changed_reports
    from backend.maintenance.runtime import maintenance_or_none

    m = maintenance_or_none(_reader(user), tree=True)
    return _absolute_urls(changes_service.summarize(db, user["uid"], user["uid"], period, fleets=fleets, user=user,
                                                    reports=partial(changed_reports, m) if m else None))


# ---- get kind account (#133): the caller's plan and what's left on it -------------
# Ungated like upgrade_link: an agent asks "what's left?" most when nothing is.

def get_account(ctx: Context) -> dict[str, Any]:
    """The plan and what's left: on Free the tool calls used and left this month and when they
    reset (Pro: unlimited); storage per kind against the plan's limits; whether simulation is included; how to
    upgrade. Never counted, and works when the allowance is used up."""
    user, db = _auth._caller(ctx), _db()
    admin = billing_service.is_admin_user(user)
    unlimited = admin or not config.BILLING_ENABLED
    # The plan governing MCP use: free / pro / agent (grandfathered). Operators
    # and self-hosted installs have Pro's access.
    plan = "pro" if unlimited else (user.get("mcp_plan") or billing_service.mcp_plan(db, user))
    summary = billing_service.usage_summary(db, user["uid"], admin=admin)
    quota, period = billing_service.mcp_quota(plan)
    if quota is None:
        calls = {"unlimited": True, "period": None, "used": None, "limit": None, "left": None,
                 "resets_at": None, "resets_in": None}
    else:
        used = min(billing_service.mcp_calls_used(db, user["uid"], plan), quota)
        reset = billing_service.mcp_quota_resets_at(plan)
        calls = {"unlimited": False, "period": period, "used": used, "limit": quota, "left": quota - used,
                 "resets_at": reset.isoformat(), "resets_in": _in_days(reset).removeprefix("in ")}
        if period == "month":
            calls["resets_on"] = f"{reset.day} {reset:%B %Y} (UTC)"
    caps = None if unlimited or plan == "pro" else summary["plan_caps"]
    storage = {kind: {"used": n, "limit": None if caps is None else caps[kind]}
               for kind, n in summary["usage"].items()}
    if admin:
        note = "Operator account: no tool-call limit and no storage limits."
    elif not config.BILLING_ENABLED:
        note = "Self-hosted install: no plan limits."
    elif plan == "pro":
        note = "Reliafy Pro: unlimited tool calls and storage."
    elif plan == "free":
        note = (f"Reliafy Free: {quota:,} tool calls a month to try Reliafy from an AI agent (get kind account, "
                "guide, get kind upgrade_link, change upload_send_part and library lookups aren't counted), within the storage "
                "limits shown. Fitting, fleets and making libraries are Pro-only.")
    else:
        note = (f"Reliafy Agent (a retired plan, kept until the subscription ends): {quota:,} tool calls a day "
                "(get kind account, guide, get kind upgrade_link, change upload_send_part and library lookups aren't counted) and "
                "the storage limits shown. Fitting, fleets and making libraries are Pro-only.")
    return {
        "plan": plan,
        "plan_name": _PLAN_NAMES[plan],
        "grandfathered": plan == "agent",
        "operator": admin,
        # Whose account this is: a phone signed in through OAuth has no other way to ask.
        "who": {"email": user.get("email"), "name": user.get("name")},
        "tool_calls": calls,
        "storage": storage,
        "simulation_available": billing_service.premium_compute_allowed(db, user),
        "upgrade": None if plan == "pro" else _upgrade_path(lead="To lift these limits, upgrade"),
        "note": note,
    }


def upgrade_link(
    ctx: Context,
    plan: Annotated[Literal["pro"], Field(
        description=f"pro = Reliafy Pro ({PRO_PRICE}: everything, including use from AI agents over MCP, "
                    "fitting and simulation). The only plan on offer.")] = "pro",
) -> dict[str, Any]:
    """A link the user opens to subscribe to Reliafy Pro on Stripe's checkout page. Nothing is
    charged until they complete it, so give them the link and let them decide; never say the upgrade has
    happened. Works without Pro and when a limit is used up; a user on another paid plan gets the billing page."""
    user = _auth._caller(ctx)
    base = f"{config.PUBLIC_BASE_URL or 'https://reliafy.com'}/"
    status, payload = subscriptions.start_subscription(_db(), user, plan, base, allow_switch=False)
    name, price = f"Reliafy {_PLAN_NAMES[plan]}", PRO_PRICE
    if status == 200:
        return {"plan": plan, "price": price, "url": payload["url"],
                "note": f"Open this link to subscribe to {name} ({price}) on Stripe's checkout page. It's valid "
                        "for 24 hours, and nothing is charged until the checkout is completed."}
    if status == 409 and payload.get("url"):
        return {"plan": plan, "price": price, "url": payload["url"],
                "note": f"You're on another paid plan: change to {name} on the billing page."}
    raise ToolError(payload.get("detail") or "Couldn't create a payment link.")
