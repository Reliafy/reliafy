"""Readings and signals: ``measurements.<action>`` (points and readings), ``signals.<action>`` and
``signal_data.<action>`` (channels, snapshots, bands and levels) and ``progression.<action>``
(time to the limit for a watched level).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import MEASUREMENTS, SIGNALS, SIGNAL_DATA
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.maintenance.progression import PROGRESSION
from backend.mcp_actions import choice as _choice


def maintenance_measurements(action: _choice(MEASUREMENTS), ctx: Context, point_id: str | None = None,
                             position_id: str | None = None, item_id: str | None = None,
                             location_id: str | None = None, name: str | None = None,
                             kind: Literal["counter", "condition", "setting"] | None = None,
                             range_min: Annotated[float | None, Field(description=(
                                 "The lowest value allowed (a setting's sanity check, not an alarm)."))] = None,
                             range_max: Annotated[float | None, Field(description=(
                                 "The highest value allowed."))] = None,
                             clear_range: bool | None = None,
                             work_order_id: str | None = None, task_id: str | None = None,
                             unit: str | None = None, source: Literal["manual", "automated"] | None = None,
                             tag: str | None = None, alarm_above: float | None = None,
                             alarm_below: float | None = None, clear_alarm_above: bool | None = None,
                             clear_alarm_below: bool | None = None, value: float | None = None,
                             on: Annotated[str | None, Field(description=(
                                 "record: the day it was read (default today; a past date backdates it). "
                                 "correct: the date it was really read (default unchanged)."))] = None,
                             note: str | None = None, reading_id: str | None = None,
                             reason: str | None = None, part_id: str | None = None,
                             cost: Annotated[float | None, Field(description=(
                                 "record, a consumable: what it cost (default the quantity × the part's unit "
                                 "cost)."))] = None,
                             at: Annotated[str | None, Field(description=(
                                 "When it was read: 2026-10-19T10:14 (seconds and up to nine decimals "
                                 "allowed; Z or an offset, else the workspace's time zone), or a coarser "
                                 "2026-10-19, 2026-10 or 2026."))] = None,
                             precision: Annotated[
                                 Literal["year", "month", "day", "hour", "minute", "second", "us", "ns"] | None,
                                 Field(description="How precisely the time is known (default: as given)."),
                             ] = None,
                             first_reading: Annotated[float | None, Field(description=(
                                 "meter_replaced: what the new meter reads."))] = None,
                             last_reading: Annotated[float | None, Field(description=(
                                 "meter_replaced: what the old meter read when it came off (default the last "
                                 "recorded)."))] = None,
                             started_at: Annotated[float | None, Field(description=(
                                 "meter_replaced: what the new meter read when it was fitted (default 0)."))] = None,
                             replacement_id: str | None = None, undo: bool | None = None) -> dict[str, Any]:
    """Measurement points (counters such as run hours, and condition measures with alarm limits) on a
    position or an item, and their manual readings. Counters drive tasks by use; condition alarms
    open inspections. Reading ids are in maintenance get.measurement_point."""
    m = m_for(ctx)
    if action == "add_point":
        return run(m.add_point, position_id, name or "", _d(kind, "counter" if location_id else "condition"), unit or "",
                   _d(source, "manual"), tag or "", alarm_above, alarm_below, item_id=item_id,
                   range_min=range_min, range_max=range_max, location_id=location_id)
    if action == "update_point":
        kwargs = {}
        if name is not None:
            kwargs["name"] = name
        if alarm_above is not None or clear_alarm_above:
            kwargs["alarm_above"] = None if clear_alarm_above else alarm_above
        if alarm_below is not None or clear_alarm_below:
            kwargs["alarm_below"] = None if clear_alarm_below else alarm_below
        if tag is not None:
            kwargs["tag"] = tag
        if kind is not None:
            kwargs["kind"] = kind
        if clear_range:
            kwargs |= {"range_min": None, "range_max": None}
        if range_min is not None:
            kwargs["range_min"] = range_min
        if range_max is not None:
            kwargs["range_max"] = range_max
        return run(m.update_point, point_id, **kwargs)
    if action == "move_point":
        return run(m.move_point, point_id, position_id)
    if action == "retire_point":
        return run(m.retire_point, point_id, reason or "")
    if action == "restore_point":
        return run(m.restore_point, point_id)
    if action == "record":
        if not point_id and position_id:
            # A consumable used at a position (no reading: salt added to the pool).
            return run(m.record_consumable_use, position_id, value, part_id, name or "", unit, cost, on,
                       note or "", work_order_id, at)
        if not point_id:
            raise ToolError("record takes point_id (a reading or a setting) or position_id with part_id or "
                            "name (a consumable used). See guide(action='maintenance_measurements.record').")
        return run(m.record_reading, point_id, value, on, note or "", at, precision, work_order_id, task_id)
    if action == "void":
        return run(m.void_reading, reading_id, reason)
    if action == "meter_replaced":
        if undo:
            return run(m.undo_meter_replacement, point_id, reason or "")
        if replacement_id:
            return run(m.correct_meter_replacement, point_id, replacement_id, last_reading, first_reading, started_at,
                       reason or "")
        return run(m.replace_meter, point_id, first_reading, last_reading, on, started_at, note or "")
    return run(m.correct_reading, reading_id, value, on, reason, at, precision, note)


def maintenance_signals(action: _choice(SIGNALS), ctx: Context, channel_id: str | None = None,
                        position_id: str | None = None, item_id: str | None = None, name: str | None = None,
                        unit: str | None = None, quantity: str | None = None,
                        sample_rate: Annotated[float | None, Field(description="Hz.")] = None,
                        axes: Annotated[dict[str, list[float]] | list[str] | None, Field(description=(
                            "add_channel: axis names [X, Y, Z]. add_snapshot: {axis name: [samples]}."))] = None,
                        rpm: float | None = None, clear_rpm: bool | None = None, tag: str | None = None,
                        mount: str | None = None, reason: str | None = None,
                        time: Annotated[str | None, Field(description=(
                            "ISO 8601 with a time zone: 2026-11-03T10:00:00+10:00 or ...Z. No default."))] = None,
                        samples: list[float] | None = None,
                        spectrum: Annotated[dict[str, Any] | None, Field(description=(
                            "A device's spectrum: {df (Hz per line) or freqs: [...], amplitudes: {axis: [...]} "
                            "(or one list), window?: hann, amplitude?: peak|rms}."))] = None,
                        value: float | None = None,
                        values: Annotated[dict[str, float] | None, Field(description="{axis: number}.")] = None,
                        running: bool | None = None, note: str | None = None, low: float | None = None,
                        high: float | None = None, axis: str | None = None,
                        alarm_above: float | None = None, alarm_below: float | None = None,
                        warn_above: float | None = None, warn_below: float | None = None,
                        stat: Literal["rms", "peak", "crest", "kurtosis", "mean", "value"] | None = None,
                        point_id: str | None = None, speed_channel_id: str | None = None,
                        cap_mb: float | None = None,
                        clear_limits: list[Literal["alarm_above", "alarm_below", "warn_above", "warn_below"]]
                        | None = None) -> dict[str, Any]:
    """Signal channels: sensors that send snapshots (vibration bursts, spectra, pressures). A watch band
    or level makes an ordinary measurement point, so alarms and trends work on it. Read with
    maintenance signal_data.…; the data format is in the guide (topic signals)."""
    m = m_for(ctx)
    if action == "add_channel":
        names = axes if isinstance(axes, list) else None
        if axes is not None and names is None:
            raise ToolError("axes is a list of axis names, like [X, Y, Z].")
        return run(m.add_signal_channel, position_id, item_id, name or "", unit or "", quantity or "",
                   sample_rate, names, rpm, tag or "", mount or "")
    if action == "update_channel":
        return run(m.update_signal_channel, channel_id, name, None if clear_rpm else (... if rpm is None else rpm),
                   tag, mount, ... if sample_rate is None else sample_rate,
                   ... if speed_channel_id is None else speed_channel_id)
    if action == "retire_channel":
        return run(m.retire_signal_channel, channel_id, reason or "")
    if action == "add_snapshot":
        wave = axes if isinstance(axes, dict) else None
        if axes is not None and wave is None:
            raise ToolError("axes is {axis name: [samples]}.")
        return run(m.add_signal_snapshot, time, channel_id, tag, wave, samples, sample_rate, unit, spectrum,
                   value, values, running, rpm, note or "")
    if action == "add_band":
        return run(m.add_signal_band, channel_id, name or "", low, high, axis, unit or "Hz", alarm_above,
                   alarm_below, warn_above, warn_below)
    if action == "add_level":
        return run(m.add_signal_level, channel_id, name or "", stat, axis, alarm_above, alarm_below, warn_above,
                   warn_below)
    if action == "update_band":
        cleared = set(clear_limits or [])
        given = {"alarm_above": alarm_above, "alarm_below": alarm_below, "warn_above": warn_above,
                 "warn_below": warn_below}
        limits = {k: None if k in cleared else v for k, v in given.items() if k in cleared or v is not None}
        return run(m.update_signal_band, point_id, name, low, high, axis, unit, **limits)
    if action == "storage_cap":
        return run(m.set_signal_storage_cap, cap_mb)
    return run(m.remove_signal_band, point_id, reason or "")


def maintenance_signal_data(action: _choice(SIGNAL_DATA), ctx: Context, channel_id: str | None = None,
                            snapshot_id: str | None = None, position_id: str | None = None,
                            item_id: str | None = None, snapshots: int | None = None, axis: str | None = None,
                            f_min: float | None = None, f_max: float | None = None,
                            max_points: Annotated[int | None, Field(ge=10, le=20000)] = None,
                            raw: bool | None = None) -> dict[str, Any]:
    """Signal channels and what they hold (see maintenance signals.…): channels, one channel with its
    bands and recent snapshot headings, and one snapshot's spectrum."""
    m = m_for(ctx)
    if action == "channels":
        return run(m.signal_channels, position_id, item_id)
    if action == "channel":
        return run(m.signal_channel, channel_id, _d(snapshots, 100))
    if action == "storage":
        return run(m.signal_storage)
    return run(m.signal_snapshot, snapshot_id, axis, f_min, f_max, _d(max_points, 1500), bool(raw))


def maintenance_progression(action: _choice(PROGRESSION), ctx: Context, point_id: str | None = None,
                            process: Literal["wiener", "gamma"] | None = None, limit: float | None = None,
                            since: Annotated[str | None, Field(description=(
                                "ISO 8601 date or time: use only readings from then (e.g. after a renewal)."))] = None,
                            confidence: Annotated[float | None, Field(ge=0.5, le=0.99)] = None,
                            unit_name: str | None = None) -> dict[str, Any]:
    """When a watched band (or any automated condition point) is expected to reach its alarm limit, with the
    uncertainty, and the same readings as a degradation series (see maintenance signals.…)."""
    m = m_for(ctx)
    if action == "time_to_limit":
        return run(m.time_to_limit, point_id, process or "wiener", limit, since, 0.8 if confidence is None else confidence)
    return run(m.progression_series, point_id, since, unit_name)
