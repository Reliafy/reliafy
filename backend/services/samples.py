"""Shared sample (starter) datasets and models: the earlier address.

The code is in ``backend/services/data/samples/``: ``owner.py`` (who owns the
samples, and hiding them per user), ``datasets.py``, ``models.py``,
``rbds.py`` and ``strategy.py`` (what is seeded, by kind) and ``seed.py``
(``seed_samples``). Every name this module had is still here."""

from __future__ import annotations

# What the earlier module imported, kept as names on it.
import logging  # noqa: F401
from backend import config, fitting, storage  # noqa: F401
from backend.db import from_doc, to_doc  # noqa: F401
from backend.schema import Dataset, DegradationModelDoc, Model, Rbd, TrackedItem  # noqa: F401

logger = logging.getLogger(__name__)

# Every name the earlier module defined, from its home.
from backend.services.data.samples.owner import (  # noqa: F401
    SAMPLE_OWNER,
    is_sample,
    hidden_sample_ids,
    hide_sample,
    _SAMPLE_COLLECTIONS,
    all_sample_ids,
    hide_all_samples,
)
from backend.services.data.samples.datasets import (  # noqa: F401
    _BEARINGS_CSV,
    _PUMP_CSV,
    _BRAKE_WEAR_CSV,
    _SEAL_ALT_CSV,
    _PUMP_LOAD_CSV,
    _COMPRESSOR_EVENTS_CSV,
    _PUMP_REPAIRS_CSV,
    _COMPRESSOR_PROJECTION,
    _INSULATING_FLUID_CSV,
    _PUMP_MODES_CSV,
    _feed_pump_fleet,
    _FEED_PUMP_LIVES_CSV,
    _FEED_PUMP_VIBRATION_CSV,
    SAMPLE_DATASETS,
    _upgrade_sample_dataset,
    _sample_part,
)
from backend.services.data.samples.models import (  # noqa: F401
    SAMPLE_JOINT_MODELS,
    SAMPLE_DEGRADATION_MODELS,
    SAMPLE_RECURRENT_MODELS,
    SAMPLE_ALT_MODELS,
    SAMPLE_TRACKED_ITEMS,
    SAMPLE_MODELS,
    _seed_params_model,
    _joint_sample_stale,
    _seed_joint_models,
    _upgrade_sample_recurrent,
)
from backend.services.data.samples.rbds import (  # noqa: F401
    _weibull,
    _pump_station_graph,
    _instrument_air_design_graph,
    _instrument_air_availability_graph,
    _lognormal_repair,
    _solar_farm_graph,
    SAMPLE_RBDS,
    SAMPLE_AVAILABILITY_RBDS,
    SAMPLE_AVAIL_SIMS,
    _seed_availability_results,
)
from backend.services.data.samples.strategy import (  # noqa: F401
    _seed_rcm_study,
    _seed_strategy_analyses,
    _seed_fleet,
    _seed_tracked_fleet,
)
from backend.services.data.samples.seed import (  # noqa: F401
    REMOVED_SAMPLES,
    remove_withdrawn_samples,
    MADE_UP,
    _SUFFIX,
    plain_sample_names,
    seed_samples,
)
