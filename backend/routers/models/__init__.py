"""Saved datasets and models API.

Each module here is one stretch of what was a single file, and they are imported in that
order. The order matters: every route is declared on the one ``router`` (in ``_base``), and
where two paths both match a request the one declared first answers (``/models/from-library``
before ``/models/{model_id}``). Add a route beside its neighbours, and see
backend/tests/test_models_route_order.py.
"""
# ruff: noqa: F401  (this module re-exports every name the routes' one file had)

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response

from backend import config
from backend.db import get_session
from backend.http_limits import read_upload
from backend.fitting import FitError, covariate_units_from_form, options_from_form, per_demand_batches_from_df
from backend.fitting import HEADER_HINT, SHEET_HEADER_HINT
from backend import regression_diagnostics, storage
from backend.routers import excel as excel_router
from backend.services import billing as billing_service
from backend.services import excel as excel_service
from backend.services import datasets as datasets_service
from backend.services import dataset_reading
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service
from backend.services import model_split
from backend.services import samples as samples_service
from backend.services import shares as shares_service
from backend.services import access as access_service
from backend.services.access import AccessCtx, get_access
from backend.schema import Dataset, Model
from backend.errors import client_message
from backend.services.save_requests import creation_denied as _creation_denied

# The route modules, in the order their routes are declared.
from backend.routers.models._base import (
    logger, router, _model_summary, _model_detail, _measurements_summary, _measurements_detail,
    _dataset_summary, _last_mapping, _dataset_detail, _writable_dataset,
)
from backend.routers.models.dataset_create import (
    list_datasets, list_datasets_brief, _table_from_upload, _table_from_paste, _upload_library,
    _into_library, upload_dataset, _table_preview, preview_upload, preview_paste, paste_dataset,
    _notation_error, read_notation, create_from_notation, read_warranty_table,
    create_from_warranty_table, _reading_form, _split_upload, _created,
)
from backend.routers.models.dataset_read import (
    rename_dataset, set_dataset_reading, get_dataset, download_dataset_csv, dataset_notation,
    _lifetimes, dataset_lifetimes, dataset_lifetimes_draft, dataset_rows, delete_dataset,
)
from backend.routers.models.dataset_parts import (
    _set_part, upload_measurements, paste_measurements, delete_measurements, upload_life_data,
    paste_life_data, split_dataset,
)
from backend.routers.models.model_save import (
    list_models, save_model, create_from_library, library_used, fit_with_prior, create_from_params,
    adjust_model, create_per_demand,
)
from backend.routers.models.model_read import (
    get_model, model_used_in, model_validation, export_model_python, update_model_fit,
    update_model_params, rename_model, delete_model,
)
from backend.routers.models.calculators import (
    evaluate_model, confidence_model, life_model, model_at_rate, model_joint_reliability,
    gof_test_model, likelihood_contour_model, compare_model,
)
from backend.routers.models.stress_strength import (
    _stress_strength_saved, _stress_strength_sides, _stress_strength_over_age, _over_age_args,
    stress_strength_model, stress_strength_python,
)
