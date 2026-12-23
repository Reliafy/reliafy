"""Tools with actions: the tables of each tool's actions, every action's own argument
schema, and the two functions that register such a tool.

Part of the core MCP tools (see backend/mcp_server.py, which re-exports every name here).
"""
import dataclasses
import inspect
import json
import types
from typing import Annotated, Any, Callable, Literal, Optional, Union, get_args, get_origin

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import ConfigDict, Field, ValidationError, validate_call

from backend.mcp_actions import Table, check

from backend.mcp.server import LISTED_SCHEMAS, _tool


# ---- Tools with actions ---------------------------------------------------------
#
# A few tools, each doing one area's work: reads and calculations apart from
# writes (Claude approves a tool, not an action, and an API token's scope
# follows the tool's read / write annotation), one action (or, for get / list,
# kind) per call. Each action is a plain function below with its own typed
# arguments and a docstring, its line in the tool's description. The tool's
# arguments are the union of its actions', every one defaulting to null: a call
# is held to its action's arguments (backend/mcp_actions.py: "needs X",
# "doesn't take Y"), then validated against that function's own signature, so
# an action keeps the types, limits and defaults it always had. Plan gating, the
# heavy slots, the data notice and the usage log go by ``tool.action``.

@dataclasses.dataclass(frozen=True)
class _Action:
    fn: Callable
    renames: dict  # tool argument -> the function's parameter, where they differ


def _act(fn: Callable, **renames: str) -> _Action:
    return _Action(fn, renames)


#: Each tool with actions: (the argument choosing one, its table), as
#: backend/mcp_actions.py reads them.
TABLES: dict[str, tuple[str, Table]] = {}
#: Each tool's actions: the functions they call.
ACTIONS: dict[str, dict[str, _Action]] = {}
_VALIDATE = ConfigDict(arbitrary_types_allowed=True)


def _split(annotation) -> tuple[Any, list]:
    """A parameter's type without None, and its Annotated metadata (Field)."""
    meta: list = []
    if get_origin(annotation) is Annotated:
        annotation, *meta = get_args(annotation)
    if get_origin(annotation) in (Union, types.UnionType):
        rest = [a for a in get_args(annotation) if a is not type(None)]
        annotation = rest[0] if len(rest) == 1 else Union[tuple(rest)]
    return annotation, meta


def _merged_type(bases: list) -> Any:
    """One type for an argument that actions type differently: their
    Literals as one Literal, a str with string Literals as str, else a Union
    (each action still checks its own)."""
    flat: list = []
    for b in bases:
        for t in (get_args(b) if get_origin(b) in (Union, types.UnionType) else (b,)):
            if t not in flat:
                flat.append(t)
    literals = [t for t in flat if get_origin(t) is Literal]
    if literals and len(literals) == len(flat):
        return Literal[tuple(dict.fromkeys(v for t in literals for v in get_args(t)))]
    if str in flat and all(t is str or (get_origin(t) is Literal and all(isinstance(v, str) for v in get_args(t)))
                           for t in flat):
        return str
    return flat[0] if len(flat) == 1 else Union[tuple(flat)]


def _description(meta: list) -> Optional[str]:
    return next((m.description for m in reversed(meta) if getattr(m, "description", None)), None)


def _shown_default(value) -> Optional[str]:
    """An optional argument's default as the description shows it."""
    if value is None or value is False or value == "" or value is inspect.Parameter.empty:
        return None
    return json.dumps(value) if isinstance(value, bool) else str(value)


def _validation_message(selector: str, value: str, exc: ValidationError, names: dict) -> str:
    """A refused argument, said plainly: which, and why."""
    parts = []
    for err in exc.errors(include_url=False)[:5]:
        loc = [str(x) for x in err.get("loc") or ()]
        if loc:
            loc[0] = names.get(loc[0], loc[0])
        parts.append(f"{'.'.join(loc) or 'arguments'}: {err.get('msg')}")
    return f"{selector} '{value}': " + "; ".join(parts) + "."


