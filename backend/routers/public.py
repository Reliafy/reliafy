"""Public share links: manage them (authed) and resolve them (no auth).

The public GET replays the artifact's normal detail handler under a guest
access context — same payload the owner sees, minus identity fields — so
evidence resolution, forecasts, and live statuses all behave identically to
the in-app view without duplicating any of that logic here.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse

from backend.auth import get_current_user
from backend.db import get_session
from backend.request_ip import client_ip as _client_ip
from backend.services import public_links as links_service
from backend.services import rbd_live_models, rbd_network
from backend.services import rbds as rbds_service
from backend.services import report_issues as issues_service
from backend.services.access import AccessCtx, get_access
from backend.method_labels import generic_engine_fields
from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message
from backend.fitting import FitError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@router.post("/public-links")
def create_link(
    collection: str = Body(...),
    artifact_id: str = Body(...),
    label: str | None = Body(default=None),
    expires_in_days: int | None = Body(default=None),
    password: str | None = Body(default=None),
    generate_password: bool = Body(default=False),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Create a new link (an artifact can have several). A generated
    passphrase comes back once, as ``passphrase``; a typed one never does."""
    try:
        link = links_service.create_link(
            session, collection, artifact_id, user, label=label, expires_in_days=expires_in_days,
            password=password, generate_password=generate_password,
        )
    except links_service.PublicLinkError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    return JSONResponse(content=links_service.public(link))


@router.get("/public-links")
def list_links(
    collection: str | None = None,
    artifact_id: str | None = None,
    session=Depends(get_session),
    ctx: AccessCtx = Depends(get_access),
) -> dict:
    """The caller's live links (optionally for one artifact), newest first.
    ``link`` is the newest one, for clients written when there was only one.

    Without ``artifact_id`` (Reports' list of shared links) only links to the
    active workspace's own items are listed: a link follows what it shares,
    so a team workspace never lists the Personal workspace's links."""
    found = links_service.list_links(session, ctx.uid, collection, artifact_id)
    if not artifact_id:
        found = links_service.in_workspace(session, found, ctx.write_owner)
    issues = issues_service.about_links(session, found)
    links = [{**links_service.public(link), **({"issue": issues[link["artifact_id"]]} if link["artifact_id"] in issues else {})}
             for link in found]
    return {"links": links, "link": links[0] if links else None}


@router.patch("/public-links/{token}")
def update_link(
    token: str,
    changes: dict = Body(default={}),
    session=Depends(get_session),
    user: dict = Depends(get_current_user),
) -> JSONResponse:
    """Relabel a link, or set (``password``), rotate (``generate_password``)
    or remove (``remove_password``) its password. Any password change ends
    every earlier unlock."""
    try:
        link = links_service.update_link(
            session, token, user["uid"],
            label=changes.get("label"), set_label="label" in changes,
            password=changes.get("password") or None,
            generate_password=bool(changes.get("generate_password")),
            remove_password=bool(changes.get("remove_password")),
        )
    except links_service.PublicLinkError as exc:
        return JSONResponse(status_code=exc.status, content={"detail": client_message(exc)})
    if link is None:
        return JSONResponse(status_code=404, content={"detail": "Link not found."})
    return JSONResponse(content=links_service.public(link))


@router.delete("/public-links/{token}")
def revoke_link(
    token: str, session=Depends(get_session), user: dict = Depends(get_current_user)
) -> JSONResponse:
    if not links_service.revoke(session, token, user["uid"]):
        return JSONResponse(status_code=404, content={"detail": "Link not found."})
    return JSONResponse(content={"ok": True})


