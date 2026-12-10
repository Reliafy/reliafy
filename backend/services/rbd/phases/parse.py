"""Reading a diagram's stored phases: each field checked and cleaned, the phases carried into
a saved graph, an edit applied, and the warnings a diagram's phases raise.
"""

from __future__ import annotations

import math

from backend.errors import client_message
from backend.services.rbd.phases.notes import MAX_NAME, MAX_PHASES, PhaseError


# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------
def _ids(value, where: str, field: str = "not_needed") -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise PhaseError(f"{where}: {field} must be a list of block ids.")
    out = []
    for v in value:
        if not isinstance(v, (str, int)) or isinstance(v, bool) or str(v).strip() == "":
            raise PhaseError(f"{where}: {field} must be a list of block ids.")
        out.append(str(v).strip())
    return list(dict.fromkeys(out))


def _votes(value, where: str) -> dict[str, int]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseError(f"{where}: votes must map a vote node's id to the number of inputs it needs.")
    out = {}
    for key, n in value.items():
        if isinstance(n, bool):
            raise PhaseError(f"{where}: votes for '{key}' must be a whole number of at least 1.")
        try:
            number = float(n)
        except (TypeError, ValueError):
            raise PhaseError(f"{where}: votes for '{key}' must be a whole number of at least 1.") from None
        if not math.isfinite(number) or number != int(number) or number < 1:
            raise PhaseError(f"{where}: votes for '{key}' must be a whole number of at least 1.")
        out[str(key)] = int(number)
    return out


def _dormancy(value, where: str, standby: list[str]) -> dict[str, float]:
    """{block id: how fast it ages while idle on standby, 0 (cold) to 1 (hot)}: kept only for the
    blocks on standby in the phase (a block's setting goes with its state); 0 is the default, so
    left out."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseError(f"{where}: dormancy maps a standby block's id to how fast it ages while idle (0 to 1).")
    out = {}
    for key, f in value.items():
        if isinstance(f, bool):
            raise PhaseError(f"{where}: the dormancy of '{key}' must be a number from 0 to 1.")
        try:
            number = float(f)
        except (TypeError, ValueError):
            raise PhaseError(f"{where}: the dormancy of '{key}' must be a number from 0 to 1.") from None
        if not math.isfinite(number) or number < 0 or number > 1:
            raise PhaseError(f"{where}: the dormancy of '{key}' must be a number from 0 to 1.")
        if str(key) in standby and number > 0:
            out[str(key)] = number
    return out


def _start_probability(value, where: str, standby: list[str]) -> dict[str, float]:
    """{block id: the chance it starts when the phase calls on it, 0 to 1}: kept only for the blocks
    on standby in the phase; 1 (it always starts) is the default, so left out."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseError(f"{where}: start_probability maps a standby block's id to the chance it starts (0 to 1).")
    out = {}
    for key, p in value.items():
        if isinstance(p, bool):
            raise PhaseError(f"{where}: the chance '{key}' starts must be a number from 0 to 1.")
        try:
            number = float(p)
        except (TypeError, ValueError):
            raise PhaseError(f"{where}: the chance '{key}' starts must be a number from 0 to 1.") from None
        if not math.isfinite(number) or number < 0 or number > 1:
            raise PhaseError(f"{where}: the chance '{key}' starts must be a number from 0 to 1.")
        if str(key) in standby and number < 1:
            out[str(key)] = number
    return out


#: The most blocks a phase may give a life model of their own.
def _demands(value, where: str) -> dict[str, int]:
    """A phase's ``demands``: ``{block id: how many times its one-shot block is called on in the
    phase}`` (whole numbers, 0 or more)."""
    from backend.services.rbd_one_shot import MAX_DEMANDS

    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseError(f"{where}: demands must be an object of block id → how many times it is called on.")
    out = {}
    for nid, n in value.items():
        try:
            f = float(n)
        except (TypeError, ValueError):
            f = float("nan")
        if isinstance(n, bool) or not math.isfinite(f) or f < 0 or f != int(f) or f > MAX_DEMANDS:
            raise PhaseError(f"{where}: a one-shot block's demands in a phase must be a whole number from 0 to "
                             f"{MAX_DEMANDS:,} (got {n!r} for {nid}).")
        out[str(nid)] = int(f)
    return out