#: (tool, action) -> that action's own arguments: properties, required, $defs, takes (its
#: arguments in a line, with defaults) and does (its whole text). The source of guide(action=...),
#: the REST spec and the CLI.
ACTION_SCHEMAS: dict[tuple[str, str], dict] = {}
#: Actions whose arguments are "one of these" rather than required, said in the tool's line.
ONE_OF = {
    ("analyse", "fit"): "data|dataset_id", ("analyse", "fit_per_demand"): "batches|dataset_id",
    ("analyse", "compare_groups"): "data+group|dataset_id", ("analyse", "fit_joint"): "dataset_id ...",
    ("analyse", "growth_projection"): "model_id|x", ("change", "model_fit_recurrent"): "times|dataset_id",
    ("change", "import_rbd"): "upload_id|content", ("change", "model_fit"): "name, data|dataset_id",
    ("change", "model_save"): "name, distribution ...",
    ("change", "model_fit_alt"): "name, data+stresses|dataset_id",
    ("analyse", "optimal_replacement"): "model_id|params, planned_cost, unplanned_cost",
    ("analyse", "failure_finding_interval"): "model_id|params, target_availability",
    ("analyse", "calendar_replacement"): "model_id|params, shuts, failure_cost",
    ("analyse", "next_replacement"): "model_id|params, age, failure_cost ...",
    ("analyse", "prediction"): "lines|product_id", ("analyse", "schedule"): "rule|plan",
    ("change", "prediction_save"): "name, lines|product_id",
    ("change", "library_add"): "library_id, dataset_id|model_id",
    ("change", "model_fit_degradation"): "name, dataset_id ...", ("change", "import_rcm"): "position_id, upload_id|csv",
    ("change", "optimal_replacement_save"): "name, model_id|params ...",
    ("change", "upload_send_part"): "upload_id ...", ("analyse", "plan_accelerated_test"): "life_params ...",
    # A model and more (each action's own schema says what): one entry, to keep tools/list under its cap.
    **{("analyse", a): "model_id ..." for a in ("reliability_at", "check_life_requirement", "alt_use_level",
                                                "next_failure", "optimal_overhaul")},
    ("change", "fleet_create_alert"): "fleet_id ...", ("change", "fleet_update"): "fleet_id ...",
    # Two diagrams, or a diagram and a target: one "rbd_id ..." line, to keep tools/list under its cap.
    ("analyse", "rbd_compare"): "rbd_id ...", ("analyse", "rbd_allocate_targets"): "rbd_id ...",
}
#: Kept short: tools/list is capped at 8,000 characters (test_mcp_tools.py); it appears on every tool.
ARGS_HELP = "See guide(action='<tool>.<action>')."


def _pointer(tool: str, value: str) -> str:
    return f" Arguments go in args; guide(action='{tool}.{value}') gives each one."


def _arg_schema(fn: Callable, renames: dict | None = None, docs: dict | None = None,
                fixed: tuple = ()) -> dict:
    """A function's arguments as JSON schema (as the SDK would list them),
    ``renames`` (tool argument -> parameter) applied, ``docs`` overriding a
    description, ``fixed`` (e.g. the choosing argument) left out."""
    from mcp.server.mcpserver.utilities.func_metadata import func_metadata

    skip = [p.name for p in inspect.signature(fn).parameters.values()
            if p.annotation is Context or p.name in fixed]
    schema = func_metadata(fn, skip_names=skip).arg_model.model_json_schema(by_alias=True)
    inverse = {param: arg for arg, param in (renames or {}).items()}
    props = {inverse.get(k, k): v for k, v in (schema.get("properties") or {}).items()}
    for arg, text in (docs or {}).items():
        if arg in props:
            props[arg] = {**props[arg], "description": text}
    for v in props.values():
        v.pop("title", None)
    return {"properties": props, "required": [inverse.get(k, k) for k in schema.get("required") or []],
            "$defs": schema.get("$defs") or {}}


def _takes(required: str, optional: str, shown: dict) -> str:
    return ", ".join([*required.split(), *(o + "?" + (f"={shown[o]}" if o in shown else "")
                                           for o in optional.split())])


def _listed_description(name: str, selector: str, intro: str, table: Table, hide: frozenset = frozenset()) -> str:
    """A tool's description: one line, then what each action needs (the rest
    optional; guide(action=...) gives everything). Actions that need the same
    arguments share one entry, ``a/b/c(need)``, which keeps tools/list small."""
    needs: dict[str, list[str]] = {}
    for value, (required, _, _) in table.items():
        if value in hide:
            continue
        need = ONE_OF.get((name, value)) or ", ".join(required.split())
        if need:
            needs.setdefault(need, []).append(value)
    text = " ".join(intro.split())
    if needs:
        # (The args object's own description points at guide(action=...) for the rest.)
        text += " Required: " + "; ".join(f"{'/'.join(values)}({need})" for need, values in needs.items()) + "."
    return text


