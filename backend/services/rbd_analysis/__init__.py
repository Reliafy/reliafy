"""Reliability analysis of a saved RBD graph using RePyability.

The RBD builder (``frontend/src/views/RbdBuilder.jsx``) produces a React Flow
graph — a list of ``nodes`` and ``edges`` — where each component node carries a
SurPyval non-repairable model (a distribution id plus its parameters). This module turns
that graph into a :class:`repyability.rbd.non_repairable_rbd.NonRepairableRBD`
and computes:

* the system reliability ``R(t)`` and unreliability ``F(t)`` over a time grid,
* the reliability of each node over the same grid,
* the mean time to failure (MTTF),
* the Birnbaum and Fussell-Vesely importance of each node at a representative
  time, and
* the structural reduction (minimal path sets and minimal cut sets).

Every builder node maps to exactly one RBD node so that the per-node results
line up with the diagram. Series/parallel "count" blocks and hot standby are
reduced to a single equivalent reliability node (so a parallel block of ``n``
identical units is ``1 - (1 - R)^n``); cold standby uses RePyability's
``StandbyModel``; and a sub-system node is built recursively as a nested RBD.
"""

from __future__ import annotations

import contextvars
import re
import time
import warnings
import weakref
from itertools import combinations
from math import comb
from typing import Any, Callable, Optional

import numpy as np
import pandas as pd

from backend.fitting import DISTRIBUTIONS, FitError, param_values, surpyval_extras
from backend.services import model_units, rbd_one_shot, rbd_repairable_expand, rbd_repeats, rbd_unavailability, rbd_wear, repy_compat
from backend.method_labels import generic_engine_fields, hide_engine_names, route_reason
from backend.units import normalize_unit, singular_unit, unit_in_text
from repyability.rbd.helper_classes import PerfectReliability
from repyability.rbd.non_repairable_rbd import NonRepairableRBD
from repyability.rbd.repairable_rbd import RepairableRBD
from repyability.rbd.ccf import CCFGroup
from repyability import LoadSharingModel
from repyability.non_repairable import NonRepairable
from repyability.utils.wrappers import conditional_survival
from backend.errors import client_message
from backend.warn_capture import collect_warnings, ignore_warnings

# This package was one module. It keeps every name that module had, public and private, so
# ``rbd_analysis.<name>`` and ``from backend.services.rbd_analysis import <name>`` work as before;
# the code is in the modules below, each importing only from the ones above it.
# ruff: noqa: F401

