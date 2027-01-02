// The two pictures on a mission's page (MissionRisk.jsx): the chance of completing for each item built
// from a design, as dots (the figure the table under it has; bars from zero would make 91% and 97% look
// alike), and each part's share of the chance of not completing for one mission, as bars. Pure, for the tests.
import { pct, weakestParts } from "./explorerMissions.js";
import { formatPercent } from "./format.js";
import { builtOrder } from "./missionSetup.js";

export const MOST_BARS = 12;

const share = (v) => formatPercent(v, { sig: 3 });

// Items with a chance of their own, the least likely to complete first (the table's order):
// {rows: [{key, name, value, text, tip}], of, from}: `from` is where the axis starts, a little under the lowest
// (it ends at 100%). Fewer than two have nothing to compare: no rows.
export function itemDots(items) {
  const own = builtOrder(items).filter((r) => r.chance != null && !r.no_ages);
  if (own.length < 2) return { rows: [], of: own.length };
  const low = own[0].chance;
  return {
    of: own.length,
    from: Math.max(0, low - Math.max(0.1 * (1 - low), 1e-6)),
    rows: own.slice(0, MOST_BARS).map((r) => {
      const parts = weakestParts(r).map((p) => `${p.label} ${share(p.share)}`).join(", ");
      return { key: r.rbd_id, name: r.serial || r.name, value: r.chance, text: pct(r.chance),
        tip: `${r.serial || r.name}: ${pct(r.chance)} completing${parts ? `<br>Not completing: ${parts} of it` : ""}` };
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