_TIME_UNITS = ("second", "minute", "hour", "day", "week", "month", "year")


def _usage(value, where: str) -> dict[str, float]:
    """A phase's ``usage``: ``{unit: amount}``, how much of a measure other than time the phase
    uses (``{"Landings": 50}``): 0 or more of each, in a unit that isn't a time (the phase's
    duration is its time)."""
    from backend.units import canonical_unit, normalize_unit

    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseError(f"{where}: usage must be an object of unit → amount, e.g. {{\"Landings\": 50}}.")
    out: dict[str, float] = {}
    for unit, amount in value.items():
        key = normalize_unit(unit)
        if key is None:
            raise PhaseError(f"{where}: give each usage amount a unit (landings, starts, cycles).")
        if key in _TIME_UNITS:
            raise PhaseError(f"{where}: {unit} is a time; the phase's duration is its time, and usage is for "
                             "counts such as landings, starts or cycles.")
        try:
            f = float(amount)
        except (TypeError, ValueError):
            f = float("nan")
        if isinstance(amount, bool) or not math.isfinite(f) or f < 0:
            raise PhaseError(f"{where}: its {unit} must be a number of at least 0.")
        name = canonical_unit(unit)
        if any(normalize_unit(k) == key for k in out):
            raise PhaseError(f"{where}: {unit} is given twice.")
        out[name] = f
    return out


def _usage_rates(value, where: str) -> dict[str, float]:
    """A phase's ``usage_rates``: ``{block id: its second clock per hour in the phase}`` for blocks on a
    life on two clocks (starts per hour: 6 a day is 0.25), in place of the block's own rate."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseError(f"{where}: usage_rates must be an object of block id → its rate in the phase.")
    out = {}
    for nid, rate in value.items():
        try:
            f = float(rate)
        except (TypeError, ValueError):
            f = float("nan")
        if isinstance(rate, bool) or not math.isfinite(f) or f < 0:
            raise PhaseError(f"{where}: a block's usage rate in a phase must be a number of at least 0 "
                             f"(got {rate!r} for {nid}).")
        out[str(nid)] = f
    return out


MAX_PHASE_MODELS = 50


def _models(value, where: str) -> dict[str, dict]:
    """{block id: its life model in this phase}, in a block's own model shape (a distribution with
    its parameters; a saved model's id and name may ride along): the block runs on it through the
    phase, its age carried in and out. Built when the mission is worked out."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PhaseError(f"{where}: models maps a block's id to its life model in this phase.")
    if len(value) > MAX_PHASE_MODELS:
        raise PhaseError(f"{where}: at most {MAX_PHASE_MODELS} blocks can have a model of their own in a phase.")
    out = {}
    for key, model in value.items():
        nid = str(key).strip()
        if not nid or model is None:
            continue
        if not isinstance(model, dict) or not model.get("distribution_id") or not isinstance(model.get("params"), list):
            raise PhaseError(f"{where}: the model of block '{nid}' must be a distribution with its parameters "
                             "({distribution_id, params: [{name, value}]}).")
        keep = {k: model[k] for k in ("distribution_id", "distribution", "params", "extras", "model_id", "name")
                if model.get(k) is not None}
        out[nid] = keep
    return out


#: The most covariate values a phase may set (its own, and per block).
MAX_VALUES = 200


