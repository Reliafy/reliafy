"""A position's failure rate, one figure read by every tab that needs one.

The FME(C)A's criticality and the RBD built from the tree once each took a rate
of their own (a motor: 30 per million hours in the parts count, 80 typed in the
FME(C)A, 1,000 as an RBD placeholder). They now read the position's rate from
here, and say where it came from (plan row Q13, 10 Nov 2026; W3, 19 Nov):

1. its model in use: "parts count" for a parts-count prediction, else "fitted
   model" or "assigned model". A constant rate (exponential) is that rate; any
   other life model (a Weibull) gives the average rate over the mode's operating
   time t, H(t) / t, its cumulative hazard from new (Dec 2026: a Weibull in use
   never reached the criticality). Rates are per operating hour: a model in
   calendar time is put in operating hours at the position's duty, else all the
   time (running_clock), and the text says which (a crusher's MTBF of 147.5
   days on 5,500 h a year is 2,223 operating hours, not 3,540);
2. else the parts count: the parts on the position's parts list (replacement
   parts and components, as the parts count counts them), each at its part
   number's rate in the nearest saved parts count, on the position or the
   nearest position above it. Matched by part number, never by name (names
   repeat), as the maintainability prediction matches them. Every listed part
   must have a rate there; one with none (a propeller, left out as not
   electronic) leaves the position without a rate rather than a partial one.

None when there is no such rate: nothing is ever made up. A rate typed on a
failure mode stays the analyst's override and is shown as such beside this one.
Reads only; nothing is stored.
"""

from __future__ import annotations

from backend.optional import noted
PER_MILLION = 1e6
#: How far up the tree a parts count is looked for.
MAX_UP = 12
ROLE_WORDS = {"prediction": "parts count", "fitted": "fitted model", "bayesian": "fitted model",
              "class": "fitted model", "assigned": "assigned model", "design": "assigned model",
              "library": "assigned model"}


def _exp_rate(doc) -> float | None:
    """A saved model's constant failure rate per hour, or None (not exponential, or not in hours).
    Calendar units at 24 h a day: for a position, :func:`_model_rate` goes by its duty."""
    got = _model_life(doc)
    if got is None or got[0] != "exponential":
        return None
    _kind, rate, unit, _dist = got
    per = {"hour": 1.0, "day": 24.0, "week": 168.0, "month": 730.5, "year": 8766.0}.get(unit)
    return rate / per if per is not None else None


def _model_life(doc):
    """(kind, rate per model unit or None, the model's unit, the distribution or None) for a saved
    plain life model, or None (another kind of model, or one that can't be read).
    kind: "exponential" (a constant rate) or "life" (any other distribution)."""
    from backend.units import normalize_unit

    if doc is None or getattr(doc, "kind", "distribution") not in ("distribution", None):
        return None
    r = doc.results or {}
    dist_id = r.get("distribution_id") or getattr(doc, "distribution_id", None)
    unit = normalize_unit(r.get("unit") or "hours") or "hour"
    params = [p for p in r.get("params") or [] if isinstance(p, dict)]
    if dist_id == "exponential":
        try:
            rate = float({p.get("name"): p.get("value") for p in params}.get("failure_rate"))
        except (TypeError, ValueError):
            return None
        return ("exponential", rate, unit, None) if rate >= 0 else None
    if not dist_id or not params:
        return None
    from backend.services.strategy import StrategyError, _model_from_params

    try:
        dist, _label = _model_from_params(dist_id, params, r.get("extras"))
    except (StrategyError, ValueError, TypeError):
        return None
    return "life", None, unit, dist


def _hours_per_unit(unit: str, clock) -> tuple[float | None, bool]:
    """(operating hours in one of the model's ``unit``, whether that went through the position's
    duty): an hour is an hour of running; a calendar unit is that many days at the position's
    hours a day (``clock``: running_clock). None: a unit that isn't time, or a duty with no running."""
    from backend.services import running_clock

    if unit == "hour" or running_clock.is_running_hours(unit):
        return 1.0, False
    days = running_clock.CALENDAR_DAYS.get(unit)
    if days is None or not clock.converts:
        return None, False
    return days * clock.hours_per_day, True


def _model_rate(doc, clock, name: str, source: str, model: dict) -> dict | None:
    """The position's rate from its model in use, per operating hour. A model in calendar time is
    put in operating hours at the position's duty (else all the time, 24 h a day), and says so. A
    constant rate is that rate; any other life model has a rate that depends on the operating time
    over which it's taken: its cumulative hazard from new, H(t) / t (``cum_hazard``, per mode)."""
    import math

    got = _model_life(doc)
    if got is None:
        return None
    kind, rate, unit, dist = got
    hours, via_duty = _hours_per_unit(unit, clock)
    if hours is None:
        return None
    what = "From the parts count" if source == "parts count" else f"From its {source}"
    basis = f"; its {unit}s in operating hours{clock.where()}" if via_duty else ""
    if kind == "exponential":
        per_hour = rate / hours
        return _out(per_hour, source, f"{what}: {_fmt(per_hour * PER_MILLION)} per million operating hours "
                                      f"({name}{basis})", model=model, hours_per_day=clock.hours_per_day)

    def cum_hazard(t_hours: float) -> float | None:
        try:
            v = float(dist.Hf(float(t_hours) / hours))
        except Exception:  # noqa: BLE001 - a model that can't be evaluated there: no rate
            noted("maintenance.position_rates.cum_hazard")
            return None
        return v if math.isfinite(v) and v >= 0 else None

    return {"per_hour": None, "per_million_hours": None, "source": source, "model": model,
            "hours_per_day": clock.hours_per_day, "cum_hazard": cum_hazard,
            "text": f"{what}: its average rate over the operating time, H(t) / t ({name}{basis})"}


