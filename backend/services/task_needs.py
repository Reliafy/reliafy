"""What a task needs, as cells of a worksheet row: labour, tools, spares, consumables,
permits, downtime and its cost each time (a task's LSA record, `task.resources`, and the
cost typed on it).

The RCM exports write these columns (:func:`write`; the browser's copy is
`frontend/src/taskNeedsCells.js`) and the RCM and plan imports read them (:func:`read`), so a
position's worksheet gives a like position the same jobs, done the same way. A cell with
several entries separates them with ";". A quantity comes after "×": "Diaphragm kit × 1".
"""

from __future__ import annotations

import re
from typing import Any

COLUMNS = ["Labour hours", "Trade", "Tools", "Spares", "Consumables", "Permits", "Downtime hours", "Cost each time"]
MAX_LABOUR_HOURS = 10000  # a labour line's hours per person (the service's limit)

# The import's fields (backend.services.rcm_import.FIELDS), in the export's order.
FIELDS = [
    {"id": "labour_hours", "label": "Labour hours",
     "help": "Optional: the hours one person takes to do the task. It goes on the task's labour (LSA), with the trade. "
             "Two people is “2 × 1.5”; several trades are separated by “;”.",
     "synonyms": ["labour hours", "labor hours", "man hours", "manhours", "person hours", "labour hrs",
                  "labor hrs", "work hours", "craft hours", "hours per person"]},
    {"id": "trade", "label": "Trade",
     "help": "Optional: who does the task (“Mechanic”, “Electrician”). It goes on the task and its labour.",
     "synonyms": ["trade", "craft", "labour trade", "labor trade", "skill", "work centre", "work center"]},
    {"id": "tools", "label": "Tools",
     "help": "Optional: the tools the task takes, separated by “;” (“Torque wrench; Feeler gauge × 2”).",
     "synonyms": ["tools", "tools needed", "support equipment", "tooling"]},
    {"id": "spares", "label": "Spares",
     "help": "Optional: the parts it fits, separated by “;”, each with how many (“Seal kit SK-75 × 1”). One named as a "
             "part in your parts list, or by its part number, is linked to it.",
     "synonyms": ["spares", "task spares", "spares needed", "parts needed"]},
    {"id": "consumables", "label": "Consumables",
     "help": "Optional: what it uses up, separated by “;”, each with how much and, if you know it, what that much costs "
             "(“ISO VG 68 oil × 0.5 L @ 4.50”).",
     "synonyms": ["consumables", "task consumables"]},
    {"id": "permits", "label": "Permits",
     "help": "Optional: the permits the task needs, separated by “;”.",
     "synonyms": ["permits", "permit", "permits needed", "permits required"]},
    {"id": "downtime_hours", "label": "Downtime hours",
     "help": "Optional: the hours the equipment is down for the task.",
     "synonyms": ["downtime hours", "task downtime", "downtime hrs"]},
    {"id": "cost_each", "label": "Cost each time",
     "help": "Optional: what doing the task once costs, typed. It stands in place of the cost worked out from its "
             "labour and parts.",
     "synonyms": ["cost each time", "cost per task", "cost each"]},
]
IDS = [f["id"] for f in FIELDS]

_NUM = r"[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+"
_HOURS = re.compile(rf"\s*(?:([0-9]+)\s*×\s*)?({_NUM})\s*(?:h|hr|hrs|hour|hours)?\.?\s*", re.I)
_QTY = re.compile(rf"(.*\S)\s*×\s*({_NUM})\s*([^\d@;×]*?)\s*(?:@\s*\D{{0,3}}({_NUM})\s*)?", re.S)


def _value(text: str) -> float:
    return float(text.replace(",", "."))


def _entries(cell: str) -> list[str]:
    return [x.strip() for x in re.split(r"[;\n\r]+", cell) if x.strip()]


def _hours(cell: str) -> list[tuple[int, float]] | None:
    """A Labour hours cell as (people, hours each) per entry ("0.4", "1.5 h", "2 × 1.5; 0.5"), or None."""
    out = []
    for part in _entries(cell):
        m = _HOURS.fullmatch(part)
        if not m or not 0 <= _value(m.group(2)) <= MAX_LABOUR_HOURS:
            return None
        out.append((int(m.group(1) or 1), _value(m.group(2))))
    return out or None


def _number(cell: str) -> float | None:
    """A plain amount: "322.5", "$1,800", "4 h"; None when it isn't one."""
    text = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", cell.strip())
    m = re.fullmatch(rf"\D{{0,4}}?({_NUM})\s*(?:h|hrs?|hours?)?", text, re.I)
    return _value(m.group(1)) if m and "-" not in text else None