# Detail handlers per collection, replayed under the guest ctx. Imported
# lazily inside the endpoint to avoid circular imports at module load.
def _detail_handler(collection: str):
    from backend.routers import (
        alt, degradation, fault_trees, fleet, maintainability, models, predictions, rbds, recurrent, strategy)

    return {
        "models": models.get_model,
        "datasets": models.get_dataset,
        "degradation_models": degradation.get_model,
        "strategy_analyses": strategy.get_analysis,
        "fleets": fleet.get_fleet,
        "rbds": rbds.get_rbd,
        "recurrent_models": recurrent.get_model,
        # Report sections only (no link of their own yet: not in PUBLIC_COLLECTIONS).
        "alt_models": alt.get_model,
        "fault_trees": fault_trees.get_fault_tree,
        "reliability_predictions": predictions.get_prediction,
        "maintainability_predictions": maintainability.get_prediction,
    }[collection]


# Why a repairable diagram's page has no figures (rbds_service.availability_kept).
AVAILABILITY_NOTES = {
    "none": "The owner hasn't calculated this diagram's availability yet.",
    "changed": "This diagram has changed since its availability was last calculated, so the earlier figures aren't shown.",
}


def _with_production(session, graph: dict, analysis: dict, owners) -> dict:
    """A diagram whose blocks carry capacities, with what it delivers (its Production section): exact and quick,
    so worked out here from the shared graph, over the window of the owner's own result."""
    from backend.services import rbd_capacity

    if not rbd_capacity.has_capacity(graph) or graph.get("safety_function"):
        return analysis
    window = (analysis.get("exact") or {}).get("window") or analysis.get("t_simulation")
    try:
        made = rbd_capacity.production_for_owner(session, graph, owners, t=window)
    except (rbd_capacity.CapacityError, AnalysisError):
        return analysis
    return {**analysis, "production": made} if made else analysis


def _with_rbd_analysis(session, payload: dict, rbd_id: str, owner_id: str, ctx, at: float | None = None) -> dict:
    """Attach the server-side analysis to a public RBD payload.

    The graph is analysed under the grantor's read scope (plus the diagram's
    owner) so nested sub-systems and saved-model references resolve exactly as
    they do in the builder. The graph itself goes out through
    :func:`rbds_service.public_graph`, which drops the saved-artifact ids a
    viewer can't use. Reliability (non-repairable) analysis is recomputed on
    every hit, like the builder's own Calculate button.

    Repairable diagrams are NEVER simulated for an anonymous viewer (the
    Monte-Carlo availability run is a paid, CPU-heavy feature): the owner's
    saved result is served when it matches the graph, otherwise the analysis
    is null with an explanatory ``analysis_note``.
    """
    graph = payload.get("graph") or {}
    note = None
    evaluated_at = None
    try:
        if graph.get("repairable"):
            from backend.maintenance import rbd_tree_plan

            # Tree-linked blocks with their positions' planned work, as the owner calculated it:
            # the chips show the plan used, and the owner's saved result matches (it was keyed on it).
            graph = rbd_tree_plan.for_shared_rbd(session, ctx.uid, owner_id, rbd_id, graph)
            doc = session.rbds.find_one({"_id": rbd_id})
            # Keyed on the referenced saved models' fits too (#92): a result
            # saved before a refit is stale, not served.
            models = rbds_service.model_fingerprints(session, graph, [*ctx.read_owners, owner_id])
            # Over the window the owner ran it over (the default, or one picked in the Calculator).
            # The owner's saved exact figures (#154) ride along, or stand in
            # for a simulation that hasn't been run: read, never computed here.
            analysis, exact = rbds_service.saved_availability(doc, graph, models)
            if analysis is not None:
                analysis = {**analysis, "has_simulation": True,
                            **({"exact": exact["exact"]} if exact else {})}
            elif exact is not None:
                analysis = {**exact, "has_simulation": False, "cached": False, "computed_at": None}
            else:
                note = AVAILABILITY_NOTES.get(rbds_service.availability_kept(doc, graph, models))
            if analysis is not None:
                from backend.services import rbd_policies

                # As in the builder (#265): no proof tests, common cause, A(t)'s saw-tooth.
                analysis = rbd_policies.safety_notes(graph, analysis)
                analysis = _with_production(session, graph, analysis, [*ctx.read_owners, owner_id])
        else:
            # At the time the owner calculated it with, with its band when that was on; none
            # kept, the analysis' own default and the page reads it mid-axis. ``at``: a report
            # section's own time, whatever the diagram's.
            calc = rbds_service.saved_calc(session.rbds.find_one({"_id": rbd_id}))
            owners = [*ctx.read_owners, owner_id]
            if graph.get("network"):  # do its points stay connected: the Calculator tab's own answer
                analysis = {"kind": "network", **rbd_network.analyze_for_owner(
                    session, rbd_live_models.refresh(session, graph, owners), owners, t=at or calc["evaluate_at"])}
            else:
                analysis = rbds_service.analyze_graph(session, graph, owners,
                                                      band=calc["band"], evaluate_at=at or calc["evaluate_at"])
            evaluated_at = at or calc["evaluate_at"]
        error = None
    except AnalysisError as exc:
        analysis, error = None, client_message(exc)
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to analyse public RBD")
        analysis, error = None, "This diagram couldn't be analysed."
    return {
        **payload,
        "graph": rbds_service.public_graph(rbds_service.display_graph(graph)),
        "analysis": generic_engine_fields(analysis),
        "analysis_error": error,
        "analysis_note": note,
        # The time the owner calculated the diagram at (non-repairable), None when not kept.
        "evaluated_at": evaluated_at if analysis is not None else None,
    }


