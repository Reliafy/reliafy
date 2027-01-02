// The Explorer's Operations tab: its table.
import { OpsCell, opsPhoneRow } from "../../components/OperationsTable.jsx";
import { OPS_COLUMNS, OPS_TREE_HEAD } from "../../explorerOperations.js";

// The Operations tab's table.
export function buildOperationsTable(scope) {
  const { pops, shownWidth, reveal, wideDetails } = scope;
  // The Operations tab's table: the tree, then Duty, From, Other use, Shutdowns and outages and
  // Time zone, on each position's own row (no roll-up: every position has its own).
  const ocols = wideDetails ? [] : OPS_COLUMNS;
  const opsTable = {
    cols: ocols, widths: Object.fromEntries(ocols.map((c) => [c.id, c.width])), treeW: shownWidth,
    total: shownWidth + ocols.reduce((t, c) => t + c.width, 0), expanded: wideDetails,
    tab: "operations", what: "operations", treeHead: OPS_TREE_HEAD, readOnly: true,
    canEditName: () => false, onEdit: () => {}, onCommit: () => {}, onCancel: () => {}, onGoto: (key) => reveal(key),
    renderCell: (r, c) => <OpsCell r={r} col={c} op={pops.byId.get(r.key)} zone={pops.data?.time_zone} />,
    rollupOf: (r) => (r.type === "pos" || r.type === "item" ? null : ""),
    phoneRow: (r) => opsPhoneRow(r, pops.byId.get(r.key)),
    hint: null, drag: null,
  };
  Object.assign(scope, { opsTable });
}
