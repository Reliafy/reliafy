"""Document models for saved datasets, models, and RBDs (stored in MongoDB).

A *Dataset* is an immutable, content-addressed copy of an uploaded CSV (the raw
bytes are stored inline). A *Model* is a saved fit: a small recipe (which
dataset + how to fit it) plus a cached copy of the computed results so a reopen
is instant. ``owner_id`` is present but unused in Phase 1 (single-user); it lets
us add auth later without changing the core shape.

These are plain pydantic models — the persistence layer (:mod:`backend.db`)
maps them to/from MongoDB documents, using ``id`` as the document ``_id``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator
from backend.optional import noted
from backend.clock import utc_now as _now


class DatasetPart(BaseModel):
    """A dataset's second table, its measurements: readings taken on the
    units of the life data at ages (unit id, age, value, …), stored exactly
    as the first table is (raw CSV bytes, content-addressed). See
    docs/datasets.md."""

    checksum: str = ""
    n_rows: int = 0
    columns: list = Field(default_factory=list)
    data: bytes = b""


class Dataset(BaseModel):
    """One dataset: its table (``data``: the life data, or the readings when
    that is all it holds) and, optionally, its measurements (``measurements``:
    readings on the same units, at ages since new). A dataset stands alone;
    the two parts are linked by unit id inside the one document."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    checksum: str = ""  # sha256 of the file (content-addressed)
    n_rows: int = 0
    columns: list = Field(default_factory=list)
    data: bytes = b""  # raw CSV bytes (excluded from API responses)
    notes: Optional[str] = None  # free-text annotation (set over MCP: change dataset_update)
    measurements: Optional[DatasetPart] = None
    # How the columns are read for modelling (x, c, n, … and the covariates
    # Z), kept from upload: backend/services/dataset_reading.py. None for a
    # dataset saved before readings: one is derived on read, never written.
    reading: Optional[dict] = None
    # Where a copy came from: {library_id, library_name, entry_id, version} (backend/library/entries.py).
    from_library: Optional[dict] = None


class _DatedFigures(BaseModel):
    """A saved model that says when its figures last changed (its shared page shows it): when it was saved,
    then each refit or change of its parameters. A new name or a note moves ``updated_at`` only."""

    # None for a model saved before this was recorded: its page gives the date it was saved instead.
    figures_changed_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _figures_from_new(self):
        """A model being made now takes its own ``created_at``. One read from the database always carries
        its ``created_at``, so it's left as stored."""
        if self.figures_changed_at is None and "created_at" not in self.model_fields_set:
            self.figures_changed_at = self.created_at
        return self


class Model(_DatedFigures):
    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    dataset_id: str = ""
    from_library: Optional[dict] = None  # where a copy came from (backend/library/entries.py)

    kind: str = "distribution"  # 'distribution' | 'regression'
    distribution_id: str = ""
    spec: dict = Field(default_factory=dict)
    results: dict = Field(default_factory=dict)
    # Serialised live model (surpyval to_dict + grid/fields) so the calculator /
    # confidence bounds rehydrate it directly instead of re-fitting on demand.
    # None for older docs or per-demand models — those fall back to refit.
    serialized: Optional[dict] = None

    surpyval_version: Optional[str] = None
    status: str = "ready"  # 'ready' | 'error'
    error: Optional[str] = None

    @field_validator("results")
    @classmethod
    def _positive_intervals(cls, results: dict) -> dict:
        """A fit saved before #265 holds symmetric parameter intervals, which
        can go below zero for a positive parameter: every read of a saved
        model (the app, get kind model, share pages) serves them on the log scale,
        as a new fit gives them. Its time unit is shown in the one canonical
        spelling ("hours" → "Hours"). The stored document is left as it is."""
        from backend.param_intervals import corrected_results

        try:
            results = corrected_results(results)
        except Exception:  # noqa: BLE001 - never fail a read over the intervals
            noted("schema._positive_intervals")
            pass
        return _canonical_unit(results)


def _canonical_unit(results):
    """Saved results with their time unit in its one spelling (#265)."""
    from backend.units import canonical_results_unit

    return canonical_results_unit(results)


