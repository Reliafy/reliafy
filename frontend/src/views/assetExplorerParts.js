// The Explorer page's module-level pieces (views/AssetExplorer.jsx): its constants, the small
// functions over the tree's rows, and the two window-width hooks. Nothing here reads the page's state.
import { useEffect, useState } from "react";
import { NARROW_TABLE } from "../explorerRcm.js";
import { WIDE_TABLE } from "../fmeaWorksheet.js";
import { buildDisplay } from "../assetTree.js";

// A part marked as never failing (a frame, a bracket): said instead of "No model yet".
const NEVER_FAILS = "Doesn't fail (always works)";

// The new-position (or new-location) dialog opened from the tree's last row:
// at the top level, whatever row is picked.
const TOP = "\u0000top";

const HELP = { guide: "rcm-on-your-asset-tree" };
const HELP_FMEA = { guide: "fmea-on-your-asset-tree" };
const HELP_TREE = { guide: "build-your-asset-tree" };

// Every position depth first, for the "Inside" pickers.
function pickerList(data) {
  const d = buildDisplay(data, "positions");
  const out = [];
  const walk = (keys) => {
    for (const k of keys) {
      const r = d.rows.get(k);
      if (r.type === "pos") out.push({ id: r.key, name: r.ref.name, depth: r.depth });
      walk(r.kids);
    }
  };
  walk(d.roots);
  return out;
}

// The FME(C)A worksheet's text columns: a parent row's "3 of 5 scored" runs
// across the first of them it shows (they're blank on a parent row).
const FMEA_ROLLUP_COLS = new Set(["failure", "cause", "effect_local", "effect_next", "effects", "detection_method"]);

// A failure mode's two responses, added on the Maintenance tab (?respond=).
const RESPONSE_KINDS = ["failure", "found"];

// A row and every row above it ({id, type: "pos" | "loc"}): where the counters that age it can be.
function aboveOf(rows, key) {
  const out = [];
  for (let k = key, n = 0; k != null && n < 50; n += 1) {
    const r = rows.get(k);
    if (!r || (r.type !== "pos" && r.type !== "loc")) break;
    out.push({ id: r.key, type: r.type });
    k = r.parent;
  }
  return out;
}

// A position and each position above it, top first: what a new mission can cover.
function scopesOf(rows, key) {
  const out = [];
  for (let k = key, n = 0; k != null && n < 50; n += 1) {
    const r = rows.get(k);
    if (!r || r.type !== "pos") break;
    out.unshift({ id: r.key, name: r.ref?.name || "(no name)" });
    k = r.parent;
  }
  return out;
}


// A position's own evidence checks, for its heading on the RCM tab.
// The position's evidence counts for the header: the server's rollup (it and what's inside
// it), else (a position with no RCM of its own, so not in the read) its row's in the tree.
function rollupOf(rcm, positionId, whole = null) {
  const server = (rcm.positions || []).find((p) => p.id === positionId)?.rollup;
  if (server) return server;
  const s = whole?.rows?.get(positionId)?.rsum;
  return s ? { supported: s.supported || 0, contradicted: s.contradicted || 0, inconclusive: s.unsure || 0, stale: s.stale || 0, shorter_than_evidence: s.differs || 0 } : null;
}

// Is the window narrower than NARROW_TABLE (fewer usual columns in the RCM
// table)? Follows the window as it changes.
const NARROW_QUERY = `(max-width: ${NARROW_TABLE - 1}px)`;
function useNarrowTable() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW_QUERY).matches);
  useEffect(() => {
    const mq = window.matchMedia(NARROW_QUERY);
    const onChange = () => setNarrow(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return narrow;
}

// Is the window at least WIDE_TABLE (the FME(C)A's whole preset of usual
// columns fits beside the tree)? Follows the window as it changes.
const WIDE_QUERY = `(min-width: ${WIDE_TABLE}px)`;
function useWideTable() {
  const [wide, setWide] = useState(() => window.matchMedia(WIDE_QUERY).matches);
  useEffect(() => {
    const mq = window.matchMedia(WIDE_QUERY);
    const onChange = () => setWide(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return wide;
}

export {
  NEVER_FAILS, TOP, HELP, HELP_FMEA, HELP_TREE, pickerList, FMEA_ROLLUP_COLS,
  RESPONSE_KINDS, aboveOf, scopesOf, rollupOf, useNarrowTable, useWideTable,
};