def _value(v, what: str):
    """One covariate value: a finite number, a choice's code (text), or (#372) a schedule over the
    phase ({"expression": …} in the phase's own time t, or {"table": [{t, value}], "period"?}).
    None for blank."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, dict):
        from backend.services import rbd_tvc

        try:
            return rbd_tvc.phase_schedule(v, what.rsplit(": ", 1)[-1])
        except rbd_tvc.ScheduleError as exc:
            raise PhaseError(f"{what}: {str(exc).split(': ', 1)[-1]}") from None
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise PhaseError(f"{what} must be a number (or a choice).")
    if isinstance(v, str):
        text = v.strip()[:MAX_NAME]
        try:
            number = float(text)
        except ValueError:
            return text
        v = number
    v = float(v)
    if not math.isfinite(v):
        raise PhaseError(f"{what} must be a finite number.")
    return v


def _values(raw, where: str) -> dict:
    """A phase's Use and Environment values, set once for the phase: {covariate name: value}."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise PhaseError(f"{where}: values maps a covariate's name to its value in this phase.")
    if len(raw) > MAX_VALUES:
        raise PhaseError(f"{where}: at most {MAX_VALUES} values.")
    out = {}
    for key, v in raw.items():
        name = " ".join(str(key or "").split())[:MAX_NAME]
        if not name:
            raise PhaseError(f"{where}: a value needs the covariate's name.")
        value = _value(v, f"{where}: {name}")
        if value is not None:
            out[name] = value
    return out


def _block_values(raw, where: str) -> dict:
    """A phase's values for single blocks, over the phase's own: {block id: {input key: value}}."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise PhaseError(f"{where}: block_values maps a block's id to its own values in this phase.")
    out = {}
    for nid, vals in raw.items():
        if not isinstance(vals, dict):
            raise PhaseError(f"{where}: block_values for '{nid}' must map an input to its value.")
        got = {}
        for key, v in vals.items():
            value = _value(v, f"{where}: {key} of block '{nid}'")
            if value is not None and str(key).strip():
                got[str(key).strip()] = value
        if got:
            out[str(nid)] = got
    if sum(len(v) for v in out.values()) > MAX_VALUES:
        raise PhaseError(f"{where}: at most {MAX_VALUES} block values.")
    return out


def parse_phases(raw) -> list[dict]:
    """The phases in their clean stored shape. Raises :class:`PhaseError`."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PhaseError("phases must be a list of {name, duration}.")
    if len(raw) > MAX_PHASES:
        raise PhaseError(f"a mission can have at most {MAX_PHASES} phases (got {len(raw)}).")
    out, names = [], set()
    for i, phase in enumerate(raw):
        where = f"phase {i + 1}"
        if not isinstance(phase, dict):
            raise PhaseError(f"{where} must be an object with a name and a duration.")
        name = str(phase.get("name") or "").strip()[:MAX_NAME]
        if not name:
            raise PhaseError(f"{where} needs a name.")
        where = f"phase “{name}”"
        if name.casefold() in names:
            raise PhaseError(f"two phases are named “{name}”: give each phase its own name.")
        names.add(name.casefold())
        duration = phase.get("duration")
        try:
            value = float(duration)
        except (TypeError, ValueError):
            value = float("nan")
        if isinstance(duration, bool) or not math.isfinite(value) or value < 0:
            raise PhaseError(f"{where}: the duration must be a number of at least 0.")
        clean = {"name": name, "duration": value}
        not_needed = _ids(phase.get("not_needed"), where)
        if not_needed:
            clean["not_needed"] = not_needed
        standby = _ids(phase.get("standby"), where, "standby")
        both = [b for b in standby if b in not_needed]
        if both:
            raise PhaseError(f"{where}: a block is either on standby or not needed, not both ({', '.join(both)}).")
        if standby:
            clean["standby"] = standby
        guaranteed = _ids(phase.get("guaranteed"), where, "guaranteed")
        both = [b for b in guaranteed if b in not_needed or b in standby]
        if both:
            raise PhaseError(f"{where}: a block is in one state in a phase: guaranteed working, standby or not "
                             f"needed, not two ({', '.join(both)}).")
        if guaranteed:
            clean["guaranteed"] = guaranteed
        dormancy = _dormancy(phase.get("dormancy"), where, standby)
        if dormancy:
            clean["dormancy"] = dormancy
        starts = _start_probability(phase.get("start_probability"), where, standby)
        if starts:
            clean["start_probability"] = starts
        models = _models(phase.get("models"), where)
        if models:
            clean["models"] = models
        votes = _votes(phase.get("votes"), where)
        if votes:
            clean["votes"] = votes
        demands = _demands(phase.get("demands"), where)
        if demands:
            clean["demands"] = demands
        usage = _usage(phase.get("usage"), where)
        if usage:
            clean["usage"] = usage
        rates = _usage_rates(phase.get("usage_rates"), where)
        if rates:
            clean["usage_rates"] = rates
        values = _values(phase.get("values"), where)
        if values:
            clean["values"] = values
        block_values = _block_values(phase.get("block_values"), where)
        if block_values:
            clean["block_values"] = block_values
        out.append(clean)
    return out


