"""Fleets: forecasts, creating and updating fleets, and fleet alerts.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.services import fleet as fleet_service
from backend.services import fleet_alerts as alerts_service
from backend.services import workspace_changes as changes_service
from backend.services import samples as samples_service

from backend.mcp.context import _db, _url
from backend.mcp.plans import _cap

from backend.mcp.actions.deletes import _sample_refusal
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Fleets
# ---------------------------------------------------------------------------

def list_fleets(ctx: Context) -> dict[str, Any]:
    """Fleet forecasts: in-service items run against one saved model (model_kind life,
    regression, alt or recurrent). Pro."""
    user, db = _auth._caller(ctx), _db()
    return {"fleets": [
        {"id": f.id, "name": f.name, "model_id": f.model_id, "model_kind": f.model_kind,
         "n_items": len(f.items or []),
         "settings": f.settings, "is_sample": samples_service.is_sample(f.owner_id),
         "url": _url(f"/forecasts/{f.id}")}
        for f in fleet_service.list_fleets(db, _auth._owners(user["uid"]))
    ]}


_TOP_ITEMS = 20  # analyse fleet_forecast lists this many items unless asked for all


def fleet_forecast(
    ctx: Context,
    fleet_id: Annotated[str, Field(description="A fleet id from list kind fleets.")],
    include_items: Annotated[bool, Field(description=(
        f"Return every item's forecast (up to 500). By default only the {_TOP_ITEMS} items with the most "
        "expected failures are listed."))] = False,
    item_probabilities: Annotated[bool, Field(description=(
        "First-failures forecasts: add each listed item's chance of failing by the end of every period "
        "(probability_by_period), for 'which items are at risk, and when'."))] = False,
    spares: Annotated[dict[str, Any] | None, Field(description=(
        "How many replacement parts to hold, in the fleet's periods: {lead_time, service_level? (default 0.95), "
        "review?, per_failure?, stock?, unit_cost?, repairable? with turnaround?}. Default: the fleet's saved "
        "spares settings."))] = None,
    strategy: Annotated[dict[str, Any] | None, Field(description=(
        "What-if maintenance strategy for a renewals fleet: {strategy: run_to_failure or age, replace_at? (the age, "
        "model units; items already past it are replaced in period 1), failure_cost?, planned_cost?}. Adds "
        "forecast.strategy: failures, planned replacements, parts and cost per period and per year with 90% "
        "ranges. Default: the fleet's saved strategy."))] = None,
    use_model_data: Annotated[bool, Field(description=(
        "Forecast the units still running in the model's own data (its suspensions, at their ages; a repairable "
        "model: each system at the end of its record) instead of the fleet's saved items. Nothing is saved."))] = False,
    start_date: Annotated[Optional[str], Field(description=(
        "The day the horizon starts, ISO (2027-01-01 for a calendar-year budget); items run from today until then. "
        "Default: the fleet's saved start, else today. Nothing is saved."))] = None,
) -> dict[str, Any]:
    """A fleet's live failure forecast: expected failures over the horizon with a P5-P95 (90%)
    range, per period and per item (the top 20 unless include_items; item_probabilities adds each item's chance by
    period); regression and ALT fleets at each item's covariates or stress; recurrent fleets count every repeat
    failure. spares adds how many to hold for a lead time and service level. Pro."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    fleet = fleet_service.get_fleet(db, fleet_id, owners)
    if fleet is None:
        raise ToolError("Fleet not found.")
    try:
        opts = fleet_service._clean_spares({**((fleet.settings or {}).get("spares") or {}), **(spares or {})})
        if strategy and fleet.model_kind != "life":
            raise ToolError("A maintenance strategy is for a fleet of replaceable items on a plain life model; this "
                            "fleet's items are repaired, or each runs at its own conditions (first failures).")
        if strategy:
            fleet = fleet.model_copy(update={"settings": fleet_service._clean_settings(
                {**(fleet.settings or {}), **strategy})})
        if start_date:
            fleet = fleet.model_copy(update={"settings": {
                **(fleet.settings or {}), "start_date": fleet_service.clean_start_date(start_date)}})
    except fleet_service.FleetValidationError as exc:
        raise ToolError(str(exc)) from None
    source = None
    if use_model_data:
        from backend.services import fleet_items

        try:
            units = fleet_items.running_units(db, fleet, [*owners, fleet.owner_id])
            fleet = fleet.model_copy(update={"items": fleet_service._clean_items(units["items"])})
        except (fleet_items.NoModelData, fleet_service.FleetValidationError) as exc:
            raise ToolError(str(exc)) from None
        source = {"items": "model_data", "n_items": fleet_service.unit_count(fleet.items),
                  **({"note": units["reason"]} if units.get("reason") else {}),
                  **({"skipped": units["skipped"][:10]} if units.get("skipped") else {})}
    forecast = fleet_service.compute(db, fleet, [*owners, fleet.owner_id], item_periods=item_probabilities,
                                     spares_opts=opts)
    if not (strategy or start_date or use_model_data or spares):
        # As saved: model_changed when its model changed since the app last worked it out (only looked at).
        forecast = changes_service.seen_forecast(db, fleet, forecast, [*owners, fleet.owner_id], record=False)
    names = {it.get("id"): it.get("name") for it in fleet.items or []}
    items = [{"name": names.get(r.get("id")), **r} for r in forecast.get("per_item") or []]
    forecast = {**forecast, "per_item": items}
    if not include_items and len(items) > _TOP_ITEMS:
        top = sorted(items, key=lambda r: -(r.get("expected") or 0.0))[:_TOP_ITEMS]
        forecast = {**forecast, "per_item": top,
                    "per_item_note": f"Top {_TOP_ITEMS} of {len(items)} items by expected failures; pass "
                                     "include_items=true for all of them."}
    out = {"fleet": {"id": fleet.id, "name": fleet.name, "model_id": fleet.model_id,
                     "model_kind": fleet.model_kind, "url": _url(f"/forecasts/{fleet.id}")},
           "headline": fleet_service.headline(fleet, forecast), "forecast": forecast}
    if source is not None:
        out["items_source"] = source
    return out


