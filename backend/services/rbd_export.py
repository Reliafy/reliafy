"""The old path of Download as Python for RBDs. The code is in
:mod:`backend.services.rbd.export`; this module re-exports every name it had.
"""

from __future__ import annotations

import builtins  # noqa: F401
import json  # noqa: F401
import keyword  # noqa: F401
import re  # noqa: F401
import textwrap  # noqa: F401
import unicodedata  # noqa: F401
from datetime import datetime, timezone  # noqa: F401
from functools import lru_cache  # noqa: F401
from pathlib import Path  # noqa: F401
from typing import Any, Callable, Optional  # noqa: F401

import numpy as np  # noqa: F401

from backend.fitting import DISTRIBUTIONS  # noqa: F401
from backend.services import (rbd_analysis, rbd_ccf, rbd_next_failure, rbd_repeats, rbd_sensitivity,  # noqa: F401
                              rbd_start_chance)
from backend import units  # noqa: F401
from backend.units import unit_in_text  # noqa: F401

from backend.services.rbd.export.versions import (  # noqa: F401
    _REPO_ROOT, _DEFAULT_VERSIONS, _REPYABILITY_GIT, _pin_from, _installed, detect_versions,
    install_commands, run_command
)
from backend.services.rbd.export.text import (  # noqa: F401
    _RESERVED, slugify, filename, _one_line, _doc_text, _lit, _num, _comment, _str_lines, _Names,
    _surpyval_attr
)
from backend.services.rbd.export.models import (  # noqa: F401
    _PARAM_UNITS, _Missing, _effective_spec, bayes_recipe, bayes_fit, _wrapped, _describe,
    _dist_expr, _ccf_imports, _beta_factor
)
from backend.services.rbd.export.script import (  # noqa: F401
    _Script
)
from backend.services.rbd.export.defaults import (  # noqa: F401
    _default_t_max, _seeded
)
from backend.services.rbd.export.sections import (  # noqa: F401
    _command_lines, _header, _imports, rbd_standby_lives, rbd_standby_seed, _helpers, _edges_lines
)
from backend.services.rbd.export.nonrepairable import (  # noqa: F401
    _nonrepairable_body, _capacity_lines, _pins, _set_literal, _NONREPAIRABLE_MAIN
)
from backend.services.rbd.export.repairable import (  # noqa: F401
    _scheduled_life, _repairable_body, _NEXT_FAILURE_REPORT, _start_chances, _MAIN_OVERRIDES,
    _MAIN_START_CHANCE, _START_HELPER, _MAIN_START, _MAIN_START_CCF, _MAIN_RESULTS,
    _MAIN_RESULTS_CCF, _repairable_ccf, _REPAIRABLE_MAIN
)
from backend.services.rbd.export.build import (  # noqa: F401
    to_python, _expanded, _MAIN_CALL, _production_main
)