class Rbd(BaseModel):
    """A saved reliability block diagram (the React Flow graph: nodes+edges)."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    # Who last changed the diagram itself, when the last save (at ``saved_at``) only kept what was
    # typed on its Design or Targets tab: {at, by, saved_at} (services/rbds.py, last_edited).
    edited: Optional[dict] = None
    graph: dict = Field(default_factory=dict)


class DegradationModelDoc(_DatedFigures):
    """A saved degradation model: the fit recipe (dataset + column mapping +
    threshold + path form) plus cached results. Like ``Model``, the live
    SurPyval object can't be pickled, so predictions re-fit on demand."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    dataset_id: str = ""
    spec: dict = Field(default_factory=dict)
    results: dict = Field(default_factory=dict)
    serialized: Optional[dict] = None  # persisted fit; rehydrated w/o refit
    surpyval_version: Optional[str] = None
    status: str = "ready"
    error: Optional[str] = None

    @field_validator("results")
    @classmethod
    def _results_unit(cls, results: dict) -> dict:
        return _canonical_unit(results)  # #265: "hours" is shown "Hours"


class RecurrentModelDoc(_DatedFigures):
    """A saved recurrent-event (repairable-system) model: the fit recipe
    (dataset + column mapping + model form) plus cached results. Like the other
    fits, the live SurPyval object can't be pickled, so it re-fits on demand."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    dataset_id: str = ""
    from_library: Optional[dict] = None  # where a copy came from (backend/library/entries.py)
    spec: dict = Field(default_factory=dict)
    results: dict = Field(default_factory=dict)
    serialized: Optional[dict] = None  # persisted fit; rehydrated w/o refit
    surpyval_version: Optional[str] = None
    status: str = "ready"
    error: Optional[str] = None

    @field_validator("results")
    @classmethod
    def _results_unit(cls, results: dict) -> dict:
        return _canonical_unit(results)  # #265: "hours" is shown "Hours"


class AltModelDoc(BaseModel):
    """A saved Accelerated Life Testing model: the fit recipe (dataset + time /
    stress column mapping + distribution + life-stress relationship) plus cached
    results. The live SurPyval object is serialised for rehydration without a
    re-fit; ``spec`` holds the mapping, stress columns/labels, and model ids."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    dataset_id: str = ""
    from_library: Optional[dict] = None  # where a copy came from (backend/library/entries.py)
    spec: dict = Field(default_factory=dict)
    results: dict = Field(default_factory=dict)
    serialized: Optional[dict] = None  # persisted fit; rehydrated w/o refit
    surpyval_version: Optional[str] = None
    status: str = "ready"
    error: Optional[str] = None

    @field_validator("results")
    @classmethod
    def _results_unit(cls, results: dict) -> dict:
        """Every read serves the intervals at 90% two-sided, a fit saved before
        the rule included (``backend.alt.at_level``); the stored document is
        left as it is. The unit in its one spelling (#265)."""
        try:
            from backend.alt import positive_coefficient_intervals

            results = positive_coefficient_intervals(results)
        except Exception:  # noqa: BLE001 - never fail a read over the intervals
            noted("schema._results_unit")
            pass
        return _canonical_unit(results)


class AgentSessionDoc(BaseModel):
    """A saved Reliability Agent conversation. The transcript itself lives on the
    Managed Agents platform (keyed by ``id`` = the platform session id); this row
    just links the session to its owner so the user can list, reopen, and resume
    their past runs."""

    id: str  # the platform session id (sesn_…)
    owner_id: str
    title: str = "Untitled analysis"
    turns: int = 0
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class RcmStudy(BaseModel):
    """A Reliability Centred Maintenance study: an embedded worksheet tree
    (Function → Functional Failure → Failure Mode) where each failure mode can
    carry a maintenance decision linked to the analysis that justifies it.

    The tree lives inside the study document: a study is one cohesive editing
    unit of a few dozen nodes, always read and written whole, so a single
    document gives atomic updates for free. Evidence statuses are computed at
    read time from the linked artifacts — never stored.
    """

    id: str
    name: str
    system: str = ""
    description: str = ""
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    functions: list = Field(default_factory=list)
    # Set on a study that was once copied onto a maintenance position (the
    # position it went to). Kept as stored and not used: a study stands alone.
    migrated_to: Optional[str] = None