def read(cell, mapping: dict, clip) -> tuple[dict, list[str]]:
    """A row's cells as what its task takes: ``({trade?, hours?, labour?, tools?, spares?, consumables?,
    permits?, downtime_hours?, cost?}, problems)``. ``cell(field)`` gives a cell's text; hours is one
    person's (one labour line, with the trade), labour several lines. Each problem names the column."""
    out: dict[str, Any] = {}
    problems: list[str] = []

    def bad(field: str, why: str) -> None:
        problems.append(f"{mapping[field]} “{cell(field)[:40]}”: {why}")

    if cell("trade"):
        out["trade"] = clip(cell("trade"))
    if cell("labour_hours"):
        hours = _hours(cell("labour_hours"))
        if hours is None:
            bad("labour_hours", f"labour hours are a number of hours, 0 to {MAX_LABOUR_HOURS:,}.")
        elif len(hours) == 1 and hours[0][0] == 1:
            out["hours"] = hours[0][1]
        else:
            trades = _entries(cell("trade"))
            if len(trades) not in (0, 1, len(hours)):
                bad("labour_hours", f"{len(hours)} entries, and {len(trades)} trades: give one trade for each.")
            else:
                if len(trades) < len(hours):
                    trades = (trades or [""]) * len(hours)
                out["labour"] = [{"trade": clip(t), "people": n, "hours": h} for t, (n, h) in zip(trades, hours)]
                out["trade"] = clip(trades[0])
    for field in ("tools", "spares", "consumables"):
        lines = []
        for part in _entries(cell(field)):
            m = _QTY.fullmatch(part)
            if field == "consumables":
                if not m:
                    bad(field, "each consumable says how much, such as “Grease × 0.2 kg”.")
                    break
                line = {"name": clip(m.group(1)), "qty": _value(m.group(2)), "unit": m.group(3).strip()}
                if m.group(4):
                    line["cost"] = _value(m.group(4))
            elif m and not m.group(3).strip() and not m.group(4):
                line = {"name": clip(m.group(1)), "qty": _value(m.group(2))}
            else:
                line = {"name": clip(part)}
            lines.append(line)
        if lines:
            out[field] = lines
    if _entries(cell("permits")):
        out["permits"] = [clip(x) for x in _entries(cell("permits"))]
    for field, key, what in (("downtime_hours", "downtime_hours", "a number of hours"), ("cost_each", "cost", "an amount")):
        if cell(field):
            value = _number(cell(field))
            if value is None:
                bad(field, f"it should be {what}, such as {'2' if key == 'downtime_hours' else '322.50'}.")
            else:
                out[key] = value
    return {k: v for k, v in out.items() if v != ""}, problems


def _plain(value) -> str:
    return f"{float(value):.10g}"


def _name(text) -> str:
    return " ".join(str(text or "").replace(";", ",").split())


def write(task: dict | None) -> list:
    """A task (its ``resources``, ``trade`` and ``cost``) as the cells of ``COLUMNS``. A cost worked out
    from its labour and parts is left blank: it would come back as one typed over them."""
    if not task:
        return [""] * len(COLUMNS)
    r = task.get("resources") or {}
    labour = r.get("labour") or []
    one = len(labour) == 1 and (labour[0].get("people") or 1) == 1
    hours = labour[0].get("hours") if one else "; ".join(
        (f"{int(x.get('people') or 1)} × " if (x.get("people") or 1) != 1 else "") + _plain(x.get("hours") or 0) for x in labour)
    trades = [_name(x.get("trade") or task.get("trade")) for x in labour]
    trade = "; ".join(trades) if len(set(trades)) > 1 else (trades or [task.get("trade") or ""])[0]
    access = r.get("access") or {}
    cost = task.get("cost")
    if isinstance(cost, dict):  # as the RCM read gives it: {amount, source}
        cost = cost.get("amount") if cost.get("source") == "typed" else None

    def counted(x: dict) -> str:
        # A name that itself ends in "× 2" always says its own quantity after it.
        asks = x.get("qty") is not None or _QTY.fullmatch(_name(x.get("name")))
        return _name(x.get("name")) + (f" × {_plain(x['qty'] if x.get('qty') is not None else 1)}" if asks else "")

    used = [f"{_name(x.get('name'))} × {_plain(x.get('qty') or 0)}{' ' + x['unit'] if x.get('unit') else ''}"
            + (f" @ {_plain(x['cost'])}" if x.get("cost") is not None else "") for x in r.get("consumables") or []]
    return [
        hours if hours is not None else "", trade, "; ".join(counted(x) for x in r.get("tools") or []),
        "; ".join(counted(x) for x in r.get("spares") or []), "; ".join(used),
        "; ".join(_name(x) for x in access.get("permits") or []),
        access.get("downtime_hours") if access.get("downtime_hours") is not None else "",
        cost if cost is not None else "",
    ]
