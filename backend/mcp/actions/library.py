"""The reliability data library and users' own libraries, and search across everything.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.library import service as library_service
from backend.library import entries as lib_entries
from backend.library import user as user_library
from backend.services import datasets as datasets_service

from backend.mcp.context import _db, _reader, _url
from backend.mcp.plans import _cap

from backend.mcp import auth as _auth


# ---- The reliability data library (backend/library) ----------------------------------------


def library_search(
    ctx: Context,
    query: Annotated[Optional[str], Field(description="Words to look for, e.g. 'motor-driven pump fails to "
                                                      "start'; leave out to browse.")] = None,
    source: Annotated[Optional[str], Field(description="A source id (list kind library_sources).")] = None,
    equipment_type: Annotated[Optional[str], Field(description="e.g. pump, valve (list kind library_sources lists "
                                                               "them).")] = None,
    kind: Annotated[Optional[Literal["rate", "per_demand", "life", "covariate_model"]], Field(
        description="rate (per hour), per_demand (probability per demand), life (e.g. Weibull) or covariate_model "
                    "(NSWC-11 mechanical parts: a base rate × condition factors).")] = None,
    page: Annotated[int, Field(ge=1)] = 1,
    page_size: Annotated[int, Field(ge=1, le=library_service.MAX_PAGE_SIZE)] = library_service.DEFAULT_PAGE_SIZE,
    components: Annotated[Optional[bool], Field(description=(
        "True: components instead of records (NRC/INL: an equipment type in one pooling group, e.g. motor-driven "
        "pump, normally standby, with its failure modes together; get kind library_record with a component id "
        "gives its modes and how they combine)."))] = None,
) -> dict[str, Any]:
    """Rates, per-demand probabilities and life models by component and failure mode: the published sources and the
    user's own libraries (list kind libraries) together."""
    if components:
        return library_service.components(source, query)
    return library_service.search(query, source=source, equipment_type=equipment_type, kind=kind, page=page,
                                  page_size=page_size, mine=_my_libraries(ctx))


def library_get(
    ctx: Context, record_id: Annotated[str, Field(description=(
        "A record id, or a component id (list kind library with components true)."))],
    covariates: Annotated[Optional[dict[str, Any]], Field(description=(
        "The record's covariates by key (the answer's covariates lists them: units, defaults, limits, choices): a "
        "pipe's length_ft, clock and running_hours_per_year, demands_per_year, a handbook part's environment and "
        "quality, an NSWC-11 model's conditions and cycles_per_hour; a component's demands, running_hours and "
        "calendar_hours over a period. The answer adds evaluation: the rate (or the chance of failing over the "
        "period), or what's missing. Missing ones take their default; never guess one with none: ask the user."))]
    = None,
    environment: Annotated[Optional[str], Field(
        description="The old name of covariates.environment (a handbook part's, e.g. GF).")] = None,
    conditions: Annotated[Optional[dict[str, Any]], Field(description="The old name of covariates.")] = None,
) -> dict[str, Any]:
    """One record (or component) in full: citation, licence, its covariates, the block model to use (a user library's
    record: its library and the model it was taken from)."""
    mine = _my_libraries(ctx)
    given = covariates if covariates is not None else conditions
    try:
        if library_service.components_is(record_id):
            out = library_service.component_detail(record_id)
            return {**out, "evaluation": library_service.evaluate(record_id, given)} if given is not None else out
        if given is not None:
            given = {**({"environment": environment} if environment else {}), **given}
            out = library_service.detail(record_id, mine=mine)
            return {**out, "evaluation": library_service.evaluate(record_id, given, mine=mine)}
        link = None
        if mine and record_id.split(":", 1)[0] in mine["sources"]:
            link = user_library.model_link(_db(), library_service.get(record_id, mine), _auth._owners(_auth._caller(ctx)["uid"]))
        return library_service.detail(record_id, environment=environment, mine=mine, model_link=link)
    except library_service.LibraryNotFound as exc:
        raise ToolError(str(exc)) from None
    except ValueError as exc:
        raise ToolError(str(exc)) from None


def library_sources(ctx: Context) -> dict[str, Any]:
    """The sources, their licences and contents; the user's own libraries first."""
    return library_service.sources(_my_libraries(ctx))