_FLEET_SETTINGS = Field(description=(
    "{periods (1-120), period_label (months), default_rate (use per period, model units), method (renewals|single), "
    "start_date?, rate_source?, covariates?, warranty_use?, warranty_periods?, spares?, strategy?, replace_at?, "
    "failure_cost?, planned_cost?}. fleet_update merges into the saved settings."))
_FLEET_ITEMS = Field(description=(
    "[{name, current_use (model units), rate?, count?, covariates?, next_service_at?, service_periods?, notes?}], "
    "at most 2,000 units."))


def _fleet_out(fleet) -> dict[str, Any]:
    # fleet_id at the top, as model_save / model_fit give model_id; "fleet" kept for earlier clients.
    return {"saved": True, "fleet_id": fleet.id, "fleet": {
        "id": fleet.id, "name": fleet.name, "model_id": fleet.model_id, "model_kind": fleet.model_kind,
        "n_items": len(fleet.items or []), "settings": fleet.settings, "url": _url(f"/forecasts/{fleet.id}")}}


def create_fleet(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, max_length=200, description="The fleet's name.")],
    model_id: Annotated[str, Field(description="A saved model (list kind models) the items run against.")],
    model_kind: Annotated[Literal["life", "alt", "recurrent"], Field(description=(
        "life: a non-repairable model (a regression one too); alt: ALT; recurrent: repairable."))] = "life",
    settings: Annotated[Optional[dict[str, Any]], _FLEET_SETTINGS] = None,
    items: Annotated[Optional[list[dict[str, Any]]], _FLEET_ITEMS] = None,
) -> dict[str, Any]:
    """Save a fleet: in-service items run against one saved model. Pro."""
    user, db = _auth._caller(ctx), _db()
    _cap(db, user, "fleets", "failure forecasts")
    try:
        fleet = fleet_service.create_fleet(db, name, model_id, user["uid"], model_kind)
    except fleet_service.FleetValidationError as exc:
        raise ToolError(str(exc)) from None
    if settings or items:
        try:
            fleet = fleet_service.replace_items(db, fleet.id, {**(fleet.settings or {}), **(settings or {})},
                                                items or [], user["uid"])
        except fleet_service.FleetValidationError as exc:
            fleet_service.delete_fleet(db, fleet.id, user["uid"])  # all or nothing
            raise ToolError(f"{exc} Nothing was saved.") from None
    return _fleet_out(fleet)


def update_fleet(
    ctx: Context,
    fleet_id: Annotated[str, Field(description="One of the user's own fleets (list kind fleets).")],
    name: Annotated[Optional[str], Field(min_length=1, max_length=200, description="A new name.")] = None,
    settings: Annotated[Optional[dict[str, Any]], _FLEET_SETTINGS] = None,
    items: Annotated[Optional[list[dict[str, Any]]], Field(description=(
        "Replaces every item: as fleet_create's items (an item keeps its id when given it)."))] = None,
    add_items: Annotated[Optional[list[dict[str, Any]]], Field(description="Items added to the saved ones.")] = None,
) -> dict[str, Any]:
    """Rename a fleet, change its settings or replace or add items. Pro."""
    user, db = _auth._caller(ctx), _db()
    fleet = fleet_service.get_fleet(db, fleet_id, _auth._owners(user["uid"]))
    if fleet is None:
        raise ToolError("Fleet not found.")
    if fleet.owner_id != user["uid"]:
        raise ToolError("Only your own fleets can be changed, not samples.")
    if items is not None and add_items:
        raise ToolError("Pass items (replace them all) or add_items, not both.")
    try:
        if name is not None:
            fleet = fleet_service.rename_fleet(db, fleet.id, name.strip()[:200], user["uid"])
        if settings or items is not None or add_items:
            kept = [*(fleet.items or []), *(add_items or [])] if items is None else items
            fleet = fleet_service.replace_items(db, fleet.id, {**(fleet.settings or {}), **(settings or {})},
                                                kept, user["uid"])
    except fleet_service.FleetNotFound:
        raise ToolError("Fleet not found.") from None
    except fleet_service.FleetValidationError as exc:
        raise ToolError(str(exc)) from None
    return _fleet_out(fleet)


