"""The tools: the one table of every action (``_A``) and the registration of the six core tools, in
the order ``tools/list`` gives them.

A new action is a plain function in its family module under backend/mcp/actions/ and one line
here.
"""
from backend import mcp_guide

from backend.mcp.server import LISTED_SCHEMAS, _READ, _WRITE, _tool
from backend.mcp.registry import _act, _action_tool
from backend.mcp.schemas import guide

from backend.mcp.actions.alt import alt_use_level, fit_alt_model
from backend.mcp.actions.datasets import (
    add_measurements, get_dataset, list_datasets, remove_measurements, split_dataset, upload_dataset,
)
from backend.mcp.actions.degradation import fit_degradation_model
from backend.mcp.actions.deletes import delete_dataset, delete_model, delete_rbd
from backend.mcp.actions.fault_trees import (
    analyse_fault_tree, delete_fault_tree, get_fault_tree, list_fault_trees, save_fault_tree,
)
from backend.mcp.actions.fitting import fit_and_save_model, fit_distribution, fit_per_demand, zero_failure
from backend.mcp.actions.fleets import (
    create_fleet, create_fleet_alert, delete_fleet, fleet_forecast, list_fleet_alerts, list_fleets, update_fleet,
)
from backend.mcp.actions.imports import import_excel, import_rbd, import_rcm
from backend.mcp.actions.joint import fit_joint, fit_joint_model, predict_joint
from backend.mcp.actions.library import (
    create_library, delete_library, get_library, library_add, library_get, library_remove, library_search,
    library_sources, library_use, list_libraries, search_everything, update_library,
)
from backend.mcp.actions.life import (
    bayes_update, check_life_requirement, export_model_python, model_gof_test, reliability_at, stress_strength,
)
from backend.mcp.actions.maintainability import (
    analyse_maintainability, analyse_schedule, delete_maintainability_prediction, get_maintainability_prediction,
    list_maintainability_predictions, save_maintainability_prediction, update_maintainability_prediction,
)
from backend.mcp.actions.model_save import save_model
from backend.mcp.actions.models import get_model, list_models
from backend.mcp.actions.outage_logs import system_history, upload_outage_log
from backend.mcp.actions.planning import (
    plan_accelerated_test, plan_comparison, plan_demonstration_test, plan_life_test, plan_sequential_test,
)
from backend.mcp.actions.predictions import (
    delete_reliability_prediction, get_reliability_prediction, list_reliability_predictions, predict_parts_count,
    save_reliability_prediction, update_reliability_prediction,
)
from backend.mcp.actions.problems import (
    _REPORT, report_problem_report, report_problem_status, report_problem_triage, report_problem_update,
)
from backend.mcp.actions.rbd_analysis import analyze_rbd
from backend.mcp.actions.rbd_build import clone_rbd, create_rbd, edit_rbd
from backend.mcp.actions.rbd_design import cheapest_design, compare_rbds, rbd_fault_tree
from backend.mcp.actions.rbd_runs import (
    analyse_rbd_mission, export_rbd_json, export_rbd_python, get_job, get_rbd_run, list_rbd_runs,
    quote_rbd_simulation, save_rbd_mission,
)
from backend.mcp.actions.rbd_sensitivity import allocate_targets, optimise_maintenance_intervals, rbd_sensitivity
from backend.mcp.actions.rbd_shapes import get_rbd, list_rbds
from backend.mcp.actions.recurrent import compare_groups, fit_recurrent_model, growth_projection, next_failure
from backend.mcp.actions.sharing import create_report, list_share_links, revoke_share_link, share_link
from backend.mcp.actions.strategy import (
    calendar_next_replacement, calendar_replacement, failure_finding_interval, optimal_overhaul,
    optimal_overhaul_replace, optimal_replacement, quick_forecast, repair_or_replace, save_optimal_replacement,
)
from backend.mcp.actions.uploads import create_upload, inspect_upload, upload_file_part
from backend.mcp.actions.workspace import (
    adjust_model, get_account, update_dataset, update_model, upgrade_link, workspace_changes,
)


# ---- The tools ------------------------------------------------------------------
#
# Six tools for everyone (Reliafy Maintenance adds its own for its users):
# get / list read saved items by kind, analyse runs every calculation (saves
# nothing), change makes every write, report_problem files feedback and guide
# has the how-tos. Reads and calculations sit apart from writes: Claude approves
# a tool, not an action, and an API token's scope follows the tool's read /
# write annotation. Each action is one of the plain functions above; the tool
# lists them one line each, and its listed input schema is compact (each
# argument's type, no descriptions): an action's full argument schema is
# guide(action='<tool>.<action>') over MCP and its operation in
# /api/v1/openapi.json. Plan gating, the heavy slots, the data notice and the
# usage log go by ``tool.action``.