class StrategyAnalysis(BaseModel):
    """A saved strategy calculation (optimal replacement, two-model comparison,
    or failure-finding interval): the inputs plus the computed results — the
    persistent evidence an RCM decision can link to."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    kind: str = "optimal_replacement"  # | 'compare_two' | 'failure_finding' | 'demonstration_test' | 'sequential_test' | 'comparison_test' …
    inputs: dict = Field(default_factory=dict)
    results: dict = Field(default_factory=dict)


class ReliabilityPrediction(BaseModel):
    """A saved reliability prediction (a parts count from handbook base
    rates): the parts list and conditions it was made from (``inputs``:
    environment, mission_time, lines, the product it came from) and the
    results computed when it was saved, kept as they were."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    inputs: dict = Field(default_factory=dict)
    results: dict = Field(default_factory=dict)


class TrackedItem(BaseModel):
    """An asset monitored against a degradation model: its measurement history
    plus the cached threshold-crossing prediction (recomputed on append)."""

    id: str
    model_id: str
    # The tracked fleet this item belongs to (one model can back many fleets).
    # Legacy items without one are adopted into an auto-created fleet on read.
    fleet_id: Optional[str] = None
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    meta: dict = Field(default_factory=dict)
    measurements: list = Field(default_factory=list)  # [{"t": float, "y": float}]
    prediction: Optional[dict] = None


FLEET_MODEL_KINDS = ("life", "regression", "alt", "recurrent")
# The collection each kind's model_id lives in.
FLEET_MODEL_COLLECTIONS = {"life": "models", "regression": "models",
                           "alt": "alt_models", "recurrent": "recurrent_models"}


def fleet_model_kind(doc: dict) -> str:
    """A fleet's model kind from its raw document, reading the field names
    either feature branch saved before they were unified: ``model_kind``
    ("life" / "recurrent", #235) and ``model_source`` (None / "alt", #234)."""
    kind = doc.get("model_kind")
    if kind in FLEET_MODEL_KINDS and kind != "life":
        return kind
    if doc.get("model_source") == "alt":
        return "alt"
    return "life"


class Fleet(BaseModel):
    """A fleet failure forecast: in-service items running against one saved
    non-repairable model. Items and settings live in the document; the forecast itself
    (expected failures over the horizon) is computed at read time from the
    linked model — never stored — so it always reflects the current fit.
    """

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    model_id: str
    # What model_id is, and so how the fleet is forecast — one field:
    #   "life"       a plain life distribution (``models``): first failures
    #                or failures with replacement;
    #   "regression" a regression non-repairable model (``models``, #234): first
    #                failures, each item at its own covariates;
    #   "alt"        an ALT model (``alt_models``, #234): first failures,
    #                each item at its own stress;
    #   "recurrent"  a recurrent-event model (``recurrent_models``, #235):
    #                each item a repairable system, every failure counted.
    # Fleets saved before the field was unified may carry ``model_source:
    # "alt"`` instead; ``fleet_model_kind`` reads either.
    model_kind: str = "life"
    # {periods, period_label, default_rate, method: "renewals"|"single",
    #  rate_source: "manual"|"estimated", + #234: covariates {name: value}
    #  (fleet defaults for a regression/ALT model), warranty_use,
    #  warranty_periods}
    settings: dict = Field(default_factory=dict)
    # [{id, name, current_use, rate|null, notes?, + rate-estimator state from
    #  API readings: last_reading_use/at, latest_read_at, estimated_rate(_n),
    #  + next_service_at? (recurrent, #235), + #234: covariates {name: value}
    #  overrides, service_periods}]
    items: list = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _unify_model_kind(cls, data):
        if isinstance(data, dict):
            kind = fleet_model_kind(data)
            if data.get("model_kind") != kind:
                data = {**data, "model_kind": kind}
        return data


class TrackedFleet(BaseModel):
    """A named group of tracked items monitored against one degradation model.

    One model can back any number of fleets (e.g. "Sydney trucks" and
    "Brisbane trucks" both tracked against the same brake-wear model).
    """

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    model_id: str


class MaintainabilityPrediction(BaseModel):
    """A saved maintainability prediction (backend/services/maintainability.py):
    the parts list with each line's repair elements and failure rate, and the
    results computed from them when saved (Mct, M_max, availability, the
    Pareto and the roll-up by assembly)."""

    id: str
    name: str
    owner_id: Optional[str] = None
    updated_by: Optional[dict] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    inputs: dict = Field(default_factory=dict)
    results: dict = Field(default_factory=dict)