def _my_libraries(ctx: Context) -> Optional[dict]:
    """The caller's own libraries, merged into the library reads (None when signed out)."""
    try:
        user = _auth._caller(ctx)
    except ToolError:
        return None
    return user_library.mine(_db(), _auth._owners(user["uid"]))


# ---- Libraries: shareable collections of dataset and model snapshots (backend/library/entries.py) ----

_LibraryId = Annotated[str, Field(max_length=64, description="A library id (list kind libraries).")]
_EntryId = Annotated[str, Field(max_length=120, description="An entry's id (get kind library).")]
_LibraryName = Annotated[str, Field(min_length=1, max_length=user_library.MAX_NAME, description="The library's name.")]
_LibraryDescription = Annotated[Optional[str], Field(max_length=user_library.MAX_DESCRIPTION,
                                                     description="One line on what it holds.")]
_LibraryNotes = Annotated[Optional[str], Field(max_length=user_library.MAX_NOTES,
                                               description="Notes shown with the library.")]
_LibrarySource = Annotated[Optional[str], Field(max_length=lib_entries.MAX_SOURCE,
                                                description="Where the data comes from (who published it).")]
_LibraryCitation = Annotated[Optional[str], Field(max_length=lib_entries.MAX_CITATION,
                                                  description="How to cite it.")]


def _library_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except user_library.LibraryError as exc:
        raise ToolError(str(exc)) from None
    except user_library.LibraryNotFound:
        raise ToolError("Not found: get kind library lists a library's entries; list kind libraries the "
                        "libraries.") from None


def _with_urls(out: dict) -> dict:
    """A library (or card) with its address in full."""
    return {**out, "url": _url(out["url"])} if out.get("url") else out


def _library_out(db, uid: str, lib: dict) -> dict:
    principals = _auth._owners(uid)
    rel = lib_entries.relation(lib, uid, principals)
    return _with_urls(lib_entries.library_out(db, lib, rel, lib.get("owner_id") == uid, principals))


def _visible_library(db, uid: str, library_id: str) -> dict:
    lib = lib_entries.get_visible(db, library_id, _auth._owners(uid))
    if lib is None:
        raise ToolError("Library not found: list kind libraries gives the ones you can see.")
    return lib


def _own_library(db, uid: str, library_id: str) -> dict:
    lib = _visible_library(db, uid, library_id)
    if lib.get("owner_id") != uid:
        raise ToolError("Only the library's owner can change it: change library_use copies an entry instead.")
    return lib


def list_libraries(ctx: Context, scope: Annotated[Optional[Literal["yours", "shared", "public"]], Field(
        description="Only these (default: every library you can see, the built-in handbooks last).")] = None
                   ) -> dict[str, Any]:
    """The libraries the user can see: theirs, those shared with their workspace, and public ones (other people's
    and the built-in handbooks), each with what it holds (datasets, models), visibility and licence."""
    user, db = _auth._caller(ctx), _db()
    rows = lib_entries.list_cards(db, _auth._owners(user["uid"]), user["uid"], lambda owner: owner == user["uid"])
    rows = [r for r in rows if scope is None or r["relation"] == scope]
    return {"libraries": [_with_urls(r) for r in rows], "workspace_id": user["uid"]}


def search_everything(
    ctx: Context,
    q: Annotated[str, Field(min_length=1, max_length=200, description=(
        "Words to look for: a name, tag, serial or part number; small typos are tolerated."))],
    kinds: Annotated[Optional[list[str]], Field(max_length=20, description=(
        "Only these kinds (default every one): asset, position, location, item, failure_report, part, product, work_order, "
        "package (Reliafy Maintenance users), dataset, model, rbd, fault_tree, analysis, report, library, "
        "library_record."))] = None,
    limit: Annotated[int, Field(ge=1, le=20, description="The most results of each kind.")] = 5,
) -> dict[str, Any]:
    """Everything the user can open whose name matches q, grouped by kind, best match first (exact, then
    starts with, then whole words, then inside, then a near spelling); each with its id, a context line and
    its url in the app."""
    from backend.maintenance.access import allowed
    from backend.services import global_search

    user, db = _auth._caller(ctx), _db()
    reader = _reader(user)
    make, orders = None, False
    if allowed(user):
        from backend.maintenance.service import Maintenance, work_management_on
        from backend.maintenance.runtime import get_store

        def make():
            return Maintenance(get_store(), reader.write_owner, reader.uid)
        orders = work_management_on()
    try:
        out = global_search.search(db, reader, q, kinds, limit, make, orders)
    except ValueError as err:
        raise ToolError(str(err)) from None
    for g in out["groups"]:
        g["results"] = [{**{k: v for k, v in r.items() if k not in ("tier", "path")}, "url": _url(r["path"])}
                        for r in g["results"]]
    return {"q": out["q"], "groups": out["groups"]}


