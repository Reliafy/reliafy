// The shared detail Panel's rules (Panel.jsx), kept apart so they can be tested without React.
// Guideline: docs/design-system/components/panel.md.

// Where a Panel sits:
//   side    beside a table, tree or canvas (a click opens it)
//   wide    across the table (a double-click, Enter or Expand), with "Back to table"
//   inline  a card on a page: no kind line, no ×, its key facts running across
//   sheet   a phone: the whole screen, with ‹ Back
export const MODES = ["side", "wide", "inline", "sheet"];

// The mode from what the caller knows: a phone is always the sheet; expanded is wide.
export function panelMode({ phone = false, expanded = false, inline = false } = {}) {
  if (inline) return "inline";
  if (phone) return "sheet";
  return expanded ? "wide" : "side";
}

// The buttons on the kind line, in order. Expand (side) or Back to table (wide) only when the
// caller can do both; ⋯ when there's a menu; × (or ‹ Back on a sheet) whenever it can close.
// Inline panels have no kind line, so no Expand and no ×; their ⋯ sits on the title row.
export function panelTools({ mode = "side", canExpand = false, more = false, canClose = false } = {}) {
  const tools = [];
  if (canExpand && mode === "side") tools.push("expand");
  if (canExpand && mode === "wide") tools.push("collapse");
  if (more) tools.push("more");
  if (canClose && mode !== "inline") tools.push(mode === "sheet" ? "back" : "close");
  return tools;
}

// What Esc does, pressed inside a panel: collapse a wide panel back beside the table, else close
// it. Nothing when something else has had it (defaultPrevented), when it came from a dialog the
// panel opened (portalled out but bubbled through React), or from a field that keeps its own Esc.
export function escapeAction({ key, defaultPrevented = false, inside = true, inField = false, mode = "side", canCollapse = false, canClose = false }) {
  if (key !== "Escape" || defaultPrevented || !inside || inField) return null;
  if (mode === "wide" && canCollapse) return "collapse";
  return canClose ? "close" : null;
}

// The fields whose Esc is their own (a select's menu, a text being typed).
export const ESC_FIELDS = "input, textarea, select, .sel-trigger, .sel-menu";

// Key facts: three to five, none left blank. A fact is {label, value, bound?, note?, onClick?};
// null, false and facts with no value drop out so a caller can write `cond && {...}`.
export function visibleFacts(facts) {
  return (facts || []).filter((f) => f && f.value != null && f.value !== "" && f.value !== false);
}

// The bound under a value, in one rule everywhere: "7,150–9,870 h · 90% two-sided", or for a
// one-sided bound "≥ 1,640 h · 90% one-sided" (a lower bound on life) / "≤ 4% · 90% one-sided".
// `lo` and `hi` are already formatted; `level` is a fraction or a percentage.
export function boundText({ lo = null, hi = null, unit = "", level = 0.9, side = "two" } = {}) {
  const pct = `${Math.round(level <= 1 ? level * 100 : level)}%`;
  const u = unit ? ` ${unit}` : "";
  if (side === "lower" && lo != null) return `≥ ${lo}${u} · ${pct} one-sided`;
  if (side === "upper" && hi != null) return `≤ ${hi}${u} · ${pct} one-sided`;
  if (lo != null && hi != null) return `${lo}–${hi}${u} · ${pct} two-sided`;
  return "";
}

// A folded section says what's inside ("2 positions · 1 RBD"); open, the body shows instead.
export function sectionSummary({ open, summary }) {
  return !open && summary ? summary : null;
}