# ---- unauthenticated: opening a link -------------------------------------------

_GONE = "This link doesn't exist, has expired or was revoked."
# The whole body of a protected link's answer before unlock: no name, no
# sharer, not even the kind of artifact.
_PASSWORD_REQUIRED = {"password_required": True}

UNLOCK_HEADER = "X-Share-Unlock"


def _unlock_token(request: Request) -> str | None:
    """The viewer's unlock token: the header (the app) or ``?unlock=`` (a
    plain download link)."""
    return request.headers.get(UNLOCK_HEADER) or request.query_params.get("unlock") or None


def _open_link(session, token: str, request: Request):
    """``(link, None)`` when the viewer may see the link's content, else
    ``(None, response)``: 404 for a missing, expired or revoked link, 401
    ``{password_required: true}`` for a protected one without a valid unlock."""
    link = links_service.resolve(session, token)
    if link is None:
        return None, JSONResponse(status_code=404, content={"detail": _GONE})
    if not links_service.can_view(link, _unlock_token(request)):
        return None, JSONResponse(status_code=401, content=_PASSWORD_REQUIRED,
                                  headers={"Cache-Control": "no-store"})
    return link, None


@router.post("/public/{token}/unlock")
def unlock_public(
    token: str,
    request: Request,
    password: str = Body(default="", embed=True),
    session=Depends(get_session),
) -> JSONResponse:
    """Trade a protected link's password for a short-lived unlock token.

    Attempts are counted per client IP and per link *before* the password is
    checked (so parallel guesses can't race past the limit); past either
    limit the answer is 429 with ``Retry-After``. The check itself is scrypt
    plus a constant-time compare."""
    too_many = JSONResponse(
        status_code=429,
        content={"detail": "Too many attempts. Wait a few minutes, then try again."},
        headers={"Retry-After": str(links_service.retry_after_seconds())},
    )
    if not links_service.consume_attempt(
        session, links_service.ip_key(_client_ip(request)), links_service.IP_ATTEMPTS
    ):
        return too_many
    link = links_service.resolve(session, token)
    if link is None:
        return JSONResponse(status_code=404, content={"detail": _GONE})
    if not links_service.is_protected(link):
        return JSONResponse(status_code=400, content={"detail": "This link doesn't need a password."})
    if not links_service.consume_attempt(session, f"link:{link['_id']}", links_service.LINK_ATTEMPTS):
        return too_many
    if not links_service.check_password(link, password or ""):
        return JSONResponse(status_code=401, content={"detail": "That password isn't right."})
    return JSONResponse(content=links_service.issue_unlock(link), headers={"Cache-Control": "no-store"})