def get_library(ctx: Context, library_id: _LibraryId, entry_id: Annotated[Optional[str], Field(
        max_length=120, description="One entry in full (a dataset's first rows and reading, a model's "
                                    "parameters).")] = None) -> dict[str, Any]:
    """A library with its entries: datasets (rows, reading summary) and models (kind, distribution, headline
    B10 with its 90% lower bound, the dataset it was fitted on when that is in the library, or where it came
    from). A built-in handbook's records: list kind library with its id as source."""
    user, db = _auth._caller(ctx), _db()
    built = lib_entries.builtin_out(library_id)
    if built is not None:
        if entry_id:
            raise ToolError("A built-in handbook's records: get kind library_record.")
        return _with_urls(built)
    lib = _visible_library(db, user["uid"], library_id)
    if entry_id:
        return _library_call(lib_entries.entry_detail, db, lib, entry_id, lib.get("owner_id") == user["uid"],
                             _auth._owners(user["uid"]))
    return _library_out(db, user["uid"], lib)


def create_library(ctx: Context, name: _LibraryName, description: _LibraryDescription = None,
                   notes: _LibraryNotes = None, source: _LibrarySource = None,
                   citation: _LibraryCitation = None) -> dict[str, Any]:
    """A new, private, empty library (Pro); change library_add fills it."""
    user, db = _auth._caller(ctx), _db()
    lib = _library_call(lib_entries.create, db, user["uid"], name, description or "", notes or "", source or "",
                        citation or "")
    return {"saved": True, "library_id": lib["_id"], **_library_out(db, user["uid"], lib)}


def update_library(ctx: Context, library_id: _LibraryId, name: Annotated[Optional[str], Field(
        min_length=1, max_length=user_library.MAX_NAME, description="A new name.")] = None,
                   description: _LibraryDescription = None, notes: _LibraryNotes = None,
                   source: _LibrarySource = None, citation: _LibraryCitation = None,
                   visibility: Annotated[Optional[Literal["private", "workspaces", "public"]], Field(description=(
                       "private (your workspace), workspaces (also the workspaces given, read-only) or public "
                       "(anyone; needs licence, citation or source, and rights_confirmed)."))] = None,
                   workspaces: Annotated[Optional[list[str]], Field(description=(
                       "Workspace IDs to share with (each workspace's owner sees its ID in Libraries)."))] = None,
                   licence: Annotated[Optional[Literal["public-domain", "cc0", "cc-by-4.0", "own-cc-by-4.0"]], Field(
                       description="For public: own-cc-by-4.0 is the user's own data under CC BY 4.0.")] = None,
                   rights_confirmed: Annotated[Optional[bool], Field(description=(
                       "For public: the user says they have the right to publish it. Ask them; never assume."))] = None,
                   ) -> dict[str, Any]:
    """Rename one of the user's libraries, change its description, notes, source or citation, or who sees it."""
    user, db = _auth._caller(ctx), _db()
    lib = _own_library(db, user["uid"], library_id)
    if any(v is not None for v in (name, description, notes)) or (visibility is None and (source or citation)):
        lib = _library_call(lib_entries.update, db, lib, name=name, description=description, notes=notes,
                            source=source if visibility is None else None,
                            citation=citation if visibility is None else None)
    if visibility is not None:
        lib = _library_call(lib_entries.set_visibility, db, lib, visibility, workspaces=workspaces, licence=licence,
                            source=source, citation=citation, rights_confirmed=rights_confirmed)
    elif workspaces is not None or licence is not None:
        raise ToolError("Give visibility with workspaces or licence.")
    return {"saved": True, "library_id": lib["_id"], **_library_out(db, user["uid"], lib)}