_A = {  # new tool -> {action: the function it runs}
    "get": {
        "model": _act(get_model, id="model_id"),
        "dataset": _act(get_dataset, id="dataset_id"),
        "rbd": _act(get_rbd, id="rbd_id"),
        "fault_tree": _act(get_fault_tree, id="fault_tree_id"),
        "rbd_run": _act(get_rbd_run, id="run_id"),
        "job": _act(get_job, id="job_id"),
        "upload": _act(inspect_upload, id="upload_id"),
        "account": _act(get_account),
        "library_record": _act(library_get, id="record_id"),
        "library": _act(get_library, id="library_id"),
        "prediction": _act(get_reliability_prediction, id="prediction_id"),
        "upgrade_link": _act(upgrade_link),
        "maintainability_prediction": _act(get_maintainability_prediction, id="prediction_id"),
    },
    "list": {
        "models": _act(list_models, model_type="kind"),
        "datasets": _act(list_datasets),
        "rbds": _act(list_rbds),
        "fault_trees": _act(list_fault_trees),
        "rbd_runs": _act(list_rbd_runs),
        "fleets": _act(list_fleets),
        "fleet_alerts": _act(list_fleet_alerts),
        "share_links": _act(list_share_links, item_kind="kind", item_id="id"),
        "workspace_changes": _act(workspace_changes),
        "library": _act(library_search, record_kind="kind"),
        "library_sources": _act(library_sources),
        "libraries": _act(list_libraries),
        "predictions": _act(list_reliability_predictions),
        "maintainability_predictions": _act(list_maintainability_predictions),
        "search": _act(search_everything),
    },
    "analyse": {
        "fit": _act(fit_distribution),
        "fit_per_demand": _act(fit_per_demand),
        "zero_failure": _act(zero_failure),
        "reliability_at": _act(reliability_at),
        "bayes_update": _act(bayes_update),
        "check_life_requirement": _act(check_life_requirement),
        "compare_groups": _act(compare_groups),
        "alt_use_level": _act(alt_use_level),
        "fit_joint": _act(fit_joint),
        "predict_joint": _act(predict_joint),
        "plan_demonstration_test": _act(plan_demonstration_test),
        "plan_sequential_test": _act(plan_sequential_test),
        "plan_life_test": _act(plan_life_test),
        "plan_accelerated_test": _act(plan_accelerated_test),
        "plan_comparison": _act(plan_comparison),
        "next_failure": _act(next_failure),
        "growth_projection": _act(growth_projection),
        "optimal_replacement": _act(optimal_replacement),
        "forecast": _act(quick_forecast),
        "calendar_replacement": _act(calendar_replacement),
        "next_replacement": _act(calendar_next_replacement),
        "failure_finding_interval": _act(failure_finding_interval),
        "optimal_overhaul": _act(optimal_overhaul),
        "optimal_overhaul_replace": _act(optimal_overhaul_replace),
        "repair_or_replace": _act(repair_or_replace),
        "fleet_forecast": _act(fleet_forecast),
        "rbd": _act(analyze_rbd),
        "rbd_quote_simulation": _act(quote_rbd_simulation),
        "rbd_sensitivity": _act(rbd_sensitivity),
        "rbd_optimise_intervals": _act(optimise_maintenance_intervals),
        "rbd_cheapest_design": _act(cheapest_design),
        "rbd_compare": _act(compare_rbds),
        "rbd_fault_tree": _act(rbd_fault_tree),
        "fault_tree": _act(analyse_fault_tree),
        "rbd_allocate_targets": _act(allocate_targets),
        "rbd_system_history": _act(system_history),
        "model_export_python": _act(export_model_python),
        "model_gof_test": _act(model_gof_test),
        "stress_strength": _act(stress_strength),
        "rbd_export_python": _act(export_rbd_python),
        "rbd_export_json": _act(export_rbd_json),
        "rbd_mission": _act(analyse_rbd_mission),
        "prediction": _act(predict_parts_count),
        "maintainability": _act(analyse_maintainability),
        "schedule": _act(analyse_schedule),
    },
    "change": {
        "model_fit": _act(fit_and_save_model),
        "model_save": _act(save_model),
        "model_fit_alt": _act(fit_alt_model),
        "model_fit_recurrent": _act(fit_recurrent_model),
        "model_fit_joint": _act(fit_joint_model),
        "model_fit_degradation": _act(fit_degradation_model),
        "model_update": _act(update_model),
        "model_adjust": _act(adjust_model),
        "model_delete": _act(delete_model),
        "dataset_upload": _act(upload_dataset),
        "dataset_add_measurements": _act(add_measurements),
        "dataset_remove_measurements": _act(remove_measurements),
        "dataset_split": _act(split_dataset),
        "dataset_update": _act(update_dataset),
        "dataset_delete": _act(delete_dataset),
        "rbd_create": _act(create_rbd),
        "rbd_clone": _act(clone_rbd),
        "rbd_edit": _act(edit_rbd),
        "rbd_delete": _act(delete_rbd),
        "rbd_mission": _act(save_rbd_mission),
        "fault_tree_save": _act(save_fault_tree),
        "fault_tree_delete": _act(delete_fault_tree),
        "rbd_upload_outage_log": _act(upload_outage_log),
        "upload_create": _act(create_upload),
        "upload_send_part": _act(upload_file_part),
        "import_rbd": _act(import_rbd),
        "import_excel": _act(import_excel),
        "import_rcm": _act(import_rcm),
        "optimal_replacement_save": _act(save_optimal_replacement),
        "share_link": _act(share_link),
        "share_report": _act(create_report),
        "share_revoke": _act(revoke_share_link),
        "fleet_create": _act(create_fleet),
        "fleet_update": _act(update_fleet),
        "fleet_delete": _act(delete_fleet),
        "fleet_create_alert": _act(create_fleet_alert),
        "prediction_save": _act(save_reliability_prediction),
        "prediction_update": _act(update_reliability_prediction),
        "prediction_delete": _act(delete_reliability_prediction),
        "maintainability_save": _act(save_maintainability_prediction),
        "maintainability_update": _act(update_maintainability_prediction),
        "maintainability_delete": _act(delete_maintainability_prediction),
        "library_create": _act(create_library),
        "library_update": _act(update_library),
        "library_delete": _act(delete_library),
        "library_add": _act(library_add),
        "library_remove": _act(library_remove),
        "library_use": _act(library_use),
    },
    "report_problem": {
        "report": _act(report_problem_report),
        "status": _act(report_problem_status),
        "triage": _act(report_problem_triage),
        "update": _act(report_problem_update),
    },
}

