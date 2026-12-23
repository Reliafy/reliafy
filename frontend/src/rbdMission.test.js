// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import { missionRbdLine, phasesCcfNote,
  cleanPhases, missionFields, networkGap, networkRows, phaseBlocks, reliabilityPercent, terminals, tiedTop,
  undirectedEdges, voteNodes,
} from "./rbdMission.js";

const io = [{ id: "input", type: "input", data: { label: "Input" } }, { id: "output", type: "output", data: { label: "Output" } }];
const nodes = [
  ...io,
  { id: "c1", type: "component", data: { label: "Engine 1" } },
  { id: "c2", type: "component", data: { label: "Engine 2" } },
  { id: "c3", type: "component", data: { label: "Engine 1 again", repeat_of: "c1" } },
  { id: "k1", type: "knode", data: { n: 1, k: 2 } },
];
const edges = [
  { source: "input", target: "c1" }, { source: "input", target: "c2" },
  { source: "c1", target: "k1" }, { source: "c2", target: "k1" }, { source: "k1", target: "output" },
];

test("the mission keys ride with the graph only when set", () => {
  assert.deepEqual(missionFields({ phases: [], network: null }), {});
  assert.deepEqual(missionFields({ phases: [{ name: "A", duration: 1 }], network: { source: "a" } }),
    { phases: [{ name: "A", duration: 1 }], network: { source: "a" } });
  assert.deepEqual(terminals({ network: {} }), { source: "input", target: "output" });
  // The Missions tab's named missions, and the name of the diagram's own, ride through the builder.
  const missions = [{ id: "m1", name: "Survey", phases: [] }];
  assert.deepEqual(missionFields({ phases: [{ name: "A", duration: 1 }], missions, mission_name: "Delivery" }),
    { phases: [{ name: "A", duration: 1 }], missions, mission_name: "Delivery" });
  assert.deepEqual(missionFields({ missions: [], mission_name: "Orphan" }), {});
  // A mission's own RBD keeps its link and its mission's name, phases or not.
  assert.deepEqual(missionFields({ mission_of: { position_id: "p1" }, mission_name: "Lift" }),
    { mission_of: { position_id: "p1" }, mission_name: "Lift" });
  // ... and its start, clock and starting state (As today), so saving the diagram in the builder
  // doesn't reset the mission to New (#1123).
  const setup = { start: "now", calendar: { linked: true }, from: "today", clock: "operating", label: "flight hours" };
  assert.deepEqual(missionFields({ mission_of: { position_id: "p1" }, mission_name: "Lift", mission_setup: setup,
    mission_start: { now: true } }),
  { mission_of: { position_id: "p1" }, mission_name: "Lift", mission_setup: setup, mission_start: { now: true } });
  // Only on a mission's own RBD.
  assert.deepEqual(missionFields({ mission_setup: setup }), {});
});

test("editing phases in the builder keeps the values the Missions tab set", () => {
  const { phases } = cleanPhases([{ name: "Climb", duration: 1, values: { "Air temperature": 35 },
    block_values: { c1: { temp_C: 50 }, gone: { x: 1 } } }], nodes);
  assert.deepEqual(phases, [{ name: "Climb", duration: 1, values: { "Air temperature": 35 }, block_values: { c1: { temp_C: 50 } } }]);
});

test("a network's links lose their arrows", () => {
  const [e] = undirectedEdges([{ id: "e", source: "a", target: "b", markerEnd: { type: "arrowclosed" } }]);
  assert.equal(e.markerEnd, undefined);
  assert.match(e.className, /rbd-link/);
});

