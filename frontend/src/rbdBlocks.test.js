import assert from "node:assert/strict";
import { test } from "node:test";

import { blockList, blocksThatDiffer } from "./rbdBlocks.js";

const exp = (hours) => ({ source: "params", distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / hours }] });
const block = (id, label, hours, data = {}, type = "component") => ({ id, type, data: { label, model: exp(hours), ...data } });
const skid = (...nodes) => ({ unit: "Hours", nodes: [{ id: "in", type: "input", data: {} }, ...nodes, { id: "v", type: "knode", data: { n: 1 } }] });

test("a diagram's blocks in words, with where their figures came from", () => {
  const list = blockList(skid(block("a", "Motor", 60000, { model_source: "Maker's datasheet, p. 4" }), block("b", "Seal", 25000, { n: 2 }, "parallel"),
    block("c", "Pump", 40000, { spares: 1, cold: true }, "standby"), { id: "d", type: "component", data: { label: "Again", repeat_of: "a" } },
    { id: "e", type: "component", data: { label: "Frame", state: "working" } }));
  assert.deepEqual(list.map((b) => [b.name, b.life.replace(/\u00a0/g, " "), b.source]), [
    ["Motor", "MTTF 60,000 h", "Maker's datasheet, p. 4"], ["Seal", "2 in parallel · MTTF 25,000 h each", ""],
    ["Pump", "cold · 1 spare · MTTF 40,000 h each", ""], ["Frame", "never fails", ""]]);
  assert.deepEqual(blockList(null), []);
});

test("the blocks two designs don't share: a new value, and a block only one has", () => {
  const a = skid(block("m", "Motor", 60000), block("p", "Pump", 40000), block("s", "Seal", 25000));
  const b = skid(block("x", "Motor", 60000), block("y", "Pump", 60000), block("z", "Seal", 25000), block("w", "Seal 2", 25000));
  assert.deepEqual(blocksThatDiffer([a, b]).map((r) => [r.name, ...r.cells.map((c) => c?.replace(/\u00a0/g, " "))]),
    [["Pump", "MTTF 40,000 h", "MTTF 60,000 h"], ["Seal 2", undefined, "MTTF 25,000 h"]]);
  assert.deepEqual(blocksThatDiffer([a, a]), []);
  assert.deepEqual(blocksThatDiffer([a, skid(block("f", "Fan", 9000))]), []); // another system
});
