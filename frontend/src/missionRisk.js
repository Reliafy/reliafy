// The two pictures on a mission's page (MissionRisk.jsx), as bars: the chance of not completing for
// each item built from a design, and each part's share of that chance for one mission. Bars start at
// zero, so it's the chance of not completing that's drawn: 91% and 97% completing look alike, 9% and
// 3% not completing don't. Pure, for the tests.
import { pct, weakestParts } from "./explorerMissions.js";
import { formatPercent } from "./format.js";
import { builtOrder } from "./missionSetup.js";

export const MOST_BARS = 12;

const share = (v) => formatPercent(v, { sig: 3 });

// Items with a chance of their own, the least likely to complete first (the table's order):
// {rows: [{key, name, value, text, tip}], of}. Fewer than two have nothing to compare: no rows.
export function itemBars(items) {
  const own = builtOrder(items).filter((r) => r.chance != null && !r.no_ages);
  if (own.length < 2) return { rows: [], of: own.length };
  return {
    of: own.length,
    rows: own.slice(0, MOST_BARS).map((r) => {
      const parts = weakestParts(r).map((p) => `${p.label} ${share(p.share)}`).join(", ");
      return { key: r.rbd_id, name: r.serial || r.name, value: 1 - r.chance, text: pct(1 - r.chance),
        tip: `${r.serial || r.name}: ${pct(1 - r.chance)} not completing${parts ? `<br>${parts} of it` : ""}` };
    }),
  };
}

// Each block's share of a mission's chance of not completing (the result's `shares`), the largest
// first. One block is the whole of it: no rows.
export function partBars(result) {
  const of = result?.shares || [];
  if (of.length < 2) return { rows: [], of: of.length };
  return {
    of: of.length,
    rows: of.slice(0, MOST_BARS).map((r) => ({ key: r.id, name: r.label, value: r.share, text: share(r.share), tip: `${r.label}: ${share(r.share)}` })),
  };
}