def carry(graph: dict, out: dict) -> None:
    """Copy a graph's phases, cleaned, into ``out`` (a normalised or compact
    graph). Raises :class:`backend.services.rbd_graph.GraphError` for a
    setting that can't be read."""
    from backend.services.rbd_graph import GraphError

    from backend.services import rbd_missions

    if graph.get("phases"):
        try:
            phases = parse_phases(graph["phases"])
        except PhaseError as exc:
            raise GraphError(str(exc)) from None
        if phases:
            out["phases"] = phases
    try:
        rbd_missions.carry(graph, out)
    except rbd_missions.MissionError as exc:
        raise GraphError(str(exc)) from None


def apply_set(graph: dict, op: dict) -> list[str]:
    """change rbd_edit's ``set`` of ``phases`` ([] clears them): what was done, in
    words. Raises :class:`backend.services.rbd_graph.GraphError`."""
    from backend.services.rbd_graph import GraphError

    if op.get("phases") is None:
        return []
    try:
        phases = parse_phases(op["phases"])
    except PhaseError as exc:
        raise GraphError(str(exc)) from None
    if not phases:
        graph.pop("phases", None)
        return ["phased mission cleared"]
    if graph.get("network"):
        raise GraphError("a network has no phases — set network false too.")
    graph["phases"] = phases
    return [f"phased mission set ({', '.join(p['name'] for p in phases)})"]


def has_phases(graph: dict) -> bool:
    """Has the diagram's own phased mission (``phases``)."""
    return bool(isinstance(graph, dict) and graph.get("phases"))


def validation_warnings(graph: dict) -> list[str]:
    """Problems with a diagram's phases that the builder's check reports as
    warnings (the diagram itself is still valid): a malformed setting, blocks
    that are no longer in the diagram, or a vote count its wiring can't meet."""
    if not has_phases(graph):
        return []
    try:
        phases = parse_phases(graph.get("phases"))
    except PhaseError as exc:
        return [f"Phased mission: {client_message(exc)}"]
    nodes = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
    feeding: dict = {}
    for e in graph.get("edges") or []:
        if isinstance(e, dict) and e.get("target") is not None:
            feeding[e["target"]] = feeding.get(e["target"], 0) + 1
    out = []
    for phase in phases:
        gone = [b for b in [*phase.get("not_needed", []), *phase.get("standby", []), *phase.get("guaranteed", []),
                            *(phase.get("models") or {})]
                if b not in nodes]
        if gone:
            out.append(f"Phase “{phase['name']}” lists blocks that aren't in the diagram any more "
                       f"({', '.join(gone)}); they're ignored.")
        for nid, n in (phase.get("votes") or {}).items():
            node = nodes.get(nid)
            if node is None or node.get("type") != "knode":
                out.append(f"Phase “{phase['name']}” sets a vote count for '{nid}', which isn't a vote node; "
                           "it's ignored.")
            elif n > feeding.get(nid, 0):
                label = (node.get("data") or {}).get("label") or "vote node"
                out.append(f"Phase “{phase['name']}”: the {label} ({nid}) needs {n} working inputs but only "
                           f"{feeding.get(nid, 0)} feed it.")
    return out