from backend.services.rbd_analysis.common import (
    _GRID_POINTS, _MTTF_SAMPLES, _DIAGRAM_UNIT, _SURVIVED_TO, AS_OF_NOW_NOTE, AsOfNow, unwrap_now, _as_of_now,
    in_unit, AnalysisError, _clean, _f, _repyability_version,
)
from backend.services.rbd_analysis.reasons import (
    _PY_CALL, _WHICH_TAKE, _CREW_JOBS, plain_reason, _drop_py_calls, _crew_jobs, plain_reasons, _with_labels,
)
from backend.services.rbd_analysis.block_models import (
    _MODEL_BLOCKS, _DERIVED_PLACEHOLDER, _invented, _lacks_model, blocks_needing_models, needs_models_message,
    NeedsModels, require_models, _DistName, _ReducedModel, _PHModel, _ph_reliability, _ALTStress, _ALTSteps,
    _PhaseRates, _phase_rates_reliability, _alt_stress_reliability, JOINT_REPAIRABLE, JOINT_ONE_UNIT, is_joint,
    joint_unit_inputs, reading_notes, joint_reading_note, _joint_reliability, nonparametric_message,
    _nonparametric_reliability, _BAYES_SEEN, saved_bayesian_fit, bayesian_life, _build_distribution, _PARAM_SHOWN,
    _check_param_bounds, _wear_reliability, apply_levels, _loadshare_model, _standby_model, _unit_models,
    _standby_dormancy, _is_joint_node,
)
from backend.services.rbd_analysis.graph_checks import (
    _repyability_message, _names_list, wiring_errors, _io_errors, _vote_required, _own_label, _vote_label,
    all_must_work_message, vote_node_notes, _VOTE_ERRORS, _koon_checks, all_must_work_notes, _check_limits,
    require_blocks,
)
from backend.services.rbd_analysis.ccf import (
    CCF_BASES, ccf_basis, is_shock_node, shock_label, _ccf_groups, _ccf_bases, _CCF_WARNING, _ccf_warning,
)
from backend.services.rbd_analysis.unit_checks import (
    _OPERATING_UNIT, _OPERATING_ABBREV, _operating_base, _runs_part_time, unit_warnings, _needs_rate,
    unconverted_blocks, UNCONVERTED_MARK, unconverted_message, refuse_unconverted, _subsystem_unconverted,
    unit_conversions,
)
from backend.services.rbd_analysis.design_checks import (
    _REDUNDANCY_WORDS, _UNIT_TOKEN, _UNIT_SEPARATORS, _STEM_END, _BLOCK_TYPES, _AUTO_LABEL, _REDUNDANT_TYPES,
    _drop_parentheticals, _unit_split, _label_stem, series_redundancy_warnings, series_redundancy_runs, _copy_named,
    _separate_pairs, parallel_copies, parallel_copy_warnings, design_warnings, switch_warnings,
    _ccf_symmetry_warnings, _ccf_basis_checks,
)
from backend.services.rbd_analysis.time_grid import (
    _joint_hi, _model_hi, _remaining_hi, DEFAULT_EVALUATION_RELIABILITY, parse_evaluate_at, default_evaluation_time,
    _time_grid, _system_horizon, _conditional_sf,
)
from backend.services.rbd_analysis.structure import (
    _MAX_ENUMERATED_SETS, _LISTED_SETS, _LOW_ORDER_CUT_MAX, _LOW_ORDER_CANDIDATES_MAX, _set_counts, _product,
    _low_order_cut_sets, _structure_sets, block_failure_order, single_points, is_common_cause_event,
    common_cause_label, _with_common_cause_cuts, _fussell_vesely, _ccf_importance, _mttf, _MTTF_PROBABILITY_NOTE,
    _system_mttf, JOINT_MEAN_NOTE, _joint_mttf,
)
from backend.services.rbd_analysis.current_state import (
    _number, parse_current_state, JOINT_NOW_REFUSED, _joint_now_spec, _joint_now_state, joint_now_notes,
    _node_states, _start_mixed, _start_summary,
)
from backend.services.rbd_analysis.given_state import (
    _NOW_FIELDS, parse_nonrepairable_state, refuse_counts, _GivenState, _mean_residual_life, parse_target, _pct,
    _design_life,
)
from backend.services.rbd_analysis.build import (
    _node_reliability, ONE_SHOT_MTTF_NOTE, _never_fails_in_time, _one_shot_bound, _build_rbd, _build_rbd_in_unit,
)
from backend.services.rbd_analysis.reliability import analyze, _analyze, _group_beta, _valid_beta
from backend.services.rbd_analysis.repairable import (
    _AVAIL_SIMS, _AVAIL_BATCH, _AVAIL_TIME_BUDGET, _AVAIL_MIN_SIMS, _AVAIL_PILOT_SIMS, _AVAIL_SEED,
    _AVAIL_CONFIDENCE, _AVAIL_STOP_CONFIDENCE, _QUICK_BLOCK, _clock, _AVAIL_REL_TOLERANCE, _AVAIL_MAX_TOLERANCE,
    _AVAIL_MIN_TOLERANCE, _AVAIL_MAX_HORIZON_FACTOR, _AVAIL_USER_TIME_LIMIT, _AVAIL_PROBE_SIMS, _NoSimulation,
    _always_up, _repair_distribution, _build_repairable_rbd, _SCHEDULED, covariate_schedule_summary, _CCF_STATUS,
    common_cause_status, common_cause_summary, _IMPORTANCE_NAMES, _importance_gaps, FREQUENCY_LEFT_OUT,
    _without_groups_availability, _component_message, _CCF_NOT_IDENTICAL, with_covariate_values,
)
from backend.services.rbd_analysis.simulation import (
    _resample_step, _availability_curve, _IMPORTANCE_METHODS, _steady_importance, _simulated_criticality, _z, _even,
    _availability_tolerance, _plan_simulation, _simulate, _size_simulation, _life_scale, chosen_horizon,
    _run_to_precision, _quick_simulation, _precision, _frozen_spec, _spec_mean, _residual_mean, _settling_time,
    _repairable_settling, _availability_horizon,
)
from backend.services.rbd_analysis.exact import (
    window_mean_exact_ok, window_routes, _window_exact, EXACT_POINTS, EXACT_EARLY_POINTS, EXACT_AUTO_MAX_BLOCKS,
    EXACT_MAX_BLOCKS, EXACT_WINDOW_MEAN_MAX_BLOCKS, _EXACT_ROUTE_KEYS, _OVER_TIME_OK, first_failure_held, phases_held, count_blocks,
    exact_deferral, _priced, _routes_summary, _availability_routes, _is_ccf_identity_refusal,
    _CCF_IDENTITY_REFUSALS, common_cause_left_out, NO_STOPPAGE_PINNED, _SIMULATE_TAIL, _stoppage_reason,
    no_stoppage, _exact_grid, availability_at_times, _PEAK_TESTS, _test_times, _safety_pfd_at, exact_availability,
)
from backend.services.rbd_analysis.availability import analyze_availability
from backend.services.rbd_analysis.validation import (
    _structure_errors, validate_graph, _with_unconverted, _mission_counted_units, _with_needed_models,
    _validate_graph, _validate_graph_in_unit,
)