def _listed_schema(selector: str, values: list, args_help: str | None = ARGS_HELP) -> dict:
    """``args_help`` None: the args object carries no description (the tool's own says where its
    arguments are: the maintenance tool, whose action list is long)."""
    args = {"type": "object", **({"description": args_help} if args_help else {})}
    return {"type": "object", "required": [selector],
            "properties": {selector: {"type": "string", "enum": list(values)}, "args": args}}


def args_tool(name: str, annotations: ToolAnnotations, title: str, selector: str, intro: str, table: Table,
              run_action: Callable[[Context, str, dict], Any], *, call_key: Callable[[dict], str] | None = None,
              scope_of: Callable[[str], str] | None = None, tables: dict | None = None,
              hide: frozenset = frozenset()):
    """Register a tool listed as its actions and an open ``args`` object.
    ``run_action(ctx, value, args)`` checks and runs one call. ``table`` is
    {value: (required, optional, text)}; ACTION_SCHEMAS must hold each
    value's arguments. ``hide``: values left out of the listing (they still
    answer, to whoever may call them)."""
    values = list(table)

    def run(**kwargs):
        ctx, value, args = kwargs["ctx"], kwargs[selector], kwargs.get("args")
        if args is not None and not isinstance(args, dict):
            raise ToolError(f"args must be an object of the {selector}'s arguments." + _pointer(name, value))
        return run_action(ctx, value, dict(args or {}))

    choice_type = Annotated[Literal[tuple(values)], Field(description="What to do.")]  # type: ignore[valid-type]
    params = [inspect.Parameter(selector, inspect.Parameter.KEYWORD_ONLY, annotation=choice_type),
              inspect.Parameter("args", inspect.Parameter.KEYWORD_ONLY, default=None,
                                annotation=Annotated[Optional[dict[str, Any]], Field(description=ARGS_HELP)]),
              inspect.Parameter("ctx", inspect.Parameter.KEYWORD_ONLY, annotation=Context)]
    run.__name__ = run.__qualname__ = name
    run.__doc__ = _listed_description(name, selector, intro, table, hide)
    run.__signature__ = inspect.Signature(params, return_annotation=dict[str, Any])
    run.__annotations__ = {p.name: p.annotation for p in params} | {"return": dict[str, Any]}
    (TABLES if tables is None else tables)[name] = (selector, table)
    LISTED_SCHEMAS[name] = _listed_schema(selector, [v for v in values if v not in hide])
    return _tool(name, annotations, title, call_key=call_key or (lambda kwargs: f"{name}.{kwargs[selector]}"),
                 scope_of=scope_of)(run)


def _action_tool(name: str, annotations: ToolAnnotations, title: str, selector: str, intro: str,
                 actions: dict[str, _Action], docs: Optional[dict[str, str]] = None):
    """Register a core tool with actions, each a plain function with its own
    typed arguments and docstring: the call is held to its action's
    arguments (backend/mcp_actions.py), then validated against the function's
    own signature."""
    docs = docs or {}
    table: Table = {}
    validated: dict[str, Callable] = {}
    for value, act in actions.items():
        inverse = {param: arg for arg, param in act.renames.items()}
        required, optional, shown = [], [], {}
        for p in inspect.signature(act.fn).parameters.values():
            if p.annotation is Context:
                continue
            arg = inverse.get(p.name, p.name)
            if p.default is inspect.Parameter.empty:
                required.append(arg)
            else:
                optional.append(arg)
                d = _shown_default(p.default)
                if d is not None:
                    shown[arg] = d
        doc = act.fn.__doc__ or ""
        table[value] = (" ".join(required), " ".join(optional), doc)
        validated[value] = validate_call(config=_VALIDATE)(act.fn)
        ACTION_SCHEMAS[(name, value)] = {**_arg_schema(act.fn, act.renames, docs),
                                         "takes": _takes(" ".join(required), " ".join(optional), shown),
                                         "does": " ".join(doc.split())}

    def run_action(ctx, value, args):
        act = actions[value]
        try:
            given = check(selector, value, table, args)
        except ValueError as exc:
            raise ToolError(str(exc) + _pointer(name, value)) from None
        try:
            return validated[value](ctx=ctx, **{act.renames.get(k, k): v for k, v in given.items()})
        except ValidationError as exc:
            if exc.title != act.fn.__name__:
                raise  # the action's own work, not its arguments
            raise ToolError(_validation_message(selector, value, exc, {p: a for a, p in act.renames.items()})
                            + _pointer(name, value)) from None

    ACTIONS[name] = dict(actions)
    return args_tool(name, annotations, title, selector, intro, table, run_action)
