// How a task is done, as the last cells of an RCM worksheet row: its labour, trade, tools,
// spares, consumables, permits, downtime and the cost typed on it. The import reads them back
// (backend/services/task_needs.py, which writes the same cells in the FME(C)A's Excel file), so
// a like position given the worksheet gets the same jobs, done the same way.
import { roundSig } from "./format.js";

export const NEEDS_HEADER = ["Labour hours", "Trade", "Tools", "Spares", "Consumables", "Permits", "Downtime hours", "Cost each time"];
export const NO_NEEDS = NEEDS_HEADER.map(() => "");

const plain = (v) => String(roundSig(Number(v), 10));
// ";" separates the entries of a cell, so a name can't hold one.
const nameOf = (t) => String(t || "").replaceAll(";", ",").split(/\s+/).filter(Boolean).join(" ");
const COUNTED = /\S\s*×\s*\d/;

// "Feeler gauge × 2"; a tool with no quantity is its name alone.
function counted(x) {
  const name = nameOf(x.name);
  return x.qty != null || COUNTED.test(name) ? `${name} × ${plain(x.qty ?? 1)}` : name;
}

// A task as the RCM read lists it ({resources, trade, cost: {amount, source}}, each only when
// recorded). A cost worked out from its labour and parts is left blank: it would come back as one
// typed over them.
export function needsCells(task) {
  if (!task) return NO_NEEDS;
  const r = task.resources || {};
  const labour = r.labour || [];
  const people = (x) => Number(x.people || 1);
  const hours = labour.length === 1 && people(labour[0]) === 1 ? labour[0].hours
    : labour.map((x) => `${people(x) === 1 ? "" : `${people(x)} × `}${plain(x.hours || 0)}`).join("; ");
  const trades = labour.map((x) => nameOf(x.trade || task.trade));
  const used = (r.consumables || []).map((x) => `${nameOf(x.name)} × ${plain(x.qty || 0)}${x.unit ? ` ${x.unit}` : ""}${x.cost != null ? ` @ ${plain(x.cost)}` : ""}`);
  return [
    hours ?? "", new Set(trades).size > 1 ? trades.join("; ") : trades[0] || task.trade || "",
    (r.tools || []).map(counted).join("; "), (r.spares || []).map(counted).join("; "), used.join("; "),
    (r.access?.permits || []).map(nameOf).join("; "), r.access?.downtime_hours ?? "", task.cost?.source === "typed" ? task.cost.amount ?? "" : "",
  ];
}
