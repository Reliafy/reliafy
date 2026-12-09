"""Deleting models, datasets and RBDs, and what stops a delete.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.services import alt as alt_service
from backend.services import datasets as datasets_service
from backend.services import fleet as fleet_service
from backend.services import models as models_service
from backend.services import rbds as rbds_service
from backend.services import recurrent as recurrent_service
from backend.services import samples as samples_service

from backend.mcp.context import _db, _url

from backend.mcp.actions.rbd_shapes import _get_rbd
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Deleting
# ---------------------------------------------------------------------------
# Owner-only and never a shared sample (the app only hides those per user).
# Each reuses the app's delete service and its dependency rule, so the MCP
# can't delete anything the app wouldn't; where the app allows a deletion that
# leaves other artifacts pointing at nothing, the response names them.

def _sample_refusal(kind: str, name: str) -> ToolError:
    return ToolError(f"“{name}” is a shared sample {kind}, not yours — it can't be deleted. (In the app you can "
                     "hide samples from your lists.)")


def _rbds_referencing(db, uid: str, predicate) -> list[dict]:
    return [{"id": r.id, "name": r.name} for r in rbds_service.list_rbds(db, uid)
            if any(predicate(n.get("data") or {}) for n in (r.graph or {}).get("nodes") or [])]


def delete_model(
    ctx: Context,
    model_id: Annotated[str, Field(description="One of the user's own model ids (list kind models) — life, recurrent, "
                                               "ALT (change model_fit_alt) or degradation.")],
) -> dict[str, Any]:
    """Permanently delete one of the user's own models (life, recurrent, ALT or degradation).
    Never a sample, nor a model a fleet runs on (named in the refusal). Lists the diagrams that used it. Only on
    the user's explicit request, confirmed by name."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    m = models_service.get_model(db, model_id, _auth._owners(uid))
    if m is not None:
        if samples_service.is_sample(m.owner_id):
            raise _sample_refusal("model", m.name)
        # Stricter than the app: an agent mustn't leave a fleet forecast
        # running on nothing, so a model a fleet uses is refused outright.
        fleets = [f for f in fleet_service.list_fleets(db, uid)
                  if fleet_service.MODEL_COLLECTIONS[f.model_kind] == "models" and f.model_id == m.id]
        if fleets:
            names = ", ".join(f"\u201c{f.name}\u201d ({_url(f'/forecasts/{f.id}')})" for f in fleets)
            raise ToolError(
                f"Model \u201c{m.name}\u201d can't be deleted: {len(fleets)} fleet forecast"
                f"{'s' if len(fleets) != 1 else ''} run{'' if len(fleets) != 1 else 's'} on it ({names}). "
                "Relink or delete those fleets in the app first, then delete the model.")
        affected = {
            "rbds": _rbds_referencing(db, uid, lambda d: isinstance(d.get("model"), dict)
                                      and (d["model"].get("modelId") or d["model"].get("model_id")) == m.id),
        }
        models_service.delete_model(db, m.id, uid)
        kind = "life"
    else:
        doc = recurrent_service.get_model(db, model_id, _auth._owners(uid))
        if doc is None:
            # #265: ALT and degradation models too.
            return _delete_alt_or_degradation_model(db, uid, model_id)
        if samples_service.is_sample(doc.owner_id):
            raise _sample_refusal("model", doc.name)
        fleets = [f for f in fleet_service.list_fleets(db, uid)
                  if f.model_kind == "recurrent" and f.model_id == doc.id]
        if fleets:
            names = ", ".join(f"\u201c{f.name}\u201d ({_url(f'/forecasts/{f.id}')})" for f in fleets)
            raise ToolError(
                f"Model \u201c{doc.name}\u201d can't be deleted: {len(fleets)} fleet forecast"
                f"{'s' if len(fleets) != 1 else ''} run{'' if len(fleets) != 1 else 's'} on it ({names}). "
                "Relink or delete those fleets in the app first, then delete the model.")
        m, affected, kind = doc, {"rbds": []}, "recurrent"
        recurrent_service.delete_model(db, doc.id, uid)
    out = {"deleted": True, "model_id": m.id, "name": m.name, "kind": kind}
    affected = {k: v for k, v in affected.items() if v}
    if affected:
        out["affected"] = affected
        out["note"] = ("These referenced the deleted model. RBD blocks keep the parameters copied onto them, "
                       "but no longer track the model — and proportional-hazards or non-parametric blocks, "
                       "which re-read it, stop working.")
    return out