@router.get("/public/{token}/export.py")
def export_public_rbd(token: str, request: Request, session=Depends(get_session)):
    """Unauthenticated "Download as Python" for a publicly linked RBD.

    Same checks as :func:`view_public` (the link resolves and is unlocked if
    protected, the diagram still exists, the grantor can still read it —
    replayed through the RBD detail handler under the guest ctx), and the
    same resolution scope as the public analysis (the grantor's read scope
    plus the diagram's owner). The script carries no saved-artifact ids or
    identities.
    """
    from backend.routers.rbds import python_download

    link, refusal = _open_link(session, token, request)
    if refusal is not None:
        return refusal
    if link["collection"] in _MODEL_EXPORTS:
        return _export_public_model(session, link)
    if link["collection"] != "rbds":
        return JSONResponse(status_code=404, content={"detail": _GONE})
    doc = session.rbds.find_one({"_id": link["artifact_id"]})
    if doc is None or doc.get("owner_id") != link.get("grantor_uid"):
        return JSONResponse(status_code=404, content={"detail": "The shared analysis no longer exists."})
    ctx = links_service.guest_ctx(doc["owner_id"], link["grantor_uid"])
    response = _detail_handler("rbds")(link["artifact_id"], session, ctx)
    if getattr(response, "status_code", 200) != 200:
        return JSONResponse(status_code=404, content={"detail": "The shared analysis is unavailable."})
    payload = json.loads(response.body)
    try:
        # Export exactly what the public page shows: public_graph drops nested
        # sub-system and saved-model ids, so a public download never reveals
        # more than the viewer can see (those blocks become explained
        # placeholders in the script; inline-parameter blocks export in full).
        filename, source = rbds_service.export_python(
            session, payload.get("name") or "",
            rbds_service.public_graph(payload.get("graph") or {}),
            [*ctx.read_owners, doc["owner_id"]],
        )
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export public RBD as Python")
        return JSONResponse(status_code=500, content={"detail": "This diagram couldn't be exported."})
    return python_download(filename, source)


#: Shared models that also download as Python (as their pages do).
_MODEL_EXPORTS = ("models", "recurrent_models", "degradation_models")


def _export_public_model(session, link: dict):
    """Download as Python for a publicly linked model: the same checks as the
    page (the model still exists and the grantor can still read it), then the
    script the model page gives."""
    from backend.routers.rbds import python_download
    from backend.services import degradation as degradation_service
    from backend.services import degradation_export, model_export, recurrent_export
    from backend.services import joint as joint_service
    from backend.services import models as models_service
    from backend.services import recurrent as recurrent_service

    collection, artifact_id = link["collection"], link["artifact_id"]
    raw = session[collection].find_one({"_id": artifact_id})
    if raw is None or raw.get("owner_id") != link.get("grantor_uid"):
        return JSONResponse(status_code=404, content={"detail": "The shared analysis no longer exists."})
    ctx = links_service.guest_ctx(raw["owner_id"], link["grantor_uid"])
    response = _detail_handler(collection)(artifact_id, session, ctx)
    if getattr(response, "status_code", 200) != 200:
        return JSONResponse(status_code=404, content={"detail": "The shared analysis is unavailable."})
    owners = [*ctx.read_owners, raw["owner_id"]]
    try:
        if collection == "models":
            model = models_service.get_model(session, artifact_id)
            if model.kind == joint_service.KIND:
                filename, source = joint_service.export_python(session, model, owners)
            else:
                filename, source = model_export.export_python(session, model)
        elif collection == "recurrent_models":
            filename, source = recurrent_export.export_python(
                session, recurrent_service.get_model(session, artifact_id), owners)
        else:
            filename, source = degradation_export.export_python(
                session, degradation_service.get_model(session, artifact_id), owners)
    except FitError as exc:
        return JSONResponse(status_code=422, content={"detail": client_message(exc)})
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to export a public model as Python")
        return JSONResponse(status_code=500, content={"detail": "This model couldn't be exported."})
    return python_download(filename, source)