def delete_library(ctx: Context, library_id: _LibraryId) -> dict[str, Any]:
    """Permanently delete one of the user's libraries and its entries (the datasets and models they were taken from
    stay). Only on the user's explicit request, confirmed by name."""
    user, db = _auth._caller(ctx), _db()
    lib = _own_library(db, user["uid"], library_id)
    return {"deleted": True, "library_id": library_id, "entries_removed": lib_entries.delete(db, lib)}


def library_add(
    ctx: Context, library_id: _LibraryId,
    dataset_id: Annotated[Optional[str], Field(max_length=64, description="A saved dataset to add.")] = None,
    model_id: Annotated[Optional[str], Field(max_length=64, description=(
        "A saved model to add: fitted, from parameters, from a handbook or a Bayesian update; its data "
        "isn't needed."))] = None,
    model_collection: Annotated[Literal["models", "recurrent_models", "alt_models"], Field(description=(
        "The model's kind: models (non-repairable), recurrent_models (repairable), alt_models."))] = "models",
    source: Annotated[Optional[str], Field(max_length=lib_entries.MAX_CITATION, description=(
        "The entry's own published source or citation, if it has one."))] = None,
    label: Annotated[Optional[str], Field(max_length=user_library.MAX_LABEL,
                                          description="The entry's name (default: the model's).")] = None,
    equipment_type: Annotated[Optional[str], Field(description="A life model's equipment type, e.g. pump (list kind "
                                                               "library_sources lists them).")] = None,
    failure_mode: Annotated[Optional[str], Field(max_length=user_library.MAX_LABEL,
                                                 description="A life model's failure mode, in words.")] = None,
) -> dict[str, Any]:
    """Add a snapshot of a dataset (its rows and reading) or a saved model to one of the user's libraries. Later
    edits in the workspace don't change it; nothing is ever added unasked."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    lib = _own_library(db, uid, library_id)
    if bool(dataset_id) == bool(model_id):
        raise ToolError("Give dataset_id or model_id (one of them).")
    if dataset_id:
        ds = datasets_service.get_dataset(db, dataset_id, uid)
        if ds is None:
            raise ToolError("Dataset not found: list kind datasets gives the user's own.")
        doc = _library_call(lib_entries.add_dataset, db, lib, ds, _auth._owners(uid), frozenset(), source or "")
    else:
        mdoc = db[model_collection].find_one({"_id": model_id, "owner_id": {"$in": _auth._owners(uid)}})
        if mdoc is None:
            raise ToolError("Model not found: list kind models gives the user's own.")
        doc = _library_call(lib_entries.add_model, db, lib, model_collection, mdoc, _auth._owners(uid), source or "",
                            label=label, equipment_type=equipment_type or "other", failure_mode=failure_mode or "")
    out = _library_out(db, uid, lib)
    entry = next((e for e in out["entries"] if e["id"] == doc["_id"]), None)
    return {"saved": True, "library_id": library_id, "entry_id": doc["_id"], "entry": entry}


def library_remove(ctx: Context, library_id: _LibraryId, entry_id: _EntryId) -> dict[str, Any]:
    """Take an entry out of one of the user's libraries (what it was taken from stays)."""
    user, db = _auth._caller(ctx), _db()
    lib = _own_library(db, user["uid"], library_id)
    _library_call(lib_entries.remove, db, lib, entry_id)
    return {"removed": True, "library_id": library_id, "entry_id": entry_id}


def library_use(ctx: Context, library_id: _LibraryId, entry_id: _EntryId,
                name: Annotated[Optional[str], Field(max_length=user_library.MAX_NAME,
                                                     description="The copy's name (default: the entry's).")] = None,
                with_dataset: Annotated[bool, Field(description=(
                    "A model entry: also copy the dataset it was fitted on, when that is in the library."))] = False,
                ) -> dict[str, Any]:
    """Copy a library entry into the user's workspace as their own dataset or model (counts as that saved item);
    the copy records the library, entry and version it came from."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    lib = _visible_library(db, uid, library_id)
    doc = _library_call(lib_entries.entry_doc, db, lib, entry_id)
    for kind, n in lib_entries.what_use_makes(db, lib, doc, with_dataset).items():
        if n:
            _cap(db, user, kind, "saved datasets" if kind == "datasets" else "saved models")
    out = _library_call(lib_entries.use, db, lib, entry_id, uid, name, with_dataset)
    return {"saved": True, **{k: (_with_urls(v) if v else None) for k, v in out.items()}}