_action_tool("get", _READ, "Read one item", "kind",
             "One item.", _A["get"],
             docs={"id": "The item's id (a job's job_id, an upload's upload_id, a library record's id, a maintainability "
                         "prediction's id)."})
_action_tool("list", _READ, "List items", "kind",
             "Items of one kind, with samples.",
             _A["list"])
_action_tool("analyse", _READ, "Analyse", "action",
             "Every calculation; saves nothing.", _A["analyse"], docs={
    "model_id": ("A saved model id (list kind models): non-repairable for reliability_at, check_life_requirement, "
                 "optimal_replacement, failure_finding_interval, model_gof_test and stress_strength; ALT for alt_use_level; joint for "
                 "predict_joint; recurrent for next_failure, growth_projection, optimal_overhaul and optimal_overhaul_replace; any for "
                 "model_export_python."),
    "dataset_id": "A saved dataset (list kind datasets) instead of inline data (fit_per_demand: a row per batch).",
    "censored": ("Per time in data: 0 = failed, 1 = still running, -1 = left-censored, 2 = interval-censored (the "
                 "upper bound in data_right); omit when every time is a failure. compare_groups: 0 and 1 only."),
    "censor_column": ("Dataset column of censoring flags: 0 = failed, 1 = still running, -1 = left-, 2 = "
                      "interval-censored (compare_groups: 0 and 1 only)."),
    "c_invert": "True when the flags use the opposite convention (1 = failed, 0 = running): the 0/1 flags are flipped.",
    "confidence": ("Confidence level, e.g. 0.9 or 0.95 (each action's default is in its line). reliability_at: "
                   "adds two-sided bounds on R(t) and F(t), null with bounds_note where the model has none."),
    "unit": "The time unit, e.g. 'hours', 'cycles' (maintainability: minutes or hours, the repair times' unit).",
    "rbd_id": "The diagram's id (list kind rbds).",
})
_action_tool("change", _WRITE, "Change items", "action",
             "Every write. Delete, share or overwrite only when asked.",
             _A["change"], docs={
    "dataset_id": ("A saved dataset (list kind datasets) instead of inline data; model_save: the dataset the "
                   "parameters were fitted to, kept as a reference."),
    "model_id": "One of the user's own model ids (list kind models).",
    "rbd_id": "The diagram's id (list kind rbds).",
    "include_graph": "Also return the full compact graph (default: the node ids, types and labels).",
    "upload_id": "An upload_id from change upload_create (import_rbd: or content instead).",
    "password": "Protect the link with a passphrase Reliafy generates, returned once, in this response.",
    "label": "Who or what the link is for, e.g. 'for the client'. Shown only to the user.",
})
_action_tool("report_problem", _REPORT, "Report a problem", "action",
             "Tell Reliafy a tool got in your way.",
             _A["report_problem"])
_tool("guide", _READ, "How to use Reliafy")(guide)
LISTED_SCHEMAS["guide"] = {"type": "object", "properties": {
    "topic": {"type": "string", "enum": list(mcp_guide.TOPICS)},
    "action": {"type": "string", "description": "e.g. 'analyse.fit'."}}}
