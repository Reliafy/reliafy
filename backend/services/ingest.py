"""Ingestion API operations: automate the data Reliafy currently takes by hand.

Three write paths, all owner-scoped to the personal workspace and all
validate-then-apply (a bad batch changes nothing):

* fleet usage      — update failure-forecast items' current use (meter reads)
* measurements     — append degradation readings to a tracked fleet's items
* dataset lives    — append rows to a dataset, then refit its models in place

Each returns what changed plus the recomputed headline, so a cron job's log
shows the effect of every push.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from backend.optional import noted
from backend import fitting
from backend.config import SAMPLE_OWNER
from backend.schema import Fleet
from backend.db import from_doc
from backend.services import access
from backend.services import datasets as datasets_service
from backend.services import degradation as degradation_service
from backend.services import fleet as fleet_service
from backend.services import models as models_service
from backend.services import workspace_changes
from backend.clock import utc_now as _now

MAX_ROWS = 5000
REFIT_CAP = 20


class IngestError(ValueError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _match(items: list[dict], entry: dict, where: str):
    """Match an ingest row to an item by id, then case-insensitive name."""
    key = str(entry.get("id") or "").strip()
    if key:
        for it in items:
            if it["id"] == key:
                return it
    name = str(entry.get("name") or entry.get("item") or "").strip()
    if name:
        low = name.lower()
        hits = [it for it in items if str(it.get("name", "")).strip().lower() == low]
        if len(hits) > 1:
            raise IngestError(f"{where}: item name '{name}' is ambiguous — use ids.")
        if hits:
            return hits[0]
    raise IngestError(
        f"{where}: no item matches "
        f"{'id ' + key if key else 'name ' + repr(name) if name else 'the row (no id or name)'}."
    )


def _float(value, field: str, where: str) -> float:
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise IngestError(f"{where}: '{field}' must be a number (got {value!r}).")
    if not (f == f) or f in (float("inf"), float("-inf")):
        raise IngestError(f"{where}: '{field}' must be finite.")
    return f


# ---- fleet usage -------------------------------------------------------------

RATE_EWMA_ALPHA = 0.3
_MIN_INTERVAL_DAYS = 1.0


def _missing(value) -> bool:
    return value is None or value == "" or (isinstance(value, float) and value != value)


def _read_at(value, where: str, default: datetime) -> datetime:
    """Parse an optional ISO 8601 ``read_at``; naive times are taken as UTC."""
    if _missing(value):
        return default
    try:
        dt = datetime.fromisoformat(str(value).strip())
    except ValueError:
        raise IngestError(f"{where}: 'read_at' must be an ISO 8601 date/time (got {value!r}).")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _stamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _parse_stamp(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def apply_reading(item: dict, use: float, read_at: datetime, days_per_period: float | None) -> bool:
    """Fold one timestamped meter reading into an item (in place).

    Returns False (and changes nothing) for an out-of-order reading — one
    older than the latest reading already applied. Otherwise sets
    ``current_use`` and updates the usage-rate estimate:

    * first reading: becomes the baseline;
    * use went down (meter reset / unit replaced): the baseline resets, the
      estimate is kept;
    * ≥ 1 day since the baseline: interval rate = Δuse / elapsed periods,
      folded into ``estimated_rate`` as an EWMA (α = 0.3; the first interval
      sets it directly), and the reading becomes the new baseline;
    * < 1 day since the baseline: too short to estimate — the baseline stays
      put so frequent readings still accumulate a usable interval.

    With an unrecognised period label (``days_per_period`` None) the baseline
    is maintained but no rate is estimated.
    """
    latest = _parse_stamp(item.get("latest_read_at"))
    if latest is not None and read_at < latest:
        return False
    item["current_use"] = use
    item["latest_read_at"] = _stamp(read_at)

    base_at = _parse_stamp(item.get("last_reading_at"))
    base_use = item.get("last_reading_use")
    if base_at is None or base_use is None or use < float(base_use):
        item["last_reading_use"] = use
        item["last_reading_at"] = _stamp(read_at)
        return True
    elapsed_days = (read_at - base_at).total_seconds() / 86400.0
    if elapsed_days < _MIN_INTERVAL_DAYS:
        return True
    if days_per_period:
        interval_rate = (use - float(base_use)) / (elapsed_days / days_per_period)
        n = int(item.get("estimated_rate_n") or 0)
        prev = item.get("estimated_rate")
        if n == 0 or prev is None:
            item["estimated_rate"] = interval_rate
        else:
            item["estimated_rate"] = RATE_EWMA_ALPHA * interval_rate + (1 - RATE_EWMA_ALPHA) * float(prev)
        item["estimated_rate_n"] = n + 1
    item["last_reading_use"] = use
    item["last_reading_at"] = _stamp(read_at)
    return True


def apply_fleet_usage(db, fleet_id: str, uid: str, entries: list[dict],
                      now: datetime | None = None) -> tuple[dict, dict]:
    """Apply meter readings; returns (response body, full recomputed forecast).

    Each row sets an item's ``current_use`` (and optionally its manual
    ``rate``); an optional ``read_at`` timestamps the reading (default: now)
    and feeds the per-item usage-rate estimate (see :func:`apply_reading`).
    """
    doc = db.fleets.find_one({"_id": fleet_id, "owner_id": uid})
    if doc is None:
        raise IngestError("Fleet not found (or not yours — tokens are personal).", 404)
    if not entries:
        raise IngestError("No rows to apply.")
    if len(entries) > MAX_ROWS:
        raise IngestError(f"Too many rows ({len(entries)}); the limit is {MAX_ROWS}.")

    now = now or _now()
    items = [dict(it) for it in (doc.get("items") or [])]
    by_id = {it["id"]: it for it in items}
    readings: list[tuple[datetime, int, str, dict]] = []
    for i, entry in enumerate(entries):
        where = f"row {i + 1}"
        item = _match(items, entry, where)
        update = {"current_use": _float(entry.get("current_use"), "current_use", where)}
        if entry.get("rate") not in (None, ""):
            update["rate"] = _float(entry.get("rate"), "rate", where)
        read_at = _read_at(entry.get("read_at"), where, now)
        if read_at > now + timedelta(minutes=10):
            raise IngestError(
                f"{where}: 'read_at' is in the future — include a UTC offset "
                f"(e.g. 2026-09-27T08:00:00+10:00) or use UTC."
            )
        readings.append((read_at, i, item["id"], update))

    days = fleet_service.period_days((doc.get("settings") or {}).get("period_label", "months"))
    updated: set[str] = set()
    ignored = 0
    # Chronological per item (row order breaks ties, so an untimestamped batch
    # keeps the historical "last row wins").
    for read_at, _i, item_id, update in sorted(readings, key=lambda r: (r[0], r[1])):
        item = by_id[item_id]
        if apply_reading(item, update["current_use"], read_at, days):
            if "rate" in update:
                item["rate"] = update["rate"]
            updated.add(item_id)
        else:
            ignored += 1

    db.fleets.update_one(
        {"_id": fleet_id, "owner_id": uid},
        {"$set": {"items": items, "updated_at": access.next_updated_at(doc.get("updated_at"))}},
    )
    fleet = from_doc(Fleet, db.fleets.find_one({"_id": fleet_id}))
    forecast = fleet_service.compute(db, fleet, [uid, SAMPLE_OWNER])
    workspace_changes.note_forecast(db, fleet, forecast)
    result = {
        "fleet": fleet.name,
        "updated_items": len(updated),
        "forecast": {
            k: forecast.get(k)
            for k in ("status", "expected", "interval", "periods", "period_label", "reason")
            if k in forecast
        },
    }
    if ignored:
        result["ignored_readings"] = ignored
    return result, forecast


def update_fleet_usage(db, fleet_id: str, uid: str, entries: list[dict]) -> dict:
    """Set ``current_use`` (and optionally ``rate``) on forecast-fleet items."""
    return apply_fleet_usage(db, fleet_id, uid, entries)[0]


# ---- degradation measurements --------------------------------------------------

def append_measurements(db, tracked_fleet_id: str, uid: str, rows: list[dict]) -> dict:
    """Append (time, value) readings to a tracked fleet's items.

    Idempotent: a reading identical to one the item already has is skipped, so
    re-sending the same export is safe. Everything is validated before any
    write.
    """
    fleet = degradation_service.get_tracked_fleet(db, tracked_fleet_id, owner_id=uid)
    if fleet is None or fleet.owner_id != uid:
        raise IngestError("Tracked fleet not found (or not yours).", 404)
    if not rows:
        raise IngestError("No rows to apply.")
    if len(rows) > MAX_ROWS:
        raise IngestError(f"Too many rows ({len(rows)}); the limit is {MAX_ROWS}.")

    tracked = degradation_service.list_fleet_items(db, fleet, uid)
    items = [{"id": it.id, "name": it.name, "obj": it} for it in tracked if it.owner_id == uid]

    # Validate every row first, grouping per item in time order.
    plan: dict[str, list[tuple[float, float]]] = {}
    for i, row in enumerate(rows):
        where = f"row {i + 1}"
        item = _match(items, row, where)
        t = _float(row.get("time") if row.get("time") is not None else row.get("t"), "time", where)
        y = _float(row.get("value") if row.get("value") is not None else row.get("y"), "value", where)
        plan.setdefault(item["id"], []).append((t, y))

    results = []
    for item_id, readings in plan.items():
        obj = next(x["obj"] for x in items if x["id"] == item_id)
        existing = [(m["t"], m["y"]) for m in (obj.measurements or [])]
        last_t = existing[-1][0] if existing else float("-inf")
        added = 0
        for t, y in sorted(readings):
            if (t, y) in existing:
                continue  # idempotent re-send
            if t <= last_t:
                raise IngestError(
                    f"{obj.name}: reading at t={t:g} is not after the item's "
                    f"latest ({last_t:g}) and isn't an exact duplicate."
                )
            obj = degradation_service.append_measurement(
                db, obj.model_id, item_id, t, y, uid
            )
            existing.append((t, y))
            last_t = t
            added += 1
        results.append({
            "item": obj.name,
            "added": added,
            "health": degradation_service.health_of(obj.prediction),
            "prediction": {
                k: (obj.prediction or {}).get(k)
                for k in ("failure_time", "prob_failed", "method")
            },
        })
    return {"fleet": fleet.name, "items": results}


# ---- dataset lives -------------------------------------------------------------

def _unit_id_column(db, dataset, uid: str, existing: pd.DataFrame, rows_df: pd.DataFrame) -> str | None:
    """The column naming each unit: the dataset's reading's unit id, else the one a fresh reading
    guesses, else the only text column whose every value is filled and different ("actuator":
    VA-01, VA-02...). None when there's no such column, or more than one candidate."""
    from backend.services import dataset_reading

    named = []
    try:
        named.append(dataset_reading.for_dataset_db(db, dataset, [uid])[0].get("i"))
    except Exception:  # noqa: BLE001 - no saved reading
        noted("services.ingest._unit_id_column")
        pass
    try:
        named.append(dataset_reading.guess_for_bytes(existing.to_csv(index=False).encode()).get("i"))
    except Exception:  # noqa: BLE001 - nothing guessed
        noted("services.ingest._unit_id_column")
        pass
    for col in named:
        if col and col in existing.columns and col in rows_df.columns:
            return col
    candidates = [
        c for c in existing.columns
        if c in rows_df.columns and not pd.api.types.is_numeric_dtype(existing[c])
        and existing[c].notna().all() and existing[c].astype(str).str.strip().is_unique
        and len(existing) > 1
    ]
    return candidates[0] if len(candidates) == 1 else None