test("a network link with no marker of its own doesn't pick up the default arrow", () => {
  // React Flow (v11 setEdges) lays defaultEdgeOptions under each edge.
  const defaults = { type: "smoothstep", markerEnd: { type: "arrowclosed", width: 18, height: 18 } };
  const shown = undirectedEdges([
    { id: "plain", source: "a", target: "b" },
    { id: "styled", source: "b", target: "c", className: "rbd-link hot", markerStart: { type: "arrow" } },
  ]).map((e) => ({ ...defaults, ...e }));
  for (const e of shown) {
    assert.equal(e.markerEnd, undefined, e.id);
    assert.equal(e.markerStart, undefined, e.id);
    assert.equal(e.type, "link"); // drawn straight, by components/NetworkLink.jsx
  }
  assert.equal(shown[1].className, "rbd-link hot");
  assert.equal(shown[0].className, "rbd-link");
});

test("a network is connected either way round", () => {
  const graph = { nodes, edges: [{ source: "c1", target: "input" }, { source: "output", target: "c1" }] };
  assert.equal(networkGap(graph), null);
  assert.equal(networkGap({ nodes, edges: [{ source: "input", target: "c1" }] }), "not_connected");
  assert.equal(networkGap({ nodes: io, edges: [] }), "no_blocks");
});

test("a phase chooses among blocks (no vote nodes or copies) and vote nodes", () => {
  assert.deepEqual(phaseBlocks(nodes).map((b) => b.id), ["c1", "c2"]);
  assert.deepEqual(voteNodes(nodes, edges), [{ id: "k1", label: "Vote node", n: 1, inputs: 2 }]);
});

test("phases are cleaned and checked in plain words", () => {
  const { phases, errors } = cleanPhases([
    { name: " Take-off ", duration: "0.2", not_needed: ["c2", "gone", "c2"], votes: { k1: "2", c1: "3" } },
    { name: "Cruise", duration: 5, votes: { k1: "" } },
  ], nodes);
  assert.deepEqual(errors, []);
  assert.deepEqual(phases, [
    { name: "Take-off", duration: 0.2, not_needed: ["c2"], votes: { k1: 2 } },
    { name: "Cruise", duration: 5 },
  ]);
  // Standby blocks set on the Missions tab ride through the builder's editor.
  const kept = cleanPhases([{ name: "Run", duration: 1, standby: ["c2", "gone"], not_needed: [] }], nodes).phases[0];
  assert.deepEqual(kept.standby, ["c2"]);
  const bad = cleanPhases([{ name: "", duration: "" }, { name: "A", duration: -1 }, { name: "a", duration: 1, votes: { k1: "0" } }], nodes);
  assert.equal(bad.errors.length, 5);
});

test("a reliability near 1 never rounds to 100%", () => {
  assert.equal(reliabilityPercent(0.8969), "89.7%");
  assert.equal(reliabilityPercent(0.98), "98%");
  // Four significant figures from 90% up: a small change shows (FLT-J08).
  assert.equal(reliabilityPercent(0.97853), "97.85%");
  assert.equal(reliabilityPercent(0.97789), "97.79%");
  assert.equal(reliabilityPercent(0.99956), "99.956%");
  assert.equal(reliabilityPercent(1), "100%");
  assert.equal(reliabilityPercent(null), "—");
});

test("ties for the most important block are all named", () => {
  assert.deepEqual(tiedTop([{ label: "C", birnbaum: 0.3 }, { label: "D", birnbaum: 0.3 }, { label: "A", birnbaum: 0.1 }], "birnbaum")
    .map((r) => r.label), ["C", "D"]);
  assert.deepEqual(tiedTop([{ label: "C", birnbaum: 0 }], "birnbaum"), []);
});

test("a mission's own RBD says which mission and position it belongs to in the list", () => {
  assert.equal(missionRbdLine({ mission: { name: "Lift", position: "Pump station" } }), "Mission “Lift” on Pump station");
  assert.equal(missionRbdLine({ mission: { name: "Lift", position: null } }), "Mission “Lift”");
  assert.equal(missionRbdLine({ name: "Plain" }), "");
});

