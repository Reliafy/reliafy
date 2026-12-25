"""Measurement points, signal channels and readings."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


@router.post("/positions/{position_id}/points")
def add_point(position_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """kind counter, condition or setting (a value someone sets: range_min / range_max optional)."""
    return _run(m.add_point, position_id, body.get("name", ""), body.get("kind") or "condition", body.get("unit", ""),
                body.get("source") or "manual", body.get("tag", ""), body.get("alarm_above"), body.get("alarm_below"),
                range_min=body.get("range_min"), range_max=body.get("range_max"))


@router.post("/items/{item_id}/points")
def add_item_point(item_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A measurement point on an item (its own hour meter): it travels with the item."""
    return _run(m.add_point, None, body.get("name", ""), body.get("kind") or "condition", body.get("unit", ""),
                body.get("source") or "manual", body.get("tag", ""), body.get("alarm_above"), body.get("alarm_below"),
                item_id=item_id, range_min=body.get("range_min"), range_max=body.get("range_max"))


@router.post("/locations/{location_id}/points")
def add_location_point(location_id: str, body: dict = Body(...),
                       m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A counter on a location (an asset's run hours or landings): it counts every position there."""
    return _run(m.add_point, None, body.get("name", ""), body.get("kind") or "counter", body.get("unit", ""),
                body.get("source") or "manual", body.get("tag", ""), location_id=location_id)


# ---- signal channels (rows of the Explorer's Measurements tab; their own pages) --------------------------------------
# The same operations as the maintenance tool's signals.* / signal_data.* actions.

@router.get("/signals/channels")
def signal_channels(position_id: str | None = None, item_id: str | None = None,
                    m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.signal_channels, position_id, item_id)


@router.post("/signals/channels")
def add_signal_channel(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.add_signal_channel, body.get("position_id"), body.get("item_id"), body.get("name", ""),
                body.get("unit", ""), body.get("quantity", ""), body.get("sample_rate"), body.get("axes"),
                body.get("rpm"), body.get("tag", ""), body.get("mount", ""))


@router.get("/signals/channels/{channel_id}")
def signal_channel(channel_id: str, snapshots: int = 300, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.signal_channel, channel_id, snapshots)


@router.patch("/signals/channels/{channel_id}")
def update_signal_channel(channel_id: str, body: dict = Body(...),
                          m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    kwargs = {k: body[k] for k in ("name", "rpm", "tag", "mount", "sample_rate", "speed_channel_id") if k in body}
    return _run(m.update_signal_channel, channel_id, **kwargs)


@router.post("/signals/snapshots")
def add_signal_snapshot(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """One snapshot, from a signed-in session (a device uses POST /api/ingest/maintenance/snapshots)."""
    known = ("channel_id", "tag", "axes", "samples", "sample_rate", "unit", "spectrum", "value", "values", "running",
             "rpm", "note")
    return _run(m.add_signal_snapshot, body.get("time"), **{k: body[k] for k in known if k in body})


@router.get("/signals/channels/{channel_id}/spectra")
def signal_spectra(channel_id: str, ids: str, axis: str | None = None, f_min: float | None = None,
                   f_max: float | None = None, max_points: int = 600,
                   m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Several snapshots' spectra for one axis (ids: snapshot ids, comma separated)."""
    return _run(m.signal_spectra, [i for i in ids.split(",") if i], axis, f_min, f_max, max_points)


@router.get("/signals/snapshots/{snapshot_id}")
def signal_snapshot(snapshot_id: str, axis: str | None = None, f_min: float | None = None,
                    f_max: float | None = None, max_points: int = 1500, raw: bool = False,
                    m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.signal_snapshot, snapshot_id, axis, f_min, f_max, max_points, raw)


@router.get("/signals/channels/{channel_id}/band-preview")
def preview_signal_band(channel_id: str, low: float, high: float, axis: str | None = None, unit: str = "Hz",
                        m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.preview_signal_band, channel_id, low, high, axis, unit)


@router.post("/signals/channels/{channel_id}/bands")
def add_signal_band(channel_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.add_signal_band, channel_id, body.get("name", ""), body.get("low"), body.get("high"),
                body.get("axis"), body.get("unit") or "Hz", body.get("alarm_above"), body.get("alarm_below"),
                body.get("warn_above"), body.get("warn_below"))


@router.post("/signals/channels/{channel_id}/levels")
def add_signal_level(channel_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.add_signal_level, channel_id, body.get("name", ""), body.get("stat"), body.get("axis"),
                body.get("alarm_above"), body.get("alarm_below"), body.get("warn_above"), body.get("warn_below"))


@router.patch("/signals/bands/{point_id}")
def update_signal_band(point_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Change a band's name, limits or range (a new range starts a new version from now)."""
    keys = ("name", "low", "high", "axis", "unit", "alarm_above", "alarm_below", "warn_above", "warn_below")
    return _run(m.update_signal_band, point_id, **{k: body[k] for k in keys if k in body})


@router.get("/signals/storage")
def signal_storage(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.signal_storage)


@router.put("/signals/storage-cap")
def set_signal_storage_cap(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.set_signal_storage_cap, body.get("cap_mb"))


@router.post("/signals/bands/{point_id}/remove")
def remove_signal_band(point_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.remove_signal_band, point_id)


@router.get("/points")
def points_at(position_ids: str = "", item_ids: str = "", location_ids: str = "",
              m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The measurement points on several positions, items and locations (comma-separated
    ids): the Explorer's Measurements tab reads a branch of the tree with it."""
    ids = [[i.strip() for i in x.split(",") if i.strip()] for x in (position_ids, item_ids, location_ids)]
    return _run(m.points_at, *ids)


@router.post("/positions/{position_id}/consumables")
def record_consumable_use(position_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A consumable added at a position (salt into the pool): qty of a catalogue part
    (part_id) or a named one (name, unit), on a day (on, default today; or at), with its
    cost and note; a catalogue part comes out of stock at a store holding enough."""
    return _run(m.record_consumable_use, position_id, body.get("qty"), body.get("part_id"), body.get("name", ""),
                body.get("unit"), body.get("cost"), body.get("on"), body.get("note", ""), body.get("work_order_id"),
                body.get("at"), body.get("from_location_id"))


@router.get("/points/{point_id}")
def get_point(point_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.point, point_id)


@router.patch("/points/{point_id}")
def update_point(point_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.update_point, point_id, **{k: body[k] for k in ("name", "alarm_above", "alarm_below", "tag", "kind",
                                                                  "range_min", "range_max") if k in body})


@router.post("/points/{point_id}/move")
def move_point(point_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """To another position (position_id): a position's measurement point, with its readings."""
    return _run(m.move_point, point_id, body.get("position_id"))


@router.post("/points/{point_id}/readings")
def record_reading(point_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.record_reading, point_id, body.get("value"), body.get("on"), body.get("note", ""),
                body.get("at"), body.get("precision"), body.get("work_order_id"), body.get("task_id"))


@router.post("/readings/{reading_id}/void")
def void_reading(reading_id: str, body: dict = Body(default={}),
                 m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Strike out a manual reading, with the reason (required). Returns the point."""
    return _run(m.void_reading, reading_id, body.get("reason", ""))


@router.post("/readings/{reading_id}/correct")
def correct_reading(reading_id: str, body: dict = Body(...),
                    m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Correct a manual reading's value and/or date (``value``, ``on``), with the reason
    (required): the original is struck out and the corrected one recorded. Returns the point."""
    return _run(m.correct_reading, reading_id, body.get("value"), body.get("on"), body.get("reason", ""),
                body.get("at"), body.get("precision"), body.get("note"))
