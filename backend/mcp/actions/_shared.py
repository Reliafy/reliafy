"""Shapes and small helpers that several families of actions use: a parameter, Cox options, per-
demand batches, rounding to significant figures, and waiting on a background job.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import time
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

from backend import fitting
from backend.services import rbd_jobs as rbd_jobs_service
from backend.services import rbd_runs as rbd_runs_service


# ---- shared shapes ----------------------------------------------------------

class Param(BaseModel):
    name: str = Field(description="SurPyval parameter name, e.g. alpha, beta, mu, sigma, failure_rate.")
    value: float


class CoxOptions(BaseModel):
    tie_method: Optional[Literal["efron", "breslow", "exact", "kalbfleisch-prentice"]] = Field(
        default=None, description="How tied failure times are handled (default efron).")
    strata_column: Optional[str] = Field(
        default=None, description="A dataset column to stratify on: each of its levels gets its own baseline "
                                  "hazard and no coefficient (site, batch). Not one of the covariates.")
    cluster_column: Optional[str] = Field(
        default=None, description="A dataset column grouping rows that aren't independent (a unit or site id): "
                                  "diagnostics.robust then gives standard errors clustered by it.")


class DemandBatch(BaseModel):
    demands: int = Field(ge=1, description="Demands (trials) in this batch: proof tests, starts, activations.")
    failures: int = Field(ge=0, description="Failures among those demands (0 to demands).")
    label: Optional[str] = Field(default=None, max_length=80,
                                 description="Optional name for the batch, e.g. a site, lot or test campaign.")


_DemandBatches = Annotated[Optional[list[DemandBatch]], Field(
    min_length=1, max_length=fitting.PER_DEMAND_MAX_BATCHES, description=(
        "Per-demand (one-shot) data: one {demands, failures, label?} per batch of demands — several sites, "
        "lots of different sizes or test campaigns are pooled into one failure probability per demand, "
        "with exact bounds."))]
_DemandConfidence = Annotated[float, Field(
    gt=0, lt=1, description="Confidence level of the exact bounds, e.g. 0.95 or 0.9 (default).")]


def _plain_params(results: dict) -> list[dict]:
    return [{"name": p.get("name"), "value": p.get("value")} for p in (results.get("params") or [])]


def _await_job(db, job_id: str, wait_s: float) -> Optional[dict]:
    """Poll a queued job's record until it finishes or ``wait_s`` passes."""
    deadline = time.monotonic() + max(float(wait_s), 0.0)
    delay = 0.5
    while True:
        job = rbd_jobs_service.get(db, job_id)
        if job is None or job.get("status") in rbd_jobs_service.FINISHED:
            return job
        left = deadline - time.monotonic()
        if left <= 0:
            return job
        time.sleep(min(delay, left))
        delay = min(delay * 1.5, 2.0)


def _job_pending(db, job: dict) -> dict:
    # The runtime quote and roughly when it starts (#286), for availability jobs.
    eta = rbd_runs_service.progress(db, job) if job.get("kind") == rbd_jobs_service.KIND_AVAILABILITY else {}
    return {
        "job_id": job["_id"],
        "status": job.get("status"),
        "queue_position": rbd_jobs_service.queue_position(db, job),
        **({"estimate": eta["quote"]["text"]} if eta.get("quote") else {}),
        **({"starts_in": eta["wait_text"]} if eta.get("wait_text") else {}),
        "note": "The simulation is queued or running on Reliafy's calculation service. Call get kind job with "
                "this job_id in a few seconds for the result.",
    }


def _sig(x: Optional[float]) -> Optional[float]:
    return None if x is None else float(f"{x:.4g}")