test("the whole-mission curve and the drivers after the weakest (A18)", async () => {
  const { missionCurve, otherDrivers } = await import("./rbdMission.js");
  assert.equal(missionCurve({ reliability: null, curve: { t: [0, 1], reliability: [1, 0.9] } }), null);
  assert.equal(missionCurve({ reliability: 0.9 }), null);
  const got = missionCurve({
    reliability: 0.9,
    curve: { t: [0, 5, 10, 30], reliability: [1, 0.98, 0.95, 0.9], lower: [1, 0.97, 0.94, 0.88], upper: [1, 0.99, 0.96, 0.92] },
    phases: [{ name: "Start", start: 0 }, { name: "Duty", start: 10 }],
  });
  assert.deepEqual(got.boundaries, [{ t: 10, next: "Duty" }]);
  assert.equal(got.lower.length, 4);
  assert.equal(missionCurve({ reliability: 0.9, curve: { t: [0, 1], reliability: [1, 0.9] }, phases: [] }).lower, null);
  assert.deepEqual(otherDrivers({ drivers: [{ label: "A", share: 0.6 }, { label: "B", share: 0.3 }, { label: "C", share: 0.001 }] }),
    [{ label: "B", share: 0.3 }]);
});

test("cleanPhases keeps a standby block's start chance and a phase's own models", () => {
  const { phases } = cleanPhases([{ name: "Cruise", duration: 5, standby: ["c2"], start_probability: { c2: 0.9, c1: 0.5 },
    models: { c1: { distribution_id: "weibull" }, nope: { distribution_id: "x" } } }], nodes);
  assert.deepEqual(phases[0].start_probability, { c2: 0.9 });
  assert.deepEqual(Object.keys(phases[0].models), ["c1"]);
});

test("a phase counts a one-shot block's demands; other blocks and bad counts are left out or refused", async () => {
  const { cleanPhases } = await import("./rbdMission.js");
  const nodes = [
    { id: "ign", type: "component", data: { label: "Igniter", model: { kind: "per_demand", reliability: 0.999 } } },
    { id: "relay", type: "component", data: { label: "Relay", model: { kind: "per_demand", reliability: 0.9995, demand_rate: 40 } } },
    { id: "eng", type: "component", data: { label: "Engine", model: { distribution_id: "exponential" } } },
  ];
  const { phases, errors } = cleanPhases([{ name: "Launch", duration: 0, demands: { ign: "1", relay: "3", eng: "2" } },
                                          { name: "Flight", duration: 1, demands: { ign: "" } }], nodes);
  assert.deepEqual(errors, []);
  assert.deepEqual(phases[0].demands, { ign: 1 });
  assert.equal(phases[1].demands, undefined);
  assert.deepEqual(cleanPhases([{ name: "A", duration: 0, demands: { ign: "1.5" } }], nodes).errors,
    ["“A”: a one-shot block's demands must be a whole number of 0 or more."]);
});

test("phases count the measures the blocks are in besides time", async () => {
  const { cleanPhases, usageUnits, usageText } = await import("./rbdMission.js");
  const nodes = [
    { id: "L1", type: "component", data: { label: "Leg", model: { distribution_id: "weibull", unit: "Landings" } } },
    { id: "p", type: "component", data: { label: "Pump", model: { distribution_id: "weibull", unit: "Hours" } } },
    { id: "s", type: "component", data: { label: "Starter", model: { distribution_id: "weibull", unit: "Starts" } } },
  ];
  assert.deepEqual(usageUnits(nodes), ["Landings", "Starts"]);
  const { phases, errors } = cleanPhases([{ name: "Landings", duration: 0, usage: { Landings: "50", Starts: "" } }], nodes);
  assert.deepEqual(errors, []);
  assert.deepEqual(phases[0].usage, { Landings: 50 });
  assert.equal(usageText({ Landings: 50, Starts: 2 }), "50 landings · 2 starts");
  assert.deepEqual(cleanPhases([{ name: "A", duration: 0, usage: { Landings: "-1" } }], nodes).errors,
    ["“A”: its landings must be a number of 0 or more."]);
});

