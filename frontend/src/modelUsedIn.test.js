import test from "node:test";
import assert from "node:assert/strict";
import { usedInGroups } from "./modelUsedIn.js";

test("a model's uses: RBD blocks, positions, fleets and saved analyses, each a link", () => {
  const groups = usedInGroups({
    rbds: [{ id: "r1", name: "Hydraulic unit", blocks: ["Supply hose", "Return hose"] }, { id: "r2", name: "Pump", blocks: ["Seal"] }],
    fleets: [{ id: "f1", name: "Bearings" }],
    analyses: [{ id: "a1", name: "Seals replacement interval", kind: "optimal_replacement" }],
    positions: [{ id: "p1", name: "CV-4 drive", top: "Plant", top_id: "t1" }],
  });
  assert.deepEqual(groups.map((g) => g.label), ["RBDs", "Positions", "Fleet forecasts", "Saved analyses"]);
  assert.deepEqual(groups[0].items.map((i) => i.text), ["Hydraulic unit (2 blocks)", "Pump (Seal)"]);
  assert.equal(groups[0].items[0].to, "/systems/b/r1");
  assert.equal(groups[1].items[0].text, "CV-4 drive (Plant)");
  assert.match(groups[1].items[0].to, /root=t1/);
  assert.equal(groups[3].items[0].text, "Seals replacement interval (Optimal replacement)");
  assert.equal(groups[3].items[0].to, "/strategy/analyses/a1");
});

test("nothing uses it: no groups (positions null without Maintenance)", () => {
  assert.deepEqual(usedInGroups({ rbds: [], fleets: [], analyses: [], positions: null }), []);
  assert.deepEqual(usedInGroups(null), []);
});
