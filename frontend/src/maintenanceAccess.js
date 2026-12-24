// What this person may do with Maintenance in the active workspace, from GET /api/maintenance/access:
// { allowed, tree, graph, edit, edit_tree, keep_reports, report, why, code, pro, work_orders }
// (backend/maintenance/access.py).
// `allowed` opens all of it, `tree` the asset tree and its failure reports; `edit` and `edit_tree` say
// whether each may be changed, `keep_reports` whether a field report may be kept or deleted, `report` whether a
// problem may be reported (which somebody who may only read everything else still can).
// RolesProvider asks on load and on every change of workspace.
// Pure (the tests import it); the hook is useViewOnly in components/MaintenanceDoor.jsx.

import { viewOnlyReason } from "./treeRowMenu.js";

// Before the first answer: nothing is opened, and nothing is said to be closed.
export const NO_ANSWER = Object.freeze({
  loaded: false, allowed: false, tree: false, graph: false, edit: false, editTree: false, keepReports: false, report: false,
  code: null, why: null, pro: false, workOrders: true,
});

// The server's answer as the app keeps it. One that says only `allowed` and `tree` (an older server, or
// a read that failed) closes nothing it doesn't mention.
export function accessFrom(a) {
  const allowed = !!a?.allowed;
  const tree = !!(a?.allowed || a?.tree);
  return {
    loaded: true, allowed, tree, graph: !!(allowed && a?.graph),
    edit: allowed && a?.edit !== false, editTree: tree && a?.edit_tree !== false,
    keepReports: allowed && (a?.keep_reports ?? a?.edit) !== false, report: allowed && (a?.report ?? a?.edit) !== false,
    code: a?.code || null, why: a?.why || null, pro: !!a?.pro,
    workOrders: a?.work_orders !== false,
  };
}

const ENDED = "View only: your Pro plan has ended.";

// Why nothing here can be changed, in the words of the "View only" chip, or null where it can.
// `tree`: for the asset tree and its failure reports, which can still be changed after a plan ends.
// `keepReports`: for keeping or deleting a field report, which can too.
export function viewOnlyText(access, team = null, { tree = false, keepReports = false } = {}) {
  const teams = viewOnlyReason(team);
  if (teams) return teams;
  if (!access?.loaded || !access.allowed) return null;
  if (access.edit || (tree && access.editTree) || (keepReports && access.keepReports)) return null;
  return access.code === "maintenance_ended" ? ENDED : access.why;
}

// What an address in the rest of Maintenance shows: "wait" until it's known, "pro" for someone Pro would
// open it to, else "open" (the page, which says what the server says).
export function doorOf(access) {
  if (!access?.loaded) return "wait";
  return access.pro && !access.allowed ? "pro" : "open";
}

// What Pro adds to the asset tree everyone has.
export const PRO_ADDS = "Tasks, work orders, packages, readings, parts and forecasts on your asset tree are part of Pro. "
  + "The asset tree and its failure reports are free.";

// Under the switch while work orders are off: the open ones are kept.
export function keptText(n) {
  return n === 1 ? "1 open work order is kept as it is: turn work orders on to see it again."
    : `${n} open work orders are kept as they are: turn work orders on to see them again.`;
}