def delete_fleet(
    ctx: Context,
    fleet_id: Annotated[str, Field(description="One of the user's own fleets (list kind fleets).")],
) -> dict[str, Any]:
    """Permanently delete one of the user's own fleets, with its alert rules. Never a sample. Only on the
    user's explicit request, confirmed by name."""
    user, db = _auth._caller(ctx), _db()
    fleet = fleet_service.get_fleet(db, fleet_id, _auth._owners(user["uid"]))
    if fleet is None:
        raise ToolError("Fleet not found.")
    if samples_service.is_sample(fleet.owner_id):
        raise _sample_refusal("fleet", fleet.name)
    if fleet.owner_id != user["uid"]:
        raise ToolError("Only your own fleets can be deleted.")
    try:
        fleet_service.delete_fleet(db, fleet.id, user["uid"])
    except fleet_service.FleetNotFound:
        raise ToolError("Fleet not found.") from None
    alerts_service.delete_for_fleet(db, fleet.id)
    return {"deleted": True, "fleet_id": fleet.id, "name": fleet.name}


def _alertable_fleet(db, uid: str, fleet_id: str):
    """A fleet the caller can read (own or sample), same scope as analyse fleet_forecast."""
    fleet = fleet_service.get_fleet(db, fleet_id, _auth._owners(uid))
    if fleet is None:
        raise ToolError("Fleet not found.")
    return fleet


def list_fleet_alerts(
    ctx: Context,
    fleet_id: Annotated[str, Field(description="A fleet id from list kind fleets.")],
) -> dict[str, Any]:
    """A fleet's email alert rules, each with its current value, checked whenever usage
    arrives through the ingest API. Pro."""
    user, db = _auth._caller(ctx), _db()
    fleet = _alertable_fleet(db, user["uid"], fleet_id)
    forecast = alerts_service.current_forecast(db, fleet, [*_auth._owners(user["uid"]), fleet.owner_id])
    rules = alerts_service.list_alerts(db, fleet.id) if fleet.owner_id == user["uid"] else []
    return {"fleet": {"id": fleet.id, "name": fleet.name, "settings": fleet.settings,
                      "url": _url(f"/forecasts/{fleet.id}")},
            "expected_failures": (forecast or {}).get("expected"),
            "alerts": [alerts_service.public(d, user["uid"], fleet, forecast) for d in rules]}


def create_fleet_alert(
    ctx: Context,
    fleet_id: Annotated[str, Field(description="A fleet id from list kind fleets (one of the user's own fleets).")],
    kind: Annotated[Literal["above", "change", "within"], Field(
        description="'above' = email once each time expected failures over the horizon cross above `threshold`; "
                    "'change' = email when they move by `percent` % or more from the last alert (or today); "
                    "'within' = email once each time `x` or more failures become expected within the next "
                    "`y_periods` periods.")],
    threshold: Annotated[Optional[float], Field(ge=0, description="For 'above': expected failures over the "
                                                                   "fleet's horizon.")] = None,
    percent: Annotated[Optional[float], Field(gt=0, le=1000, description="For 'change': percent, e.g. 25.")] = None,
    x: Annotated[Optional[float], Field(gt=0, description="For 'within': failures, may be fractional (0.5).")] = None,
    y_periods: Annotated[Optional[float], Field(gt=0, description="For 'within': periods in the fleet's "
                                                                  "period_label (e.g. months), at most its "
                                                                  "horizon; fractional allowed.")] = None,
) -> dict[str, Any]:
    """Save an email alert on one of the user's fleets: kind above (expected failures over
    the horizon cross threshold), change (they move by percent) or within (x failures now expected within
    y_periods). Emails once per crossing; at most 10 per fleet. Pro."""
    user, db = _auth._caller(ctx), _db()
    fleet = _alertable_fleet(db, user["uid"], fleet_id)
    if fleet.owner_id != user["uid"]:
        raise ToolError("Alerts can only be set on your own fleets, not samples.")
    wanted = {"above": {"threshold"}, "change": {"percent"}, "within": {"x", "y_periods"}}[kind]
    stray = [k for k, v in (("threshold", threshold), ("percent", percent), ("x", x), ("y_periods", y_periods))
             if v is not None and k not in wanted]
    if stray:
        raise ToolError(f"A '{kind}' alert takes {' and '.join(sorted(wanted))} only — {', '.join(stray)} "
                        "would be ignored. Drop it, or pick the kind that uses it.")
    try:
        doc = alerts_service.create_alert(
            db, fleet, user["uid"], [*_auth._owners(user["uid"]), fleet.owner_id],
            kind=kind, threshold=threshold, percent=percent, x=x, y_periods=y_periods,
        )
    except (alerts_service.AlertValidationError, alerts_service.AlertLimitError) as exc:
        raise ToolError(str(exc)) from None
    return {"alert": alerts_service.public(doc, user["uid"], fleet),
            "url": _url(f"/forecasts/{fleet.id}#alerts")}
