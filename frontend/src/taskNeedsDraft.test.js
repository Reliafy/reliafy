import { test } from "node:test";
import assert from "node:assert/strict";
import { needsBody, needsSent, needsState, rebaseNeeds } from "./taskNeedsDraft.js";

const lsa = (resources = {}, instructions = "") => ({ task: { resources, instructions } });
const POINT = { name: "Belt wear", qty: 1, point_id: "p1" };
const add = (state, k, ...rows) => ({ ...state, draft: { ...state.draft, [k]: [...state.draft[k], ...rows] } });

test("only what was changed is sent, and what was sent isn't sent again", () => {
  const start = needsState(lsa({ tools: [{ name: "Grease gun" }] }));
  assert.deepEqual(needsBody(start), {});
  const typed = add(start, "labour", { trade: "Welder", people: "1", hours: "0.5" });
  const body = needsBody(typed);
  assert.deepEqual(body, { resources: { labour: [{ trade: "Welder", people: 1, hours: 0.5 }] } });
  assert.deepEqual(needsBody(needsSent(typed, body)), {});
});

test("a tool added after a measuring point was chosen elsewhere keeps the point", () => {
  const opened = needsState(lsa());
  const typed = add(opened, "tools", { name: "Feeler gauge", qty: "", note: "", point_id: "" });
  const body = needsBody(rebaseNeeds(typed, lsa({ tools: [POINT] })));
  assert.deepEqual(body.resources.tools.map((x) => x.name), ["Belt wear", "Feeler gauge"]);
  assert.equal(body.resources.tools[0].point_id, "p1");
});

test("nothing typed: what's new elsewhere shows and nothing is owed; a line not finished stays", () => {
  const blank = add(needsState(lsa()), "tools", { name: "", qty: "", note: "", point_id: "" });
  const now = rebaseNeeds(blank, lsa({ tools: [POINT] }, "Stop the drive first."));
  assert.deepEqual(now.draft.tools.map((x) => x.name), ["Belt wear", ""]);
  assert.equal(now.instructions, "Stop the drive first.");
  assert.deepEqual(needsBody(now), {});
});

test("a line taken off or changed elsewhere goes; one changed here is kept, and so is a line taken off here", () => {
  const start = needsState(lsa({ tools: [POINT, { name: "Grease gun" }, { name: "Lamp" }] }));
  // Here: Lamp taken off, a ladder added. Elsewhere: another point.
  const mine = { ...start, draft: { ...start.draft, tools: [...start.draft.tools.slice(0, 2), { name: "Ladder", qty: "", note: "", point_id: "" }] } };
  const after = rebaseNeeds(mine, lsa({ tools: [{ name: "Chain stretch", qty: 1, point_id: "p2" }, { name: "Grease gun" }, { name: "Lamp" }] }));
  assert.deepEqual(needsBody(after).resources.tools.map((x) => x.name), ["Chain stretch", "Grease gun", "Ladder"]);
  // A box of its own (not a list): what's typed here wins, what isn't takes the newer.
  const method = rebaseNeeds({ ...start, draft: { ...start.draft, method: "By hand" } }, lsa({ method: "On the bench", duration_hours: 2 }));
  assert.equal(method.draft.method, "By hand");
  assert.equal(method.draft.duration_hours, "2");
});