@router.get("/public/{token}")
def view_public(token: str, request: Request, session=Depends(get_session)) -> JSONResponse:
    """Unauthenticated read of a publicly linked artifact."""
    link, refusal = _open_link(session, token, request)
    if refusal is not None:
        return refusal

    doc = session[link["collection"]].find_one({"_id": link["artifact_id"]})
    if doc is None or doc.get("owner_id") != link.get("grantor_uid"):
        return JSONResponse(status_code=404, content={"detail": "The shared analysis no longer exists."})

    if link["collection"] == "reports":
        # A report (#30): each section is rendered as its own share page would be.
        from backend.routers import report_view

        report = report_view.build(session, doc, link["grantor_uid"])
        return _shared(session, link, links_service.report_page(report, shared=True))
    if link["collection"] == issues_service.COLLECTION:
        # An issue of a report: the page as it was, by today's rules on what a reader may see.
        return _shared(session, link, issues_service.page_of(doc, shared=True))

    ctx = links_service.guest_ctx(doc["owner_id"], link["grantor_uid"])
    response = _detail_handler(link["collection"])(link["artifact_id"], session, ctx)
    if getattr(response, "status_code", 200) != 200:
        return JSONResponse(status_code=404, content={"detail": "The shared analysis is unavailable."})

    payload = json.loads(response.body)
    if link["collection"] == "rbds":
        payload = _with_rbd_analysis(session, payload, link["artifact_id"], doc["owner_id"], ctx)
    elif link["collection"] == "datasets":
        payload = _with_dataset_rows(session, payload, link["artifact_id"], doc["owner_id"])
    return _shared(session, link, links_service.without_prices(link["collection"], links_service.sanitize(payload)))


#: A shared dataset shows its rows up to this many (scrolling inside the card), and says "first N of M"
#: past it (EDU-J04: the 8-row preview hid most of an exercise's data).
PUBLIC_DATASET_ROWS = 1000


def _with_dataset_rows(session, payload: dict, dataset_id: str, owner_id: str) -> dict:
    """A shared dataset's rows in place of the 8-row preview, life part and readings part alike, each
    with its ``n_rows``; the payload as it was if the rows can't be read."""
    from backend.services import datasets as datasets_service

    dataset = datasets_service.get_dataset(session, dataset_id, owner_id=owner_id)
    if dataset is None:
        return payload
    try:
        life = datasets_service.rows_window(dataset, "life", 0, PUBLIC_DATASET_ROWS)
        out = {**payload, "preview": life["rows"], "preview_columns": life["columns"], "n_rows": life["n_rows"]}
        if dataset.measurements is not None and isinstance(payload.get("measurements"), dict):
            readings = datasets_service.rows_window(dataset, "measurements", 0, PUBLIC_DATASET_ROWS)
            out["measurements"] = {**payload["measurements"], "preview": readings["rows"],
                                   "preview_columns": readings["columns"], "n_rows": readings["n_rows"]}
    except Exception:  # noqa: BLE001 - the preview still stands
        logger.warning("Failed to read a shared dataset's rows", exc_info=True)
        return payload
    return out


def _shared(session, link: dict, payload: dict) -> JSONResponse:
    """The public answer for an unlocked link: its payload and who shared it."""
    grantor = session.users.find_one({"_id": link["grantor_uid"]}) or {}
    # A protected page mustn't linger in a shared cache once it's unlocked.
    headers = {"Cache-Control": "no-store"} if links_service.is_protected(link) else None
    return JSONResponse(content={
        "collection": link["collection"],
        "artifact": payload,
        "shared_by": grantor.get("name") or "a Reliafy user",
        "protected": links_service.is_protected(link),
        # When the link stops opening (CMA-J07: the page now says so), or None for a link that doesn't expire.
        "expires_at": links_service.expires_iso(link),
    }, headers=headers)
