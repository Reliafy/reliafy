"""The covariates a mission's phases can set: the rows a diagram offers, and each phase's values on them."""

from __future__ import annotations

import json
from typing import Callable

from backend.services import covariate_binding as cb
from backend.errors import client_message


# ---- the covariates a mission's phases can set ------------------------------------------------

def _inputs_cache(inputs_for: Callable[[dict], list]) -> Callable[[dict], list]:
    seen: dict = {}

    def get(binding: dict) -> list:
        key = json.dumps(binding, sort_keys=True, default=str)
        if key not in seen:
            try:
                seen[key] = inputs_for(binding)
            except cb.BindingError as exc:
                seen[key] = exc
        if isinstance(seen[key], Exception):
            raise seen[key]
        return seen[key]

    return get


def _norm(text) -> str:
    return cb._norm(text)


def gather(graph: dict, inputs_for: Callable[[dict], list]) -> dict:
    """Every Use and Environment covariate a mission's phases can set: the inputs left open at the
    positions of the diagram's bound blocks, one row per covariate however many blocks it feeds.
    {rows: [{name, role, unit, kind, choices, limits, help, symbol, diagram (the diagram's own value,
    or None), blocks: [{id, label, key, own (the block's own value, or None), default}]}],
    problems: [{id, label, problem}]}. Rows go Use first, then Environment, each A–Z; design
    covariates are fixed at the position and never appear."""
    conditions = (graph or {}).get("conditions") or []
    rows: dict = {}
    problems = []
    for n in (graph or {}).get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model") or {}
        if model.get("kind") == "regression" and not (data.get("repeat_of")):
            _regression_rows(rows, n, conditions)
            continue
        if model.get("kind") != "bound":
            continue
        nid = n.get("id")
        label = data.get("label") or nid
        binding = model.get("binding") or {}
        try:
            inputs = inputs_for(binding)
        except cb.BindingError as exc:
            problems.append({"id": nid, "label": label, "problem": client_message(exc)})
            continue
        fixed = binding.get("fixed") or {}
        own = data.get("covariate_values") or {}
        mapping = data.get("covariate_map") or {}
        for inp in inputs:
            key = inp["key"]
            if key in fixed or inp.get("role") == "design":
                continue
            c = cb.match_condition(inp, conditions, mapping.get(key))
            name = c["name"] if c else (mapping.get(key) or inp.get("label") or key)
            gk = (_norm(name), cb._unit(inp.get("unit")), inp.get("role") or "use")
            row = rows.get(gk)
            if row is None:
                row = rows[gk] = {
                    "name": name, "role": inp.get("role") or "use", "unit": inp.get("unit") or "",
                    "kind": inp.get("kind") or "number", "choices": inp.get("choices"),
                    "limits": inp.get("limits") or [], "help": inp.get("help") or "", "symbol": inp.get("symbol"),
                    "diagram": c.get("value") if c else None, "blocks": [],
                    # A temperature fitted in kelvin: typed in °C, K or °F (covariate_binding.temperature_kelvin).
                    **({"temperature": True, "units": inp.get("units"), "entered_unit": inp.get("entered_unit")}
                       if inp.get("temperature") else {})}
            # Every name the row is known by: a phase's value saved under the input's own name still
            # reaches it once a diagram value of another name is matched to it (#1126).
            for alias in (name, mapping.get(key), inp.get("label"), inp.get("name"), inp.get("symbol"), key):
                if alias not in (None, "") and alias not in row.setdefault("aliases", []):
                    row["aliases"].append(alias)
            value = own.get(key)
            row["blocks"].append({"id": nid, "label": label, "key": key,
                                  "own": None if value in (None, "") else value, "default": inp.get("default")})
    order = {"use": 0, "environment": 1}
    out = sorted(rows.values(), key=lambda r: (order.get(r["role"], 2), r["name"].casefold()))
    return {"rows": out, "problems": problems}


def _regression_rows(rows: dict, n: dict, conditions: list) -> None:
    """A block on a saved regression (proportional-hazards) model put straight in the diagram: each
    of its covariates is a row a phase can set, like a bound block's open input (the builder's "Set
    covariates" lists the same ones). Its value otherwise is the diagram's (matched by name) or the
    fit's default."""
    data = n.get("data") or {}
    model = data.get("model") or {}
    nid = n.get("id")
    label = data.get("label") or nid
    own = data.get("covariate_values") or {}
    for f in model.get("covariates") or []:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        name = str(f["name"])
        number = (f.get("type") or "number") == "number"
        unit = f.get("unit") or ""
        role = f.get("role") or cb._guess_role(name)
        hit = next((c for c in conditions if isinstance(c, dict) and _norm(c.get("name")) == _norm(name)), None)
        gk = (_norm(name), cb._unit(unit), role)
        row = rows.get(gk)
        if row is None:
            choices = None if number else [{"code": str(c), "label": str(c)} for c in f.get("choices") or f.get("levels") or []]
            row = rows[gk] = {
                "name": name, "role": role, "unit": unit, "kind": "number" if number else "choice",
                "choices": choices, "limits": [], "help": "A covariate of the proportional-hazards model.",
                "symbol": None, "diagram": hit.get("value") if hit else None, "blocks": []}
        value = own.get(name)
        row["blocks"].append({"id": nid, "label": label, "key": name, "own": None if value in (None, "") else value,
                              "default": f.get("default"), "regression": True})