test("#999: a two-clock block's second clock is a measure each phase counts (no rate needed)", async () => {
  const { usageUnits } = await import("./rbdMission.js");
  const pump = (id, second) => ({ id, type: "component", data: { label: id, model: { kind: "two_clock", unit: "hours",
    ...(second ? { clocks: { second_word: second } } : {}) } } });
  assert.deepEqual(usageUnits([pump("A", "starts"), pump("B", "starts")]), ["Starts"]);
  // A model saved before the second clock had a unit reads starts; landings beside it stay as written.
  const leg = { id: "L", type: "component", data: { label: "Leg", model: { distribution_id: "weibull", unit: "Landings" } } };
  assert.deepEqual(usageUnits([leg, pump("C")]), ["Landings", "Starts"]);
});

test("a phase sets a two-clock block's rate; other blocks are left out", async () => {
  const { cleanPhases, twoClockBlocks } = await import("./rbdMission.js");
  const nodes = [
    { id: "A", type: "component", data: { label: "Pump A", model: { kind: "two_clock", usage_rate: 0.1 } } },
    { id: "C", type: "component", data: { label: "Controller", model: { distribution_id: "exponential" } } },
  ];
  assert.deepEqual(twoClockBlocks(nodes).map((b) => b.id), ["A"]);
  const { phases, errors } = cleanPhases([{ name: "Peak", duration: 336, usage_rates: { A: "0.25", C: "1" } }], nodes);
  assert.deepEqual(errors, []);
  assert.deepEqual(phases[0].usage_rates, { A: 0.25 });
});

test("#990: the measures its phases or missions count, normalised, so blocks in them need no rate", async () => {
  const { countedUnits } = await import("./rbdMission.js");
  const { normalizeUnit } = await import("./unitConvert.js");
  const g = { phases: [{ name: "A", duration: 0, usage: { Landings: 40 } }],
    missions: [{ id: "m", phases: [{ name: "B", duration: 1, usage: { Starts: 2, Cycles: "" } }] }] };
  assert.deepEqual([...countedUnits(g, normalizeUnit)].sort(), [normalizeUnit("Landings"), normalizeUnit("Starts")].sort());
  assert.equal(countedUnits({}).size, 0);
});

test("#1000: a one-shot block called on once per start gives each phase a starts box", async () => {
  const { usageUnits } = await import("./rbdMission.js");
  const shot = (id, per) => ({ id, type: "component", data: { label: id, model: { kind: "per_demand", reliability: 0.98,
    ...(per ? { demands_per: per } : {}) } } });
  assert.deepEqual(usageUnits([shot("start", "Starts"), shot("relay")]), ["Starts"]);
  assert.deepEqual(usageUnits([shot("relay")]), []);
});