def _drop_units_sent_again(db, dataset, uid: str, existing: pd.DataFrame,
                           rows_df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Lives keyed by a unit id (the dataset's reading names one, one row per unit): a unit sent again
    is its newer row, so its old row is dropped rather than counted twice (a re-export of the whole
    fleet stays the fleet, not two copies of it). Returns the existing rows to keep and how many were
    replaced. A dataset with no unit id, or several rows per unit (events), is appended as before."""
    col = _unit_id_column(db, dataset, uid, existing, rows_df)
    if not col:
        return existing, 0
    old_ids = existing[col].dropna().astype(str).str.strip()
    if old_ids.duplicated().any():
        return existing, 0  # several rows per unit already: rows are events, not lives
    new_ids = rows_df[col].dropna().astype(str).str.strip()
    twice = sorted(set(new_ids[new_ids.duplicated()]))
    if twice:
        shown = ", ".join(twice[:5])
        raise IngestError(f"Each unit is one row in this dataset ('{col}'), but these units are sent more than "
                          f"once: {shown}. Send one row per unit, with its latest age and status.")
    again = existing[col].astype(str).str.strip().isin(set(new_ids)) & existing[col].notna()
    return existing[~again], int(again.sum())


def append_dataset_rows(db, dataset_id: str, uid: str, rows_df: pd.DataFrame, refit: bool = True) -> dict:
    """Append rows to a dataset and (by default) refit its models in place. A unit already in a
    dataset of one row per unit is replaced by its new row (:func:`_drop_units_sent_again`)."""
    dataset = datasets_service.get_dataset(db, dataset_id, owner_id=uid)
    if dataset is None or dataset.owner_id != uid:
        raise IngestError("Dataset not found (or not yours).", 404)
    if rows_df.empty:
        raise IngestError("No rows to append.")
    if len(rows_df) > MAX_ROWS:
        raise IngestError(f"Too many rows ({len(rows_df)}); the limit is {MAX_ROWS}.")

    existing = datasets_service.load_dataframe(dataset)
    unknown = [c for c in rows_df.columns if c not in existing.columns]
    if unknown:
        raise IngestError(
            f"Unknown column(s): {', '.join(map(str, unknown))}. "
            f"The dataset's columns are: {', '.join(map(str, existing.columns))}."
        )

    existing, replaced = _drop_units_sent_again(db, dataset, uid, existing, rows_df)
    combined = pd.concat([existing, rows_df], ignore_index=True)
    csv_bytes = combined.to_csv(index=False).encode()
    from backend import config, storage

    if len(csv_bytes) > config.MAX_UPLOAD_BYTES:
        raise IngestError("The dataset would exceed the size limit after this append.")

    digest = storage.checksum(csv_bytes)
    if digest == dataset.checksum:
        return {"dataset": dataset.name, "appended": 0, "replaced": 0, "n_rows": int(combined.shape[0]),
                "refit": []}

    db.datasets.update_one(
        {"_id": dataset_id, "owner_id": uid},
        {"$set": {
            "data": csv_bytes,
            "checksum": digest,
            "n_rows": int(combined.shape[0]),
            # Rows appended show the dataset as changed in "what changed" (#41).
            "updated_at": _now(),
        }},
    )

    refit_report = []
    if refit:
        models = [
            m for m in datasets_service.models_for_dataset(db, dataset_id, uid)
            if m.owner_id == uid and (m.spec or {}).get("mapping")
        ][:REFIT_CAP]
        for m in models:
            spec = m.spec or {}
            try:
                updated = models_service.update_fit(
                    db, m.id, uid,
                    spec.get("distribution_id", m.distribution_id),
                    spec.get("mapping", {}),
                    spec.get("covariates", []),
                    spec.get("formula"),
                    spec.get("unit"),
                    spec.get("options"),
                )
                refit_report.append({
                    "model": updated.name,
                    "id": updated.id,
                    "status": "refit",
                    "n": (updated.results or {}).get("n"),
                })
            except (fitting.FitError, models_service.ModelNotFound) as exc:
                refit_report.append({"model": m.name, "id": m.id, "status": "failed", "detail": str(exc)})

    return {
        "dataset": dataset.name,
        "appended": int(rows_df.shape[0]) - replaced,
        "replaced": replaced,
        "n_rows": int(combined.shape[0]),
        "refit": refit_report,
    }


# ---- request-body parsing -------------------------------------------------------

def _read_csv_body(body: bytes) -> pd.DataFrame:
    """A text/csv body as a DataFrame, within the CSV shape limits."""
    from backend.fitting import FitError, read_csv_bytes

    try:
        return read_csv_bytes(bytes(body), what="the CSV body")
    except FitError as exc:
        raise IngestError(str(exc))


def rows_from_request(content_type: str, body: bytes, json_keys: tuple[str, ...]) -> list[dict]:
    """Rows from either a JSON body ({<key>: [...]}) or a raw text/csv body."""
    import json as _json

    if "csv" in (content_type or ""):
        return _read_csv_body(body).to_dict(orient="records")
    try:
        payload = _json.loads(body or b"{}")
    except _json.JSONDecodeError:
        raise IngestError("Body must be JSON (or text/csv with a CSV body).")
    rows = payload if isinstance(payload, list) else None
    if isinstance(payload, dict):
        rows = next((payload[key] for key in json_keys if isinstance(payload.get(key), list)), None)
    if rows is None:
        raise IngestError(
            f"Provide rows as a JSON array or under one of: {', '.join(json_keys)}."
        )
    if not all(isinstance(row, dict) for row in rows):
        raise IngestError("Each row must be a JSON object ({\"column\": value, ...}).")
    return rows


def dataframe_from_request(content_type: str, body: bytes) -> pd.DataFrame:
    if "csv" in (content_type or ""):
        return _read_csv_body(body)
    rows = rows_from_request(content_type, body, ("rows", "lives", "data"))
    if not rows:
        raise IngestError("No rows to append.")
    return pd.DataFrame(rows)