def regression_values(rows: list[dict]) -> dict:
    """{block id: {covariate: value}} for the plain regression blocks of one phase's rows
    (:func:`phase_rows`): the value each uses there, where it has one."""
    out: dict = {}
    for row in rows:
        for b in row["blocks"]:
            if b.get("regression") and b.get("used") is not None:
                out.setdefault(b["id"], {})[b["key"]] = b["used"]
    return out


def _phase_value(phase: dict, row):
    """The phase's value for a covariate row (or a name): under the row's name, else under any other
    name the row is known by (``aliases``)."""
    values = phase.get("values") or {}
    names = [row] if isinstance(row, str) else [row.get("name"), *(row.get("aliases") or [])]
    for name in names:
        want = _norm(name)
        got = next((v for k, v in values.items() if _norm(k) == want and v not in (None, "")), None)
        if got is not None:
            return got
    return None


def phase_rows(rows: list[dict], phase: dict) -> list[dict]:
    """``rows`` for one phase: each with the phase's value (``value``), and each block with this
    phase's own value for it (``override``), the value it uses and where that comes from
    (``used``, ``source``: override, own, phase, diagram, default), or ``missing``; a row's
    ``missing`` lists the blocks still without a value. The phase's value is set once for every block
    it feeds, so it comes before a block's own value in the RBD (#1126): only a block's own value in
    this phase (``override``) beats it."""
    out = []
    block_values = phase.get("block_values") or {}
    for row in rows:
        value = _phase_value(phase, row)
        blocks, missing = [], []
        for b in row["blocks"]:
            override = (block_values.get(b["id"]) or {}).get(b["key"])
            if override is not None:
                used, source = override, "override"
            elif value is not None:
                used, source = value, "phase"
            elif b["own"] is not None:
                used, source = b["own"], "own"
            elif row.get("diagram") not in (None, ""):
                used, source = row["diagram"], "diagram"
            elif b.get("default") is not None:
                used, source = b["default"], "default"
            else:
                used, source = None, None
            blocks.append({**b, "override": override, "used": used, "source": source, "missing": source is None})
            if source is None:
                missing.append(b["label"])
        out.append({**row, "value": value, "blocks": blocks, "missing": missing})
    return out


def phase_graph(graph: dict, phase: dict, rows: list[dict]) -> dict:
    """The diagram as one phase sees it: the phase's values as the diagram's Use and Environment
    values (over the diagram's own), and each block's values for the phase over its own."""
    conditions = [dict(c) for c in (graph or {}).get("conditions") or [] if isinstance(c, dict)]
    # The phase's value over a block's own value in the RBD (#1126): {block id: {key: value}}.
    phase_own: dict = {}
    for row in rows:
        value = _phase_value(phase, row)
        if value is None:
            continue
        hit = next((c for c in conditions if _norm(c.get("name")) == _norm(row["name"])), None)
        if hit is not None:
            hit["value"] = value
        else:
            conditions.append({"name": row["name"], "role": row["role"], "unit": row["unit"], "value": value})
        for b in row["blocks"]:
            if b.get("own") is None:
                continue  # it takes the phase's value through the diagram's, as matched
            v = value
            if row.get("temperature") and isinstance(v, (int, float)) and not isinstance(v, bool) \
                    and cb._is_temperature_unit(row.get("unit")):
                v = f"{v} {row['unit']}"  # read in the row's unit, as the diagram's value is
            phase_own.setdefault(b["id"], {})[b["key"]] = v
    block_values = phase.get("block_values") or {}
    nodes = []
    for n in (graph or {}).get("nodes") or []:
        own = {**(phase_own.get(n.get("id")) or {}), **(block_values.get(n.get("id")) or {})}
        if own:
            data = dict(n.get("data") or {})
            data["covariate_values"] = {**(data.get("covariate_values") or {}), **own}
            n = {**n, "data": data}
        nodes.append(n)
    return {**(graph or {}), "nodes": nodes, "conditions": conditions}


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