def _out(per_hour: float, source: str, text: str, **extra) -> dict:
    return {"per_hour": per_hour, "per_million_hours": per_hour * PER_MILLION, "source": source,
            "text": text, **extra}


def _fmt(x: float) -> str:
    return f"{x:,.3g}" if x < 1000 else f"{x:,.0f}"


def _prediction_doc(db, owners, pid: str, fetch=None) -> dict | None:
    from backend.services import reliability_prediction as rp

    if not pid:
        return None
    doc = fetch("prediction", pid) if fetch is not None else rp.get_prediction(db, pid, owners)
    if doc is None:
        return None
    return {"_id": doc.id, "name": doc.name, "results": doc.results or {}}


def _nearest_parts_count(m, db, owners, position_id: str, fetch=None) -> tuple[dict, dict] | None:
    """(the position holding it {id, name}, its rates by part number): the nearest saved parts
    count on the position or above it."""
    from backend.services import maintainability

    pid, seen = position_id, set()
    while pid and pid not in seen and len(seen) < MAX_UP:
        seen.add(pid)
        node = m.s.node(m.org, pid, "Position")
        if node is None:
            return None
        for x in m.position_models(pid):
            if x.get("role") != "prediction":
                continue
            doc = _prediction_doc(db, owners, (x.get("source") or {}).get("prediction_id") or "", fetch)
            got = maintainability.rates_of(doc) if doc else None
            if got and got["rates"]:
                return {"id": node["id"], "name": node["name"]}, got
        parent = m._parent(pid)
        pid = parent["id"] if parent and parent.get("label") == "Position" else None
    return None


def parts_count_rate(m, db, owners, position_id: str, fetch=None) -> dict | None:
    """The position's rate from the parts count (step 2 above), or None. ``fetch`` (a
    ``position_models.fetcher``) reads the predictions in place of ``db`` and ``owners``."""
    from backend.maintenance.position_models import PREDICTION_ROLES
    from backend.services.maintainability import ref_key

    listed = []
    for x in m._listings_at(position_id):
        if x.get("role") not in PREDICTION_ROLES:
            continue
        part = (m.s.out(m.org, x["id"], "LISTS") or [None])[0]
        if part is None:
            continue
        try:
            qty = float(x.get("quantity") or 1)
        except (TypeError, ValueError):
            qty = 1.0
        listed.append((part, qty))
    if not listed:
        return None
    found = _nearest_parts_count(m, db, owners, position_id, fetch)
    if found is None:
        return None
    holder, got = found
    total, parts = 0.0, []
    for part, qty in listed:
        each = got["rates"].get(ref_key(part.get("part_number") or ""))
        if each is None:
            return None  # a part the parts count has no rate for: no partial figure
        total += each * qty
        parts.append({"part_number": part.get("part_number") or "", "name": part.get("name") or "",
                      "quantity": qty, "each_per_million_hours": each})
    names = ", ".join(_part_words(p) for p in parts)
    return _out(total / PER_MILLION, "parts count",
                f"From the parts count: {_fmt(total)} per million hours ({names}; {got['name']} on {holder['name']})",
                prediction={"id": got["id"], "name": got["name"]}, on=holder, parts=parts)


def _part_words(p: dict) -> str:
    name = p["name"] or p["part_number"]
    return name if p["quantity"] == 1 else f"{name} ×{p['quantity']:g}"


def position_rate(m, db, owners, position_id: str, fetch=None) -> dict | None:
    """The position's failure rate (per hour and per million hours), its ``source`` ("parts count",
    "fitted model" or "assigned model") and ``text`` saying where it came from; None when it has none."""
    if fetch is None:
        from backend.maintenance.position_models import fetcher

        fetch = fetcher(db, owners)
    x = m.in_use_link(position_id)
    if x is not None and x.get("model_type") == "model":
        from backend.services import running_clock

        source = ROLE_WORDS.get(x.get("role"), "assigned model")
        got = _model_rate(fetch("model", x["model_id"]), running_clock.for_position(m, position_id),
                          x.get("name") or "its model", source,
                          {"id": x["model_id"], "name": x.get("name") or ""})
        if got is not None:
            return got
    got = parts_count_rate(m, db, owners, position_id)
    if got is not None:
        from backend.services import running_clock

        got["hours_per_day"] = running_clock.for_position(m, position_id).hours_per_day
    return got


def public(rate: dict | None) -> dict | None:
    """A position's rate as a read returns it (no function in it)."""
    return None if rate is None else {k: v for k, v in rate.items() if k != "cum_hazard"}
