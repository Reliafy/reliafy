// The Maintenance, RCM and FME(C)A tabs' Export menu, on the heading: what the tab's row, and everything
// inside it, can be taken out as. The heading's "…" keeps the same exports among the row's actions.
import { getPartStructure, getPositionRcm, getTaskTable, listTradeRates, tablesWorkbook } from "../../api.js";
import { explorerCmms } from "../../explorerTabs.js";
import { partsCsv, supportSheets } from "../../lsaExports.js";
import { exportFilename, worksheetRows } from "../../rcmImport.js";
import { exportItems } from "./exportItems.js";
import { whereFromSheet } from "../../exportWhere.js";
import { saveBlob, saveText } from "../../sparesPlan.js";

export function buildExports(scope) {
  const { phone, tasksOn, rcmOn, posRow } = scope;
  // On a phone they're in the row's own menu.
  const exportMenu = !phone && (tasksOn || rcmOn) && posRow?.type === "pos" ? bound(scope) : null;
  Object.assign(scope, { exportMenu });
}

// The menu's rows with what each does.
function bound(scope) {
  const { tasksOn, fmeaOn, excel, posRow, taskMenu, rcmMenu, say } = scope;
  const at = posRow.key;
  const name = posRow.ref.name || "Position";
  const rev = scope.designRev;
  // A product's parts list is its part's structure: on the product's own row only.
  const part = posRow.ref.design?.part_id || null;
  const fail = (e) => say(e.message, "error");
  const parts = () => Promise.all([getPartStructure(part), getTaskTable({ position_id: at })])
    .then(([structure, table]) => saveText(partsCsv(structure, table.tasks), exportFilename(structure.part.part_number, { what: "Parts list", rev })))
    .catch(fail);
  const all = () => {
    say("Making the workbook…", "ok");
    return Promise.all([getTaskTable({ position_id: at }), getPositionRcm(at, "below"), listTradeRates(), part ? getPartStructure(part) : null])
      .then(([table, sheet, priced, structure]) => tablesWorkbook(supportSheets({
        tasks: table.tasks, modes: worksheetRows(sheet), structure, rates: priced.rates, where: whereFromSheet(sheet, !!scope.designScope) })))
      .then((blob) => {
        saveBlob(blob, exportFilename(name, { what: "Support data", ext: "xlsx", rev }));
        say("Downloaded everything as one Excel workbook.", "ok", { fade: true });
      }, fail);
  };
  const same = [...(taskMenu || []), ...(rcmMenu || [])];
  return exportItems({ tasksOn, fmeaOn, excel, parts: !!part, all: explorerCmms(), name }).map((it) => {
    if (it.separator || it.heading) return it;
    if (it.id === "all") return { ...it, onSelect: all };
    if (it.id === "parts") return { ...it, onSelect: parts };
    const own = same.find((x) => x.id === it.id);
    return { ...it, disabled: !!own?.disabled, reason: own?.disabled ? "No tasks here yet." : undefined, onSelect: () => own?.onSelect() };
  });
}
