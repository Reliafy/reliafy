import { test } from "node:test";
import assert from "node:assert/strict";
import { importanceRows } from "./rbdImportance.js";
import { meanMovesText } from "./rbdImportance.js";

test("a block the API gives no measures for is named, with a note, never its raw id", () => {
  const result = {
    importance: {
      "pmu-engine": "simulation",
      belt: { label: "Generator belt", birnbaum: 0.97, unavailability_criticality: 0.02 },
    },
    exact: { blocks_by_downtime: [{ id: "pmu-engine", label: "PMU engine", share: 0.06 }] },
  };
  const rows = importanceRows(result);
  const engine = rows.find((r) => r.id === "pmu-engine");
  assert.equal(engine.label, "PMU engine");
  assert.equal(engine.note, "Needs a simulation");
  assert.equal(engine.birnbaum, undefined);
  assert.equal(rows.find((r) => r.id === "belt").note, null);
});

test("with no label anywhere, the id reads as words", () => {
  const rows = importanceRows({ importance: { "fuel-pump_2": "simulation" } });
  assert.equal(rows[0].label, "fuel pump 2");
});

test("rows sort by share of downtime, then by name", () => {
  const rows = importanceRows({
    importance: {
      a: { label: "B", unavailability_criticality: 0.1 },
      b: { label: "A", unavailability_criticality: 0.5 },
      c: "simulation",
    },
    criticality: { c: { label: "C" } },
  });
  assert.deepEqual(rows.map((r) => r.label), ["A", "B", "C"]);
});

test("a block of identical units is one row with the whole block's share (#1137)", () => {
  // Three pumps, 1 of 3: each unit's own share is the set's 8.25%; shown once, not three times.
  const block = { id: "pumps", label: "Pump", units: 3, unavailability_criticality: 0.0825 };
  const ctrl = { id: "ctrl", label: "Controller", units: 2, unavailability_criticality: 0.9174 };
  const rows = importanceRows({
    importance: {
      "pumps/1": { label: "Pump 1", birnbaum: 0.002, unavailability_criticality: 0.0825, block },
      "pumps/2": { label: "Pump 2", birnbaum: 0.002, unavailability_criticality: 0.0825, block },
      "pumps/3": { label: "Pump 3", birnbaum: 0.002, unavailability_criticality: 0.0825, block },
      "ctrl/1": { label: "Controller 1", birnbaum: 0.999, unavailability_criticality: 0.4585, block: ctrl },
      "ctrl/2": { label: "Controller 2", birnbaum: 0.999, unavailability_criticality: 0.4585, block: ctrl },
    },
  });
  assert.deepEqual(rows.map((r) => [r.label, r.crit]), [["Controller (2 units)", 0.9174], ["Pump (3 units)", 0.0825]]);
  assert.equal(rows[1].birnbaum, 0.002);
});

test("a spread's step says how far it moves the mean", () => {
  assert.equal(meanMovesText({ mean_moves: [48, 43.66] }, "Hours"), "48 → 43.7 hours");
  assert.equal(meanMovesText({}, "Hours"), "");
});