test("the mission curve's phase names never collide, and read top to bottom in the order they happen", async () => {
  const { PHASE_LABEL_CHAR_PX, phaseKey, phaseLabels } = await import("./rbdMission.js");
  const phases = [{ t: 0, next: "Start-up" }, { t: 40, next: "Commissioning" }, { t: 140, next: "Full production" },
    { t: 2140, next: "Turndown" }, { t: 2540, next: "Controlled shutdown" }];
  const spanOf = (p, span, px) => {
    const x = (p.t / span) * px; const w = p.text.length * PHASE_LABEL_CHAR_PX;
    return p.side === "right" ? [x, x + w] : [x - w, x];
  };
  const wide = phaseLabels(phases, 2580, 928);
  assert.equal(wide.numbered, false);
  // The later phase is on the lower line (line 0 is the lowest); the last runs left of its line at the edge.
  assert.deepEqual(wide.labels.map((p) => `${p.text}@${p.row}`),
    ["Start-up@2", "Commissioning@1", "Full production@0", "Turndown@1", "Controlled shutdown@0"]);
  assert.equal(wide.labels[4].side, "left");
  // No name on a phase's line, which runs up to its own name, and none over another.
  const check = (labels, span, px) => labels.forEach((p) => labels.filter((o) => o !== p).forEach((o) => {
    const [a, z] = spanOf(p, span, px); const [oa, oz] = spanOf(o, span, px); const line = (o.t / span) * px;
    if (o.row === p.row) assert.ok(z <= oa || a >= oz, `${p.text} over ${o.text}`);
    if (o.row > p.row) assert.ok(line <= a || line >= z, `${o.text}'s line through ${p.text}`);
  }));
  check(wide.labels, 2580, 928);
  // On a phone the last name would run back over the phase before it: every phase takes its number.
  const phone = phaseLabels(phases, 2580, 250);
  assert.equal(phone.numbered, true);
  assert.deepEqual(phone.labels.map((p) => p.text), ["1", "2", "3", "4", "5"]);
  check(phone.labels, 2580, 250);
  assert.equal(phaseKey(phases.slice(0, 2)), "1\u00a0Start-up, 2\u00a0Commissioning");
  // Two phases a moment apart at the end: the names don't fit side by side, however wide the chart.
  assert.equal(phaseLabels([{ t: 0, next: "Out" }, { t: 126, next: "Survey landings" }, { t: 126.1, next: "Ferry back" }], 132, 1000).numbered, true);
  assert.deepEqual(phaseLabels(phases, 0, 1000), { labels: [], numbered: false });
});

test("a diagram counted only by its missions asks for no answer over time", async () => {
  const { missionOnly } = await import("./rbdMission.js");
  assert.equal(missionOnly({ valid: true, can_calculate: true, mission_counts: ["landings"],
    needs_rate: [{ id: "b1", label: "Brake 1", from: "landings", to: "hours" }] }), "landings");
  assert.equal(missionOnly({ valid: true, can_calculate: true, needs_rate: [] }), "");
  assert.equal(missionOnly({ valid: true, mission_counts: ["landings"] }), "");
  assert.equal(missionOnly(null), "");
});

