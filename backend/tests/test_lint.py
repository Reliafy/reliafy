"""Lint and type checks, run as tests so one command covers them.

- ruff, pyflakes rules only (``ruff.toml``): unused imports and variables,
  undefined names, f-strings with nothing to fill in.
- mypy, opt-in and not strict (``mypy.ini``): only the modules in
  ``MYPY_MODULES`` below.

Both tools come from ``requirements-dev.txt``. A missing tool fails the test
rather than skipping it, so the checks can't quietly stop running.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

#: What ruff checks (ruff.toml holds the rules).
RUFF_PATHS = ["backend", "python"]

#: The modules mypy checks. New shared modules, and modules newly split out of
#: a larger one (other than mixins), get added here. A module goes on the list
#: once it passes as it stands; code isn't bent to get it on.
MYPY_MODULES = [
    "backend/browser_errors.py",
    "backend/build_id.py",
    "backend/clock.py",
    "backend/errors.py",
    "backend/hashing.py",
    "backend/http_limits.py",
    "backend/joint_pieces.py",
    "backend/levels.py",
    "backend/log_facts.py",
    "backend/log_summary.py",
    "backend/own_words.py",
    "backend/log_redaction.py",
    "backend/codes.py",
    "backend/numbers.py",
    "backend/read_only.py",
    "backend/recurrent_reach.py",
    "backend/request_ip.py",
    "backend/security_headers.py",
    "backend/maintenance/approvals/facts.py",
    "backend/maintenance/approvals/files.py",
    "backend/maintenance/approvals/gate.py",
    "backend/maintenance/approvals/gather.py",
    "backend/maintenance/approvals/kinds.py",
    "backend/maintenance/approvals/people.py",
    "backend/maintenance/approvals/projectors.py",
    "backend/maintenance/approvals/requests.py",
    "backend/maintenance/approvals/rules.py",
    "backend/maintenance/approvals/says.py",
    "backend/maintenance/approvals/words.py",
    "backend/maintenance/class_lives.py",
    "backend/maintenance/forecasting/counts.py",
    "backend/maintenance/hierarchy_columns.py",
    "backend/maintenance/item_readings.py",
    "backend/maintenance/projectors/report_handover.py",
    "backend/maintenance/recorded_failures.py",
    "backend/maintenance/report_requests.py",
    "backend/maintenance/imports/cells.py",
    "backend/maintenance/imports/events.py",
    "backend/maintenance/imports/feed.py",
    "backend/maintenance/imports/fields.py",
    "backend/maintenance/imports/history.py",
    "backend/maintenance/imports/kinds.py",
    "backend/maintenance/imports/open_orders.py",
    "backend/maintenance/imports/orders.py",
    "backend/maintenance/imports/parts.py",
    "backend/maintenance/imports/places.py",
    "backend/maintenance/imports/plan.py",
    "backend/maintenance/imports/preview.py",
    "backend/maintenance/imports/problems.py",
    "backend/maintenance/imports/rhythm.py",
    "backend/maintenance/imports/rows.py",
    "backend/maintenance/skip_log.py",
    "backend/maintenance/write_classes.py",
    "backend/maintenance/mcp_tools/gate.py",
    "backend/maintenance/calendar_tables.py",
    "backend/maintenance/failure_said.py",
    "backend/maintenance/who_did.py",
    "backend/maintenance/job_history.py",
    "backend/maintenance/close_events.py",
    "backend/maintenance/close_corrections.py",
    "backend/maintenance/core/signed.py",
    "backend/maintenance/job_copy.py",
    "backend/maintenance/job_links.py",
    "backend/maintenance/job_sheets.py",
    "backend/maintenance/job_tables.py",
    "backend/maintenance/order_views.py",
    "backend/routers/maintenance/jobs.py",
    "backend/maintenance/kept_year.py",
    "backend/maintenance/plan_jobs.py",
    "backend/maintenance/plan_tables.py",
    "backend/maintenance/people.py",
    "backend/maintenance/people_tables.py",
    "backend/maintenance/request_tables.py",
    "backend/maintenance/labels.py",
    "backend/maintenance/plan_year.py",
    "backend/maintenance/store_tables.py",
    "backend/routers/maintenance/stores.py",
    "backend/maintenance/long_work.py",
    "backend/maintenance/marks.py",
    "backend/services/compare_windows.py",
    "backend/services/group_curves.py",
    "backend/services/decisions/fleet/counts.py",
    "backend/services/decisions/fleet/fit_spread.py",
    "backend/services/decisions/strategy/demonstration_result.py",
    "backend/services/page_records.py",
    "backend/services/rbd_analysis/settled.py",
    "backend/services/rbd_analysis/stages.py",
    "backend/services/rbd_compare_output.py",
    "backend/services/rbd_network_layout.py",
    "backend/services/renewal_counts.py",
    "backend/maintenance/export_all.py",
    "backend/maintenance/export_jobs.py",
    "backend/maintenance/order_list.py",
    "backend/maintenance/webhook_events.py",
    "backend/maintenance/webhook_runner.py",
    "backend/services/outbound.py",
    "backend/services/report_basis.py",
    "backend/services/report_issues.py",
    "backend/services/rbd_sensitivity_alike.py",
    "backend/services/save_requests.py",
    "backend/services/table_files.py",
    "backend/services/table_workbook.py",
    "backend/services/task_needs.py",
    "backend/services/text_tables.py",
    "backend/services/webhooks.py",
    "backend/startup_once.py",
    "backend/stats/recurrent/trials.py",
    "backend/units.py",
    "backend/maintenance/core/meter_life.py",
    "backend/maintenance/meter_swap.py",
    "backend/maintenance/restart_links.py",
    "backend/maintenance/restart_visits.py",
    "backend/maintenance/visits_meet.py",
    "backend/maintenance/visits_meet_work.py",
    "backend/maintenance/checklist_answers.py",
    "backend/maintenance/close_preset.py",
    "backend/maintenance/stops.py",
    *(f"backend/maintenance/performance/{name}.py" for name in (
        "availability", "facts", "figures", "ops", "overdue", "people", "report", "rows", "sheets", "visits")),
    "backend/maintenance/action_causes.py",
    "backend/routers/maintenance/restarts.py",
]


def _run(tool: str, *args: str) -> subprocess.CompletedProcess:
    if importlib.util.find_spec(tool) is None:
        pytest.fail(f"{tool} is not installed: pip install -r requirements-dev.txt", pytrace=False)
    return subprocess.run([sys.executable, "-m", tool, *args], cwd=ROOT, capture_output=True, text=True)


def test_ruff_finds_nothing():
    done = _run("ruff", "check", "--no-cache", *RUFF_PATHS)
    if done.returncode != 0:
        pytest.fail(f"ruff check {' '.join(RUFF_PATHS)}\n{done.stdout}{done.stderr}", pytrace=False)


def test_mypy_passes_on_the_listed_modules():
    missing = [m for m in MYPY_MODULES if not (ROOT / m).is_file()]
    assert not missing, f"MYPY_MODULES names files that are gone: {missing}"
    done = _run("mypy", "--config-file", "mypy.ini", "--no-incremental", *MYPY_MODULES)
    if done.returncode != 0:
        pytest.fail(f"mypy {' '.join(MYPY_MODULES)}\n{done.stdout}{done.stderr}", pytrace=False)