def _fleet_refusal(name: str, fleets: list) -> ToolError:
    names = ", ".join(f"“{f.name}” ({_url(f'/forecasts/{f.id}')})" for f in fleets)
    return ToolError(
        f"Model “{name}” can't be deleted: {len(fleets)} fleet forecast"
        f"{'s' if len(fleets) != 1 else ''} run{'' if len(fleets) != 1 else 's'} on it ({names}). "
        "Relink or delete those fleets in the app first, then delete the model.")


def _delete_alt_or_degradation_model(db, uid: str, model_id: str) -> dict[str, Any]:
    """change model_delete for an ALT or a degradation model (#265), with the same
    rules as the others: owner only, never a sample, and an ALT model a fleet
    forecast runs on (#234) is refused with those fleets named."""
    from backend.services import degradation as degradation_service

    doc = alt_service.get_model(db, model_id, _auth._owners(uid))
    if doc is not None:
        if samples_service.is_sample(doc.owner_id):
            raise _sample_refusal("model", doc.name)
        fleets = [f for f in fleet_service.list_fleets(db, uid) if f.model_kind == "alt" and f.model_id == doc.id]
        if fleets:
            raise _fleet_refusal(doc.name, fleets)
        try:
            alt_service.delete_model(db, doc.id, uid)
        except alt_service.ModelNotFound:
            raise ToolError("Model not found.") from None
        return {"deleted": True, "model_id": doc.id, "name": doc.name, "kind": "alt"}
    doc = degradation_service.get_model(db, model_id, _auth._owners(uid))
    if doc is None:
        raise ToolError("Model not found.")
    if samples_service.is_sample(doc.owner_id):
        raise _sample_refusal("model", doc.name)
    items = db.tracked_items.count_documents({"model_id": doc.id, "owner_id": uid})
    tracked = [{"id": f["_id"], "name": f.get("name", "")}
               for f in db.tracked_fleets.find({"model_id": doc.id, "owner_id": uid})]
    try:
        degradation_service.delete_model(db, doc.id, uid)  # its tracked items go with it, as in the app
    except degradation_service.ModelNotFound:
        raise ToolError("Model not found.") from None
    out: dict[str, Any] = {"deleted": True, "model_id": doc.id, "name": doc.name, "kind": "degradation"}
    if items or tracked:
        out["affected"] = {k: v for k, v in (("tracked_items_deleted", items), ("tracked_fleets", tracked)) if v}
        out["note"] = ("The model's tracked items were deleted with it, as in the app; tracked fleets that "
                       "monitored them are left empty.")
    return out


def delete_dataset(
    ctx: Context,
    dataset_id: Annotated[str, Field(description="One of the user's own dataset ids (list kind datasets).")],
) -> dict[str, Any]:
    """Permanently delete one of the user's own datasets. Not a sample, nor one models were
    fitted to (the refusal names them). Only on the user's explicit request, confirmed by name."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    ds = datasets_service.get_dataset(db, dataset_id, _auth._owners(uid))
    if ds is None:
        raise ToolError("Dataset not found.")
    if samples_service.is_sample(ds.owner_id):
        raise _sample_refusal("dataset", ds.name)
    # Every model kind that refits from its dataset (#265: ALT, recurrent and
    # degradation models too).
    models = datasets_service.dependents_for_dataset(db, ds.id, _auth._owners(uid))
    if models:
        raise ToolError(f"{datasets_service.dependents_message(models)} Delete those models first "
                        "(change model_delete), or keep the dataset.")
    if not datasets_service.delete_dataset(db, ds.id, uid):
        raise ToolError("Dataset not found.")
    return {"deleted": True, "dataset_id": ds.id, "name": ds.name}


def delete_rbd(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="One of the user's own RBD ids (list kind rbds).")],
) -> dict[str, Any]:
    """Permanently delete one of the user's own diagrams (with any saved result). Lists diagrams
    that embed it as a sub-system. Only on the user's explicit request, confirmed by name."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _get_rbd(db, uid, rbd_id)
    if samples_service.is_sample(rbd.owner_id):
        raise _sample_refusal("RBD", rbd.name)
    embedding = [r for r in _rbds_referencing(db, uid, lambda d: isinstance(d.get("rbd"), dict)
                                               and d["rbd"].get("id") == rbd.id) if r["id"] != rbd.id]
    rbds_service.delete_rbd(db, rbd.id, uid)
    out = {"deleted": True, "rbd_id": rbd.id, "name": rbd.name}
    if embedding:
        out["affected"] = {"rbds": embedding}
        out["note"] = "These diagrams embedded it as a sub-system and can no longer be analysed as they are."
    return out