test("the phases pane says a common-cause group stops the mission before any phase is typed", () => {
  assert.equal(phasesCcfNote([]), "");
  assert.equal(phasesCcfNote([{ members: ["a"] }]), "");
  assert.match(phasesCcfNote([{ members: ["a", "b"] }]), /^This diagram has 1 common-cause group, .* while it's there; the phases are kept\.$/);
  assert.match(phasesCcfNote([{ members: ["a", "b"] }, { members: ["c", "d"] }]), /^This diagram has 2 common-cause groups, .* while they're there/);
});

test("Input and Output a network doesn't use are left out of the drawing", async () => {
  const { idleEnds, pointChoices, terminalOptions } = await import("./rbdMission.js");
  const nodes = [{ id: "input", type: "input" }, { id: "a", type: "component", data: { label: "Line a" } },
    { id: "S", type: "knode", data: { n: 1, label: "S" } }, { id: "H", type: "knode", data: { n: 1, label: "H" } }, { id: "output", type: "output" }];
  const edges = [{ source: "S", target: "a" }, { source: "a", target: "H" }];
  const of = (network, more = {}) => ({ nodes, edges, network, ...more });
  assert.deepEqual(idleEnds(of({ source: "S", target: "H" })), ["input", "output"]);
  assert.deepEqual(idleEnds(of({ terminals: "all" })), ["input", "output"]);
  // One the question is about, one with a line to it, and both on a canvas with nothing else yet, are drawn.
  assert.deepEqual(idleEnds(of({ source: "input", target: "H" })), ["output"]);
  assert.deepEqual(idleEnds(of({ terminals: "all" }, { edges: [...edges, { source: "H", target: "output" }] })), ["input"]);
  assert.deepEqual(idleEnds(of({ terminals: "all" }, { nodes: [nodes[0], nodes[4]], edges: [] })), []);
  assert.deepEqual(idleEnds(of(undefined)), []); // a block diagram always has both
  // From and To list the points first, then the lines.
  const g = of({ source: "S", target: "H" });
  assert.deepEqual(pointChoices(terminalOptions(nodes, edges), g, ["S", "H"]).map((o) => o.label), ["S", "H", "Line a"]);
});

test("a network asks about two points, every point or a chosen few", async () => {
  const { askNetwork, askedPoints, connectedWords, networkPoints } = await import("./rbdMission.js");
  const z = ["Z1", "Z2", "Z3"].map((id) => ({ id, type: "knode", data: { n: 1, label: id } }));
  const lines = ["a", "b"].map((id) => ({ id, type: "component", data: { label: id } }));
  const nodes = [{ id: "input", type: "input" }, { id: "output", type: "output" }, ...z, ...lines];
  const edges = [["Z1", "a"], ["a", "Z2"], ["Z2", "b"], ["b", "Z3"]].map(([source, target]) => ({ source, target }));
  const of = (network, more = {}) => ({ nodes, edges, network, ...more });
  assert.deepEqual([{}, { terminals: "all" }, { terminals: ["Z1", "Z2"] }, { terminals: [] }].map((n) => askedPoints(of(n))), ["two", "all", "some", "some"]);
  // Every junction, never a line, and Input and Output only once they're wired in to something else.
  assert.deepEqual(networkPoints(of({ terminals: "all" })), ["Z1", "Z2", "Z3"]);
  assert.deepEqual(networkPoints(of({ terminals: "all" }, { edges: [...edges, { source: "input", target: "a" }] })), ["input", "Z1", "Z2", "Z3"]);
  assert.deepEqual(networkPoints(of({ terminals: "all" }, { edges: [...edges, { source: "input", target: "Z1" }] })), ["Z1", "Z2", "Z3"]);
  assert.deepEqual(networkPoints(of({ terminals: ["Z1", "gone", "Z3"] })), ["Z1", "Z3"]);
  assert.equal(networkGap(of({ terminals: "all" })), null);
  assert.equal(networkGap(of({ terminals: "all" }, { edges: edges.slice(0, 3) })), "not_connected");
  assert.equal(networkGap(of({ terminals: ["Z1"] })), "few_points");
  // Changing the question keeps From and To, and "some" starts from what was asked.
  const two = { source: "Z1", target: "Z3" };
  assert.deepEqual(askNetwork(of(two), "all"), { ...two, terminals: "all" });
  assert.deepEqual(askNetwork(of({ ...two, terminals: "all" }), "some"), { ...two, terminals: ["Z1", "Z2", "Z3"] });
  assert.deepEqual(askNetwork(of({ ...two, terminals: "all" }), "two"), two);
  const { pointChoices, terminalOptions } = await import("./rbdMission.js");
  assert.deepEqual(pointChoices(terminalOptions(nodes, edges), of({})).map((o) => o.value), ["Z1", "Z2", "Z3", "a", "b"]);
  assert.equal(connectedWords(["A", "B"]), "A to B connected");
  assert.equal(connectedWords(["Z1", "Z2", "Z3"]), "Z1, Z2 and Z3 all connected");
  assert.equal(connectedWords("abcdefg".split("")), "all 7 points connected");
});

test("a network's blocks are listed by what each would add, and a server without gains keeps its order", () => {
  const rows = [{ id: "ch", birnbaum: 0.067, improvement: 0.00329 }, { id: "ah", birnbaum: 0.05, improvement: 0.0034 }];
  assert.deepEqual(networkRows(rows).map((r) => r.id), ["ah", "ch"]);
  assert.deepEqual(networkRows(rows.map(({ id, birnbaum }) => ({ id, birnbaum }))).map((r) => r.id), ["ch", "ah"]);
  assert.deepEqual(networkRows(null), []);
});
