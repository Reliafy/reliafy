"""Datasets: the earlier address of ``backend.services.data``.

The code is in ``backend/services/data/``: ``datasets.py`` (the store),
``parsing.py``, ``tables.py``, ``columns.py``, ``tags.py``, ``parts.py`` and
``split_by_column.py``. Every name this module had is still here."""

from __future__ import annotations

# What the earlier module imported, kept as names on it.
import csv  # noqa: F401
import io  # noqa: F401
import json  # noqa: F401
import re  # noqa: F401
import uuid  # noqa: F401
import numpy as np  # noqa: F401
import pandas as pd  # noqa: F401
from backend import storage  # noqa: F401
from backend.services import access  # noqa: F401
from backend.db import from_doc, to_doc  # noqa: F401
from backend.fitting import FitError  # noqa: F401
from backend.fitting import preview as _preview  # noqa: F401
from backend.fitting import csv_error_message, header_guess, read_csv_capped, read_dataframe, with_generic_header  # noqa: F401
from backend.schema import Dataset, DatasetPart, Model  # noqa: F401
from backend.services.access import list_query as _list_query  # noqa: F401
from backend.clock import utc_now as _now  # noqa: F401
from backend.services.text_tables import delimiter_of  # noqa: F401

# Every name the earlier module defined, from its home.
from backend.services.data.parsing import (  # noqa: F401
    pasted_header_guess,
    normalize_pasted,
    check_size,
    apply_generic_header,
    resolve_no_header,
    default_name,
    check_dataset_size,
    build_part,
)
from backend.services.data.tables import (  # noqa: F401
    load_dataframe,
    load_measurements,
    preview_rows,
    rows_window,
    csv_filename,
    preview_measurements,
)
from backend.services.data.columns import (  # noqa: F401
    split_plan,
    split_frames,
    _UNIT_NAME_RE,
    repeated_units,
    _LOW_END_RE,
    _HIGH_END_RE,
    life_table,
    _is_count_column,
    _start_stop_columns,
    TAGS,
    _CENSOR_NAME_RE,
    NOW_STATUS_RE,
    _FAILED_NAME_RE,
    _SUBJECT_FAILED,
    _SUBJECT_RUNNING,
    _WORD_FAILED,
    _WORD_RUNNING,
    flag_header_meaning,
    one_means_failed,
    _TIME_NAME_RE,
    _START_RE,
    _STOP_RE,
    _unit_column,
    _censor_column,
    _detect_guessed,
    _TIME_UNITS,
    _time_unit,
    _TIME_UNIT_ORDER,
    _GENERIC_ID_RE,
    _plural,
    _noun,
    _id_column,
    _STATUS_NAME_RE,
    _NOT_STATUS_RE,
    _FAILED_VALUE_RE,
    _RUNNING_VALUE_RE,
    _YES_RE,
    _NO_RE,
    _RUNNING_NAME_RE,
    _MODE_NAME_RE,
    _COUNT_NAME_RE,
    _EARLIEST_RE,
    _LATEST_RE,
    _name_words,
    _PHRASE_FAILED,
    _PHRASE_RUNNING,
    _PHRASE_NEGATION,
    says_outcome,
    status_code,
    status_column,
    _word_status,
    _interval_pair,
    life_counts,
    _first_look,
    _failed_parts,
    _summary,
)
from backend.services.data.tags import (  # noqa: F401
    _reading_roles,
    detect_tags,
    _one_level_columns,
    count_reading_of,
    _detect_with_reading,
    _periods_summary,
    _periods,
    reading_codes,
    _reading_summary,
    with_measurements,
    _TAG_CACHE,
    _READING_KEYS,
    with_reading_covariates,
    _tag_key,
    dataset_tags,
    typed_time_unit,
    profile,
    _value_label,
)
from backend.services.data.datasets import (  # noqa: F401
    create_dataset,
    _same_name,
    _without_guess,
    find_reusable,
    create_or_reuse,
    same_rows_as,
    _insert,
    _checked_reading,
    set_reading,
    preview_frame,
    upload_denial,
    store_denial,
    get_dataset,
    WITHOUT_DATA,
    list_datasets,
    fill_uncached_data,
    models_for_dataset,
    last_mappings,
    DEPENDENT_COLLECTIONS,
    dependents_for_dataset,
    measurements_dependents,
    dependent_counts,
    dependents_message,
    update_details,
    delete_dataset,
)
from backend.services.data.parts import (  # noqa: F401
    set_measurements,
    remove_measurements,
    set_life_data,
    split_dataset,
)
from backend.services.data.split_by_column import (  # noqa: F401
    _csv_text,
    split_by_column,
    split_name,
    split_names,
    _split_reusable,
    create_split,
    count_new_parts,
)
