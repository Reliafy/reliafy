import { test } from "node:test";
import assert from "node:assert/strict";
import { buildDisplay } from "./assetTree.js";
import {
  BLOCK_STATES, MAX_PHASES, covKey, ruleKey, isCovRow, isRuleRow, covStatus, ruleText, ruleState, phaseSettingsText, answerText, leaveOut, placeholderTitle, placeholderTone, placeholderWarning, blockState, fadedIn, withBlockState, changedPhases, cleanPhases, completesText, editablePhase, feedsText, graftMissions, isMissionRow,
  isPhaseRow, latestOnly, lengthText, missionKey, missionParam, missionRowActions, movePhase, newPhase, parseMissionParam, phaseCompletes,
  phaseCovariates, phaseKey, phaseLengthText, phaseLine, phaseNeeds, phaseOfText, phasesText, positionMissionActions, rollupText, startText, typed,
  withBlockValue, withNewPhase, withoutPhase, withValue, modelsChangedText, weakestParts,
} from "./explorerMissions.js";

const DATA = {
  positions: [
    { id: "drone", name: "Survey drone", parent_id: null },
    { id: "gimbal", name: "Gimbal", parent_id: "drone" },
    { id: "battery", name: "Battery", parent_id: "drone" },
    { id: "arm", name: "Arm", parent_id: "drone" },
    { id: "arm-motor", name: "Arm motor", parent_id: "arm" },
  ],
  locations: [], spares: [], unhomed: [],
};
const RBD = { id: "r1", name: "Drone RBD", unit: "Hours", repairable: false, network: false };
const LINKS = [
  { position_id: "drone", link_id: "l1", in_use: true, rbd: RBD, missions: [
    { id: "m1", name: "Corridor inspection", phases: 3, phase_names: ["Take-off", "Transit", "Landing"], phase_durations: [0.25, 1, 0.25], duration: 1.5, unit: "Hours",
      result: { reliability: 0.9821, method: "exact" } },
    { id: "m2", name: "Survey grid", phases: 0, phase_names: [], duration: 0, unit: "Hours" },
  ] },
  { position_id: "gimbal", link_id: "l2", in_use: true, rbd: { ...RBD, id: "r2", name: "Gimbal RBD" }, missions: [] },
];

test("missions hang under their own position, never a parent's", () => {
  const d = graftMissions(buildDisplay(DATA, "positions"), LINKS);
  const drone = d.rows.get("drone");
  assert.deepEqual(drone.kids.slice(0, 2), [missionKey("r1", "m1"), missionKey("r1", "m2")]);
  assert.ok(isMissionRow(d.rows.get(missionKey("r1", "m1"))));
  assert.equal(d.rows.get(missionKey("r1", "m1")).ref.position_id, "drone");
  assert.equal(rollupText(drone, true), "2 missions · Add a mission");
  assert.equal(rollupText(d.rows.get("gimbal"), true), "No missions yet · Add a mission");
  assert.equal(rollupText(d.rows.get("battery"), true), "No missions yet · needs a life model or positions inside");
  assert.equal(rollupText(d.rows.get("arm"), true), "No missions yet · Add a mission");
  assert.equal(rollupText(d.rows.get("battery"), false), "No missions yet · needs a life model or positions inside");
  // Closed, a parent with no RBD still says a mission can be added (it's built from what's inside).
  assert.equal(rollupText(d.rows.get("arm"), false), "No missions yet · Add a mission");
  // A leaf with a model in use can have one too (one block).
  const withModel = graftMissions(buildDisplay(DATA, "positions"), LINKS, ["battery"]);
  assert.equal(rollupText(withModel.rows.get("battery"), false), "No missions yet · Add a mission");
  assert.ok(!d.rows.get("gimbal").kids.some((k) => k.startsWith("MS:")));
});

test("the pane's address names the RBD and the mission", () => {
  assert.equal(missionParam("abc", "m1"), "abc:m1");
  assert.deepEqual(parseMissionParam("abc:m1"), { rbdId: "abc", missionId: "m1" });
  assert.equal(parseMissionParam("abc"), null);
  assert.equal(parseMissionParam(":m1"), null);
});

test("a mission row's cells in words", () => {
  const [m1, m2] = LINKS[0].missions;
  assert.equal(phasesText(m1), "3 phases: Take-off, Transit, Landing");
  assert.equal(phasesText(m2), "No phases yet");
  assert.equal(lengthText(1.5, "Hours"), "1.5 hours");
  assert.equal(lengthText(1, "Hours"), "1 hour");
  assert.equal(completesText(m1), "98.21%"); // four significant figures from 90% up (FLT-J08)
  assert.equal(completesText(m2), "—");
  assert.equal(completesText({ result: { reliability: null, through: { phase: "Take-off", reliability: 0.999 } } }),
    "Waiting · 99.90% to Take-off");
});

test("the parts level with the weakest are named with it, each with its share", () => {
  const drivers = [{ label: "Transmission", share: 0.302 }, { label: "Engine", share: 0.301 }, { label: "Pump", share: 0.22 }];
  assert.deepEqual(weakestParts({ weakest: drivers[0], drivers }).map((d) => d.label), ["Transmission", "Engine"]);
  assert.deepEqual(weakestParts({ weakest: drivers[2], drivers: [drivers[2]] }).map((d) => d.label), ["Pump"]);
  assert.deepEqual(weakestParts({ weakest: drivers[0] }).map((d) => d.label), ["Transmission"]);
  assert.deepEqual(weakestParts(null), []);
});

test("a position's actions: Add a mission (an RBD of its own), wherever one can be built", () => {
  const d = graftMissions(buildDisplay(DATA, "positions"), LINKS);
  assert.deepEqual(positionMissionActions(d.rows.get("drone")).map((a) => a.id), ["mission-new", "mission-open-rbd:r1", "mission-redundancy"]);
  // No RBD yet, but positions inside: Add a mission builds its RBD from them.
  const arm = positionMissionActions(d.rows.get("arm"));
  assert.deepEqual(arm.map((a) => a.id), ["mission-new", "mission-build-rbd", "mission-redundancy"]);
  assert.equal(arm[0].disabled, undefined);
  // A leaf with no RBD: nothing to build from, so it says what to do.
  const [leaf] = positionMissionActions(d.rows.get("battery"));
  assert.equal(leaf.disabled, true);
  assert.match(leaf.reason, /Give it a life model/);
  // With a model in use, a leaf gets Add a mission: one block, its own model.
  const modelled = graftMissions(buildDisplay(DATA, "positions"), LINKS, ["battery"]);
  assert.deepEqual(positionMissionActions(modelled.rows.get("battery")).map((a) => [a.id, !!a.disabled]),
    [["mission-new", false], ["mission-build-rbd", false]]);
  // A leaf with only a repairable RBD can't fly one.
  const rep = graftMissions(buildDisplay(DATA, "positions"), [{ ...LINKS[1], rbd: { ...RBD, repairable: true } }]);
  const [add] = positionMissionActions(rep.rows.get("gimbal"));
  assert.equal(add.disabled, true);
  // A leaf with a non-repairable RBD starts from a copy of it.
  assert.equal(positionMissionActions(d.rows.get("gimbal"))[0].id, "mission-new");
  // View only: greyed with the reason.
  assert.equal(positionMissionActions(d.rows.get("drone"), { viewOnly: "View only." })[0].disabled, true);
});

test("a mission's own RBD hangs its one mission under the position, and isn't offered to open as the position's", () => {
  const own = { position_id: "arm", link_id: null, in_use: false,
    rbd: { ...RBD, id: "r9", name: "Arm — Lift", mission_rbd: true },
    missions: [{ id: "mission", name: "Lift", phases: 0, phase_names: [], duration: 0, unit: "Hours" }] };
  const d = graftMissions(buildDisplay(DATA, "positions"), [...LINKS, own]);
  const arm = d.rows.get("arm");
  assert.equal(arm.kids[0], missionKey("r9", "mission"));
  assert.equal(rollupText(arm, true), "1 mission · Add a mission");
  assert.deepEqual(positionMissionActions(arm).map((a) => a.id), ["mission-new", "mission-build-rbd", "mission-redundancy"]);
  const acts = missionRowActions(d.rows.get(missionKey("r9", "mission")));
  assert.equal(acts.find((a) => a.id === "mission-rbd").label, "Open its RBD");
});

test("each block's state in a phase: working by default, standby or not needed, one at a time", () => {
  let phase = { name: "Cruise", not_needed: ["c"], standby: [] };
  assert.equal(blockState(phase, "a"), "working");
  assert.equal(blockState(phase, "c"), "off");
  phase = { ...phase, ...withBlockState(phase, "c", "standby") };
  assert.deepEqual([phase.standby, phase.not_needed], [["c"], []]);
  assert.equal(blockState(phase, "c"), "standby");
  phase = { ...phase, ...withBlockState(phase, "c", "working") };
  assert.deepEqual([phase.standby, phase.not_needed], [[], []]);
  assert.deepEqual(BLOCK_STATES.map((x) => x.label), ["Working", "Standby", "Guaranteed working", "Not needed"]);
  // Guaranteed working, and a warm standby's dormancy (kept with standby only).
  phase = { ...phase, ...withBlockState(phase, "c", "guaranteed") };
  assert.equal(blockState(phase, "c"), "guaranteed");
  phase = { ...phase, ...withBlockState(phase, "c", "standby", 0.2) };
  assert.deepEqual([phase.standby, phase.guaranteed, phase.dormancy], [["c"], [], { c: 0.2 }]);
  phase = { ...phase, ...withBlockState(phase, "c", "off") };
  assert.deepEqual([phase.not_needed, phase.dormancy], [["c"], {}]);
  const kept = cleanPhases([editablePhase({ name: "B", duration: 1, guaranteed: ["b"], standby: ["c"], dormancy: { c: 0.5, b: 0.3 } })],
    { blocks: [{ id: "b" }, { id: "c" }] }).phases[0];
  assert.deepEqual(kept, { name: "B", duration: 1, standby: ["c"], guaranteed: ["b"], dormancy: { c: 0.5 } });
  assert.deepEqual([...fadedIn({ not_needed: ["a"], standby: ["b"] })], ["a", "b"]);
  // Saved: blocks no longer in the RBD dropped; a block in both lists is not needed.
  const { phases } = cleanPhases([editablePhase({ name: "A", duration: 1, standby: ["b", "gone", "c"], not_needed: ["c"] })],
    { blocks: [{ id: "b" }, { id: "c" }] });
  assert.deepEqual(phases[0], { name: "A", duration: 1, not_needed: ["c"], standby: ["b"] });
  assert.equal(phaseLine({ standby: ["b"] }, { blocks: [{ id: "b", label: "Pump B" }] }), "Every block working or standing by · Pump B on standby");
});

const ROWS = [
  { name: "Radial load", role: "use", unit: "lbf", diagram: null, blocks: [
    { id: "i", label: "Input bearing", key: "F_R", own: null, default: null },
    { id: "o", label: "Output bearing", key: "F_R", own: null, default: null }] },
  { name: "Operating speed", role: "use", unit: "rpm", diagram: 1800, blocks: [
    { id: "i", label: "Input bearing", key: "n", own: null, default: null },
    { id: "o", label: "Output bearing", key: "n", own: 900, default: null }] },
  { name: "Bearing operating temperature", role: "environment", unit: "°C", diagram: null, blocks: [
    { id: "i", label: "Input bearing", key: "T_O", own: null, default: 60 }] },
];

test("a value set once for the phase reaches every block; a block can override it", () => {
  let phase = withValue({ name: "Climb" }, "Radial load", "1000");
  phase = withBlockValue(phase, "o", "F_R", "1500");
  const [radial, speed, temp] = phaseCovariates(ROWS, phase);
  assert.deepEqual(radial.blocks.map((b) => [b.used, b.source]), [["1000", "phase"], ["1500", "override"]]);
  assert.deepEqual(radial.missing, []);
  assert.deepEqual(speed.blocks.map((b) => [b.used, b.source]), [[1800, "diagram"], [900, "own"]]);
  assert.deepEqual(temp.blocks.map((b) => b.source), ["default"]);
  assert.equal(feedsText(radial), "Feeds Input bearing and Output bearing (2 blocks)");
  // The phase's value beats a block's own value in the RBD (#1126); only a phase override beats it.
  const [, fast] = phaseCovariates(ROWS, withValue({ name: "Climb" }, "Operating speed", "3600"));
  assert.deepEqual(fast.blocks.map((b) => [b.used, b.source]), [["3600", "phase"], ["3600", "phase"]]);
  // A value saved under another name the row is known by still counts.
  const [renamed] = phaseCovariates([{ ...ROWS[0], name: "F_R", aliases: ["F_R", "Radial load"] }],
    withValue({ name: "Climb" }, "Radial load", "800"));
  assert.equal(renamed.value, "800");
});

test("a missing value says which blocks need it", () => {
  const rows = phaseCovariates(ROWS, { name: "Cruise" });
  assert.deepEqual(rows[0].missing, ["Input bearing", "Output bearing"]);
  assert.deepEqual(phaseNeeds(rows), ["Input bearing", "Output bearing"]);
  // Blank takes a value off again.
  const back = withBlockValue(withBlockValue({}, "o", "F_R", "5"), "o", "F_R", "");
  assert.deepEqual(back.block_values, {});
  assert.deepEqual(withValue({ values: { a: 1 } }, "a", " ").values, {});
});

test("phases are cleaned for saving, and moved", () => {
  const rows = [editablePhase({ name: " Take-off ", duration: "0.1", votes: { k1: "4" }, values: { "Air temp": "35", Site: "north" },
    block_values: { m3: { temp_C: "50" }, gone: { x: 1 } }, not_needed: ["cam", "gone"] }), editablePhase({ name: "", duration: "" })];
  const { phases, errors } = cleanPhases(rows, { blocks: [{ id: "cam" }, { id: "m3" }], votes: [{ id: "k1" }] });
  assert.deepEqual(phases[0], { name: "Take-off", duration: 0.1, not_needed: ["cam"], votes: { k1: 4 },
    values: { "Air temp": 35, Site: "north" }, block_values: { m3: { temp_C: 50 } } });
  assert.deepEqual(errors, ["Phase 2 needs a name.", "Phase 2 needs a duration of 0 or more."]);
  assert.deepEqual(movePhase(["a", "b", "c"], 0, 1), ["b", "a", "c"]);
  assert.deepEqual(movePhase(["a", "b"], 0, -1), ["a", "b"]);
  assert.equal(typed(" 12 "), 12);
  assert.equal(typed(""), null);
});

test("a phase's line and the answer in words", () => {
  const blocks = [{ id: "cam", label: "Camera" }];
  const votes = [{ id: "k1", label: "Motors", inputs: 6 }];
  assert.equal(phaseLine({ not_needed: ["cam"], votes: { k1: 4 }, values: { a: 1 } }, { blocks, votes }),
    "Doesn't need Camera · Motors: 4 of 6 · 1 value set");
  assert.equal(answerText({ reliability: 0.95, riskiest: { name: "Survey" }, phases: [{}, {}] }), "");
  assert.equal(answerText({ reliability: null, through: { phase: "Take-off", reliability: 0.999 },
    phases: [{ name: "Take-off" }, { name: "Cruise", waiting: true }] }),
  "Worked out to the end of Take-off (99.90% still going); Cruise needs values first.");
  assert.equal(phaseCompletes({ conditional_failure: 0.25 }), 0.75);
  assert.equal(phaseCompletes({ waiting: true }), null);
});

test("a result resting on placeholders says so first, with the figure without them", () => {
  const result = { reliability: 0.7366, blocks: 5, riskiest: { name: "Run" }, phases: [{}, {}],
    placeholders: [{ id: "b", label: "Battery" }, { id: "c", label: "Control panel" }, { id: "f", label: "Fuel system" }],
    without_placeholders: { reliability: 0.99431 } };
  const ph = placeholderWarning(result);
  assert.equal(ph.count, "3 of 5 blocks have no model");
  assert.equal(ph.list, "Battery, Control panel and Fuel system");
  assert.equal(ph.without, 0.99431);
  // Three of five: most of the answer rests on placeholders, so it says so first.
  assert.equal(ph.mostly, true);
  assert.equal(answerText(result),
    "Not a real figure: 3 of 5 blocks have no model, so most of this answer rests on invented lives.");
  assert.equal(answerText({ ...result, placeholders: result.placeholders.slice(0, 1) }),
    "Not a real figure yet: 1 of 5 blocks have no model; a placeholder stands in for it.");
  // A list row's kept result: labels and the number.
  const kept = { reliability: 0.7366, placeholders: ["Battery"], without_placeholders: 0.99431 };
  assert.equal(placeholderWarning(kept).count, "1 block has no model");
  assert.equal(placeholderTitle(kept), "Not a real figure: Battery has no model, so a placeholder stands in. Without it: 99.43%.");
  // Nothing to say with a model on every block, or once they're all left out.
  assert.equal(placeholderWarning({ reliability: 0.95, placeholders: [], blocks: 2 }), null);
  assert.equal(placeholderTitle({ reliability: 0.95 }), "");
  // No block with a model: no figure without them.
  const none = placeholderWarning({ reliability: 0.8, blocks: 2, placeholders: [{ id: "a", label: "A" }, { id: "b", label: "B" }], without_placeholders: null });
  assert.equal(none.count, "none of the 2 blocks has a model");
  assert.equal(none.without, null);
});

test("placeholders inside sub-systems are counted, and a sub-system of them is no block with a model", () => {
  // The quadcopter: Comms and five sub-systems, all 27 basic blocks placeholders.
  const result = { reliability: 0.509, blocks: 6, phases: [{}],
    placeholders: ["Airframe", "Comms", "Flight control", "Payload gimbal", "Power", "Propulsion"].map((l) => ({ id: l, label: l })),
    placeholder_blocks: { basic: 27, placeholders: 27, nested: true, mostly: true }, without_placeholders: null };
  const ph = placeholderWarning(result);
  assert.equal(ph.count, "27 of 27 basic blocks are placeholders");
  assert.equal(ph.mostly, true);
  assert.equal(ph.without, null);
  assert.equal(ph.canLeaveOut, false); // leaving all six out would leave nothing
  assert.equal(placeholderTone(result), "danger");
  assert.match(answerText(result), /^Not a real figure: 27 of 27 basic blocks are placeholders, so most of this answer rests on invented lives\./);
  assert.match(placeholderTitle(result), /^Not a real figure: 27 of 27 basic blocks are placeholders\. Airframe, /);
  // A sub-system with only some placeholders inside is said too.
  const partly = placeholderWarning({ reliability: 0.9, blocks: 3, placeholders: [], partly_placeholders: [{ id: "p", label: "Propulsion" }],
    placeholder_blocks: { basic: 6, placeholders: 2, nested: true, mostly: false } });
  assert.equal(partly.n, 0);
  assert.equal(partly.count, "2 of 6 basic blocks are placeholders");
  assert.equal(placeholderTone({ reliability: 0.9, blocks: 4, placeholders: [{ id: "a", label: "A" }] }), "warning");
});

test("leaving placeholders out marks them Not needed in every phase, whatever they were", () => {
  const rows = [{ key: "1", name: "Start", standby: ["b"], not_needed: [] }, { key: "2", name: "Run", standby: [], not_needed: ["c"] }];
  const out = leaveOut(rows, ["b", "c"]);
  assert.deepEqual(out.map((r) => [r.standby, r.not_needed]), [[[], ["b", "c"]], [[], ["b", "c"]]]);
  assert.equal(out[0].name, "Start");
  assert.deepEqual(rows[0].standby, ["b"]); // the rows given are left as they were
});

test("a mission's phases hang under it in the tree, in order", () => {
  const d = graftMissions(buildDisplay(DATA, "positions"), LINKS);
  const m1 = d.rows.get(missionKey("r1", "m1"));
  assert.deepEqual(m1.kids, [phaseKey("r1", "m1", 0), phaseKey("r1", "m1", 1), phaseKey("r1", "m1", 2)]);
  const p2 = d.rows.get(phaseKey("r1", "m1", 1));
  assert.equal(p2.ref.name, "Transit");
  assert.equal(p2.parent, m1.key);
  assert.equal(p2.depth, m1.depth + 1);
  assert.equal(p2.ref.position_id, "drone");
  assert.ok(isPhaseRow(p2) && isMissionRow(p2) && !isPhaseRow(m1));
  assert.equal(phaseOfText(p2.ref.phase), "Phase 2 of 3");
  // Each phase's own length, in its mission's unit; together they're the mission's.
  const lengths = m1.kids.map((k) => phaseLengthText(d.rows.get(k).ref.phase, m1.ref.mission.unit));
  assert.deepEqual(lengths, ["0.25 hours", "1 hour", "0.25 hours"]);
  assert.equal(m1.kids.reduce((n, k) => n + d.rows.get(k).ref.phase.duration, 0), m1.ref.mission.duration);
  // A read with no lengths (an older server): the cell is left blank, never a made-up 0.
  const old = graftMissions(buildDisplay(DATA, "positions"), [{ ...LINKS[0], missions: [{ ...LINKS[0].missions[0], phase_durations: undefined }] }]);
  assert.equal(old.rows.get(phaseKey("r1", "m1", 0)).ref.phase.duration, null);
  assert.equal(phaseLengthText(old.rows.get(phaseKey("r1", "m1", 0)).ref.phase, "Hours"), "");
  assert.deepEqual(d.rows.get(missionKey("r1", "m2")).kids, []); // no phases yet
  // The position's counts are its missions', not their phases.
  assert.equal(rollupText(d.rows.get("drone"), true), "2 missions · Add a mission");
});

test("menus: a mission's starts with Add a phase; a phase's opens, moves and deletes it", () => {
  const d = graftMissions(buildDisplay(DATA, "positions"), LINKS);
  const ids = (k, o) => missionRowActions(d.rows.get(k), o).map((a) => a.id || "—");
  assert.deepEqual(ids(missionKey("r1", "m1")), ["mission-phase-add", "—", "mission-open", "mission-rbd", "mission-delete"]);
  const full = { ...d.rows.get(missionKey("r1", "m1")), ref: { ...d.rows.get(missionKey("r1", "m1")).ref, mission: { phases: MAX_PHASES } } };
  assert.equal(missionRowActions(full)[0].disabled, true);
  assert.deepEqual(ids(phaseKey("r1", "m1", 1)), ["mission-rule-add", "—", "mission-phase-open", "mission-phase-earlier", "mission-phase-later", "mission-phase-delete"]);
  const first = missionRowActions(d.rows.get(phaseKey("r1", "m1", 0))).slice(2);
  const last = missionRowActions(d.rows.get(phaseKey("r1", "m1", 2))).slice(2);
  assert.deepEqual(first.map((a) => a.label), ["Open", "Move earlier", "Move later", "Delete…"]);
  assert.equal(first[1].disabled, true);
  assert.equal(first[2].disabled, undefined);
  assert.equal(last[2].disabled, true);
  assert.equal(last.at(-1).danger, true);
  // View only: the changes greyed with the reason; Open… stays.
  const vo = missionRowActions(d.rows.get(phaseKey("r1", "m1", 1)), { viewOnly: "View only." }).filter((a) => !a.separator);
  assert.deepEqual(vo.map((a) => !!a.disabled), [true, false, true, true, true]);
  assert.equal(missionRowActions(d.rows.get(missionKey("r1", "m1")), { viewOnly: "View only." })[0].reason, "View only.");
  // A position's menu starts with Add a mission.
  assert.equal(positionMissionActions(d.rows.get("drone"))[0].label, "Add a mission");
});

test("phases changed from the tree: added at the end, moved, taken out, saved as the pane saves them", () => {
  const detail = {
    mission: { phases: [{ name: "Take-off", duration: 0.1 }, { name: "Phase 2", duration: 1 }, { name: "Landing", duration: 0.2, not_needed: ["b1"] }] },
    blocks: [{ id: "b1", label: "Camera" }], votes: [],
  };
  const added = changedPhases(detail, withNewPhase);
  assert.deepEqual(added.errors, []);
  // "Phase 4", the next free name; a duration of 0 until it's given one.
  assert.deepEqual(added.phases.at(-1), { name: "Phase 4", duration: 0 });
  assert.equal(added.phases.length, 4);
  assert.deepEqual(changedPhases(detail, (rows) => movePhase(rows, 2, -1)).phases.map((p) => p.name), ["Take-off", "Landing", "Phase 2"]);
  const gone = changedPhases(detail, (rows) => withoutPhase(rows, 0)).phases;
  assert.deepEqual(gone.map((p) => p.name), ["Phase 2", "Landing"]);
  assert.deepEqual(gone[1].not_needed, ["b1"]); // what else a phase has is kept
  // A new phase's name skips one already taken.
  assert.equal(newPhase(1, [{ name: "phase 2" }]).name, "Phase 3");
  assert.equal(newPhase(0).name, "Phase 1");
});

test("of two reads out at once, only the one asked for last is used", () => {
  const asked = latestOnly();
  const first = asked();
  assert.equal(first(), true); // alone, its answer is used
  // A mission is saved (one read), then its result is worked out (another): the first read's
  // answer, whenever it comes, is dropped; the second's is the table's.
  const second = asked();
  assert.equal(first(), false);
  assert.equal(second(), true);
  // Each table has its own count.
  assert.equal(latestOnly()()(), true);
  assert.equal(second(), true);
});

test("a leaf whose model can't be a block says so; a chance past 99.99% isn't a string of nines", async () => {
  const { graftMissions: graft, rollupText: roll, pct: p, phaseLine: line, positionMissionActions: acts } = await import("./explorerMissions.js");
  const display = { rows: new Map([["a", { key: "a", type: "pos", parent: null, kids: [], depth: 0, ref: { name: "Pump 1" } }]]) };
  const d = graft(display, [], [], ["a"]);
  assert.equal(roll(d.rows.get("a"), true), "No missions yet · its model can't be a block");
  assert.match(acts(d.rows.get("a"))[0].reason, /can't be a block/);
  assert.equal(p(0.99999985), "> 99.99%");
  assert.equal(p(1.5e-7), "< 0.01%");
  assert.equal(p(1), "100%");
  assert.equal(p(0.9), "90%");
  assert.equal(line({}, { blocks: [] }), "Every block in use, wired as in the RBD");
});

// ---- under each phase: covariates (automatic) and node status rules (by hand) --------------------

const TREE_LINK = (covariates, settings) => [{
  position_id: "drone", link_id: "l1", rbd: { id: "r1", name: "Drone RBD", unit: "Hours" },
  missions: [{
    id: "m1", name: "Survey", phases: 2, phase_names: ["Take-off", "Cruise"], phase_durations: [0.1, 2], duration: 2.1, unit: "Hours",
    blocks: [{ id: "a", label: "Motor" }, { id: "b", label: "Camera" }],
    covariates, phase_settings: settings,
    result: { reliability: 0.95, phases: [{ name: "Take-off", conditional_failure: 0.01, reliability_at_end: 0.99 }, { name: "Cruise", waiting: true }] },
  }],
}];

test("a covariate row hangs under every phase for each covariate the RBD's models leave open", () => {
  const none = graftMissions(buildDisplay(DATA, "positions"), TREE_LINK([], [{ covariates: [], rules: [] }, { covariates: [], rules: [] }]));
  assert.deepEqual(none.rows.get(phaseKey("r1", "m1", 0)).kids, []);
  // A PH block added to the RBD: its covariate under both phases, nothing typed by hand.
  const cov = { name: "Air temperature", role: "environment", unit: "°C", kind: "number", feeds: ["Motor"] };
  const d = graftMissions(buildDisplay(DATA, "positions"), TREE_LINK([cov], [
    { covariates: [{ name: "Air temperature", value: 35, used: 35, source: "phase", missing: [] }], rules: [] },
    { covariates: [{ name: "Air temperature", value: null, used: null, source: null, missing: ["Motor"] }], rules: [] },
  ]));
  for (const i of [0, 1]) assert.deepEqual(d.rows.get(phaseKey("r1", "m1", i)).kids, [covKey("r1", "m1", i, "Air temperature")]);
  const set = d.rows.get(covKey("r1", "m1", 0, "Air temperature"));
  assert.equal(set.type, "mcov");
  assert.ok(isMissionRow(set) && isCovRow(set));
  assert.deepEqual(covStatus(set.ref.cov), { text: "35 °C", flag: null, title: "Set for this phase" });
  const unset = d.rows.get(covKey("r1", "m1", 1, "Air temperature"));
  assert.equal(covStatus(unset.ref.cov).flag, "needs");
  assert.equal(covStatus({ value: null, used: 20, unit: "%", source: "default", missing: [] }).text, "Not set · uses 20%");
  // Its menu sets or clears the value; nothing deletes it (it comes from the RBD).
  assert.deepEqual(missionRowActions(set).map((a) => a.id), ["mission-cov-set", "mission-cov-clear"]);
  assert.equal(missionRowActions(unset)[1].disabled, true);
  // The phase knows its own result, and what's set.
  const p0 = d.rows.get(phaseKey("r1", "m1", 0)).ref;
  assert.equal(p0.result.completes, 0.99);
  assert.equal(d.rows.get(phaseKey("r1", "m1", 1)).ref.result.waiting, true);
  assert.equal(phaseSettingsText(p0.settings), "1 of 1 covariate set · Every block working");
});

test("node status rules: a row each, after the covariates; edit and delete from the menu", () => {
  const d = graftMissions(buildDisplay(DATA, "positions"), TREE_LINK([], [
    { covariates: [], rules: [{ block: "b", label: "Camera", state: "standby", dormancy: 0.2 }, { block: "a", label: "Motor", state: "guaranteed" }] },
    { covariates: [], rules: [{ block: "b", label: "Camera", state: "not_needed" }] },
  ]));
  assert.deepEqual(d.rows.get(phaseKey("r1", "m1", 0)).kids, [ruleKey("r1", "m1", 0, "b"), ruleKey("r1", "m1", 0, "a")]);
  const r = d.rows.get(ruleKey("r1", "m1", 0, "b"));
  assert.ok(isRuleRow(r));
  assert.equal(ruleText(r.ref.rule), "Standby (warm, ages at 20%)");
  assert.equal(ruleText(d.rows.get(ruleKey("r1", "m1", 0, "a")).ref.rule), "Guaranteed working");
  assert.equal(ruleText(d.rows.get(ruleKey("r1", "m1", 1, "b")).ref.rule), "Not needed");
  assert.deepEqual(missionRowActions(r).map((a) => a.id), ["mission-rule-edit", "mission-rule-delete"]);
  assert.equal(phaseSettingsText(d.rows.get(phaseKey("r1", "m1", 0)).ref.settings), "2 node status rules");
  // A phase's menu adds one (greyed when the RBD has no blocks).
  assert.equal(missionRowActions(d.rows.get(phaseKey("r1", "m1", 0)))[0].id, "mission-rule-add");
  // Saving a rule goes through the same phase lists the builder edits.
  const phase = { name: "Take-off", duration: 0.1 };
  const changed = { ...phase, ...withBlockState(phase, "b", ruleState("not_needed")) };
  assert.deepEqual(changed.not_needed, ["b"]);
});

// ---- a covariate that follows a schedule within a phase (#372) ----
test("a phase's schedule is kept, typed as it is and said in words", async () => {
  const { isSchedule, typed, covValueText, cleanPhases, withValue, covStatus } = await import("./explorerMissions.js");
  const sched = { expression: "100 if t % 24 < 16 else 40" };
  assert.equal(isSchedule(sched), true);
  assert.equal(isSchedule(80), false);
  assert.equal(typed(sched), sched);
  assert.equal(covValueText(sched, "%"), "follows 100 if t % 24 < 16 else 40");
  assert.equal(covValueText({ table: [{ t: 0, value: "a" }, { t: 5, value: "b" }], period: 10 }), "follows a table of 2 steps, repeating every 10");
  const { phases, errors } = cleanPhases([withValue({ name: "Run", duration: 48 }, "flow", sched)]);
  assert.deepEqual(errors, []);
  assert.deepEqual(phases[0].values, { flow: sched });
  assert.equal(covStatus({ value: sched, unit: "%" }).text, "follows 100 if t % 24 < 16 else 40");
});

test("a standby block's chance of starting rides with its state (A18)", () => {
  let phase = { name: "Duty", duration: 500 };
  phase = { ...phase, ...withBlockState(phase, "b", "standby", 0.1, 0.95) };
  assert.deepEqual(phase.standby, ["b"]);
  assert.deepEqual(phase.start_probability, { b: 0.95 });
  assert.equal(ruleText({ state: "standby", dormancy: 0.1, start_probability: 0.95 }), "Standby (warm, ages at 10%; starts 95%)");
  assert.equal(ruleText({ state: "standby", dormancy: 0, start_probability: 1 }), "Standby (cold)");
  // Always starting is the default, so not stored; another state drops it.
  assert.deepEqual(withBlockState(phase, "b", "standby", 0, 1).start_probability, {});
  assert.deepEqual(withBlockState(phase, "b", "working").start_probability, {});
  const { phases } = cleanPhases([{ ...editablePhase({ ...phase, models: { a: { distribution_id: "exponential", params: [] } } }) }],
    { blocks: [{ id: "a" }, { id: "b" }], votes: [] });
  assert.deepEqual(phases[0].start_probability, { b: 0.95 });
  assert.equal(phases[0].models.a.distribution_id, "exponential");
});

test("the roll-up over the tab counts the missions below at every depth, and how many are worked out", async () => {
  const { headRollupText } = await import("./explorerMissions.js");
  const links = [
    ...LINKS,
    { position_id: "arm-motor", link_id: "l3", in_use: true, rbd: { ...RBD, id: "r3", name: "Motor RBD" }, missions: [
      { id: "m3", name: "Hover test", phases: 1, phase_names: ["Hover"], phase_durations: [0.5], duration: 0.5, unit: "Hours",
        result: { reliability: 0.99, method: "exact" } },
    ] },
  ];
  const d = graftMissions(buildDisplay(DATA, "positions"), links);
  // Its own two kept as they are; the motor's, two levels down, counted below it.
  assert.equal(headRollupText(d.rows.get("drone")), "2 missions here · 1 on 1 position below · 2 of 3 worked out · Add a mission");
  assert.deepEqual(d.rows.get("drone").mall, { rbds: 3, missions: 3, done: 2, today: 0, with: 2 });
  // None of its own, one below: says so, and offers to add one.
  assert.equal(headRollupText(d.rows.get("arm")), "No missions here · 1 on 1 position below · 1 of 1 worked out · Add a mission");
  assert.equal(headRollupText(d.rows.get("arm-motor")), "1 mission here · 1 of 1 worked out · Add a mission");
  // One flown as today keeps no figure: it isn't said to be waiting to be worked out.
  const today = (links2) => headRollupText(graftMissions(buildDisplay(DATA, "positions"), links2).rows.get("arm-motor"));
  const asToday = { id: "m4", name: "Next week", phases: 1, phase_names: ["All"], phase_durations: [140], duration: 140, unit: "Hours", setup: { from: "today" } };
  assert.equal(today([{ ...links[links.length - 1], missions: [asToday] }]), "1 mission here · worked out as today when opened · Add a mission");
  assert.equal(today([{ ...links[links.length - 1], missions: [...links[links.length - 1].missions, asToday] }]),
    "2 missions here · 1 of 1 worked out · 1 worked out as today when opened · Add a mission");
  assert.equal(completesText(asToday), "Open to work out");
  // Nothing here or below: the row's own words.
  assert.equal(headRollupText(d.rows.get("battery")), "No missions yet · needs a life model or positions inside");
});

// ---- the Models tab: one tree, missions as rows under the model each is flown on (22 Nov 2026) ----

import { graftModels, modelKey, rollupText as modelRollupText } from "./explorerModels.js";
import { missionCountText, missionHost, missionsOf, modelMissionActions, nestMissions } from "./explorerMissions.js";

const MODEL_LINKS = [
  // The drone's own RBD (in use), and a Weibull on the battery (a leaf), in use.
  { id: "l1", position_id: "drone", model_type: "rbd", model_id: "r1", in_use: true, model: { name: "Drone RBD", family: "rbd" } },
  { id: "l3", position_id: "battery", model_type: "model", model_id: "w1", in_use: true, model: { name: "Battery Weibull", kind: "Weibull" } },
  // A covariate model on the gimbal (a leaf), not in use: no mission can be flown on it until it is.
  { id: "l4", position_id: "gimbal", model_type: "model", model_id: "ph1", in_use: false, model: { name: "Gimbal PH", covariates: ["temp"] } },
];
const NESTED_LINKS = [
  // Stored on the drone's linked RBD: under that RBD's row.
  LINKS[0],
  // A mission's own RBD copied from the drone's RBD (from_rbd): under the RBD's row too.
  { position_id: "drone", link_id: null, rbd: { id: "r5", name: "Drone — Night", unit: "Hours", mission_rbd: true, from_rbd: "r1", built_from: "copy" },
    missions: [{ id: "mission", name: "Night", phases: 2, phase_names: ["Out", "Back"], phase_durations: [1, 1], duration: 2, unit: "Hours",
      covariates: [{ name: "temp", unit: "°C" }], phase_settings: [{ covariates: [{ name: "temp", value: 5 }], rules: [] }, { covariates: [], rules: [] }] }] },
  // One block, the battery's model in use (built_from model): under the Weibull's row.
  { position_id: "battery", link_id: null, rbd: { id: "r6", name: "Battery — Hover", unit: "Hours", mission_rbd: true, built_from: "model", on_link: "l3" },
    missions: [{ id: "mission", name: "Hover", phases: 1, phase_names: ["Hover"], phase_durations: [0.5], duration: 0.5, unit: "Hours" }] },
  // Built from the positions inside the arm (no RBD of the arm's): a row of the arm itself.
  { position_id: "arm", link_id: null, rbd: { id: "r7", name: "Arm — Lift", unit: "Hours", mission_rbd: true, built_from: "tree" },
    missions: [{ id: "mission", name: "Lift", phases: 0, phase_names: [], duration: 0, unit: "Hours" }] },
];

const modelling = () => nestMissions(graftModels(buildDisplay(DATA, "positions"), MODEL_LINKS), NESTED_LINKS, ["battery"]);

test("Models tab: a mission is a row under the model it's flown on, its phases and settings under it", () => {
  const d = modelling();
  const rbdRow = d.rows.get(modelKey("l1"));
  // The RBD's row: the missions stored on it, then the one copied from it.
  assert.deepEqual(rbdRow.kids, [missionKey("r1", "m1"), missionKey("r1", "m2"), missionKey("r5", "mission")]);
  const night = d.rows.get(missionKey("r5", "mission"));
  assert.equal(night.parent, modelKey("l1"));
  assert.equal(night.depth, rbdRow.depth + 1);
  // position › model › mission › phase › covariate, each a level deeper.
  const out = d.rows.get(phaseKey("r5", "mission", 0));
  assert.equal(out.parent, night.key);
  assert.equal(out.depth, night.depth + 1);
  const temp = d.rows.get(covKey("r5", "mission", 0, "temp"));
  assert.equal(temp.parent, out.key);
  assert.equal(temp.depth, out.depth + 1);
  assert.equal(temp.ref.cov.value, 5);
  // A leaf's one-block mission: under its model in use.
  assert.equal(d.rows.get(missionKey("r6", "mission")).parent, modelKey("l3"));
  // Built from the positions inside, with no model row to go under: the position's own row, after its models.
  const arm = d.rows.get("arm");
  assert.equal(d.rows.get(missionKey("r7", "mission")).parent, "arm");
  assert.equal(arm.kids[0], missionKey("r7", "mission"));
  assert.equal(d.rows.get(arm.kids[1]).type, "pos");
  // The drone's kids: its model first, then the positions inside (its missions are under the model).
  assert.equal(d.rows.get("drone").kids[0], modelKey("l1"));
  assert.ok(d.rows.get("drone").kids.slice(1).every((k) => d.rows.get(k).type === "pos"));
});

test("Models tab: the roll-ups count models and missions, here and inside", () => {
  const d = modelling();
  const drone = d.rows.get("drone");
  assert.equal(missionCountText(drone, true), "3 missions");
  // Closed: everything inside too (the battery's and the arm's).
  assert.equal(missionCountText(drone, false), "5 missions");
  assert.equal([modelRollupText(drone, true), missionCountText(drone, true)].join(" · "), "1 model · 3 missions");
  assert.equal(missionCountText(d.rows.get("gimbal"), true), "");
  // Every mission of a position, wherever it hangs (for the new mission's name check).
  assert.deepEqual(missionsOf(d.rows, "drone").map((r) => r.ref.mission.name).sort(), ["Corridor inspection", "Night", "Survey grid"]);
});

test("Models tab: a mission made before its model was kept still finds it", () => {
  const d = graftModels(buildDisplay(DATA, "positions"), MODEL_LINKS);
  // Copied from the drone's RBD, no on_link: the RBD it came from.
  assert.equal(missionHost(d.rows, { position_id: "drone", link_id: null, rbd: { id: "x", from_rbd: "r1" } }, "drone"), modelKey("l1"));
  // One block on a leaf, no built_from: the leaf's model in use.
  assert.equal(missionHost(d.rows, { position_id: "battery", link_id: null, rbd: { id: "y" } }, "battery"), modelKey("l3"));
  // Built from the tree on a position with positions inside: none.
  assert.equal(missionHost(d.rows, { position_id: "arm", link_id: null, rbd: { id: "z" } }, "arm"), null);
  // The RBD it came from unlinked since: none (it stays on the position).
  assert.equal(missionHost(d.rows, { position_id: "drone", link_id: null, rbd: { id: "x", from_rbd: "gone" } }, "drone"), null);
});

test("Models tab: + Mission on a model's row, for an RBD and for the model in use a block can take", () => {
  const d = modelling();
  const ids = (k, pos, opts) => modelMissionActions(d.rows.get(modelKey(k)), d.rows.get(pos), opts).map((a) => a.id);
  assert.deepEqual(ids("l1", "drone"), ["mission-new-on"]);
  assert.deepEqual(ids("l3", "battery"), ["mission-new-on"]);
  // Not in use (and its position can't take one as a block): none.
  assert.deepEqual(ids("l4", "gimbal"), []);
  // View only: there, off, saying why.
  const [off] = modelMissionActions(d.rows.get(modelKey("l1")), d.rows.get("drone"), { viewOnly: "View only" });
  assert.equal(off.disabled, true);
  // A network RBD isn't flown on.
  assert.deepEqual(modelMissionActions({ ref: { link: { model_type: "rbd", model: { network: true } } } }, null), []);
  // A position with models inside still offers Redundancy inside (its kids include model rows).
  assert.ok(positionMissionActions(d.rows.get("drone")).some((a) => a.id === "mission-redundancy"));
  assert.ok(!positionMissionActions(d.rows.get("battery")).some((a) => a.id === "mission-redundancy"));
});

test("Models tab: Add a mission… on every life and covariate model the server says can fly one, in use or not", () => {
  // flyable (GET /position-missions): the gimbal's PH model, not in use, and the battery's Weibull.
  const d = nestMissions(graftModels(buildDisplay(DATA, "positions"), MODEL_LINKS), NESTED_LINKS, ["battery"], [], ["l3", "l4"]);
  const act = (k, pos) => modelMissionActions(d.rows.get(modelKey(k)), d.rows.get(pos));
  const [cov] = act("l4", "gimbal");
  assert.equal(cov.id, "mission-new-on");
  assert.match(cov.title, /covariate model: each phase's length and covariate values/);
  const [plain] = act("l3", "battery");
  assert.match(plain.title, /its length and the age it starts at/);
  // An RBD row keeps its own; a row the server didn't list (a condition-and-life model, say) has none.
  assert.deepEqual(act("l1", "drone").map((a) => a.id), ["mission-new-on"]);
  const none = nestMissions(graftModels(buildDisplay(DATA, "positions"), MODEL_LINKS), NESTED_LINKS, ["battery"], [], []);
  assert.deepEqual(modelMissionActions(none.rows.get(modelKey("l3")), none.rows.get("battery")), []);
});

test("a plain life model's mission is a length from a starting age: no phase rows, its start in words", () => {
  const plain = [{ position_id: "battery", link_id: null, rbd: { id: "r8", name: "Battery — Long", unit: "Hours", mission_rbd: true, built_from: "model", on_link: "l3" },
    missions: [
      { id: "mission", name: "Long", simple: true, start: { age: 500 }, phases: 1, phase_names: ["Mission"], phase_durations: [200], duration: 200, unit: "Hours",
        result: { reliability: 0.7866, lower_bound: { lower: 0.7, confidence: 0.9, side: "lower" }, start: { basis: "age", age: 500 } } },
    ] },
  { position_id: "battery", link_id: null, rbd: { id: "r9", name: "Battery — Now", unit: "Hours", mission_rbd: true, built_from: "model", on_link: "l3" },
    missions: [{ id: "mission", name: "Now", simple: true, start: { now: true }, phases: 0, phase_names: [], duration: 0, unit: "Hours" }] }];
  const d = nestMissions(graftModels(buildDisplay(DATA, "positions"), MODEL_LINKS), plain, ["battery"], [], ["l3"]);
  const long = d.rows.get(missionKey("r8", "mission"));
  assert.equal(long.parent, modelKey("l3"));
  assert.deepEqual(long.kids, []);
  assert.equal(phasesText(long.ref.mission), "From 500 hours");
  assert.equal(phasesText(d.rows.get(missionKey("r9", "mission")).ref.mission), "From its age now");
  assert.equal(startText({ start: { new: true } }), "From new");
});

test("#986: a phase's landings, two-clock rates and one-shot demands survive every Explorer save", async () => {
  const { changedPhases, cleanPhases, editablePhase, movePhase, withNewPhase, phaseLengthText, missionLengthText } = await import("./explorerMissions.js");
  const stored = [
    { name: "Take-off", duration: 0.1, usage: { Landings: 1 }, demands: { gear: 1 }, usage_rates: { pump: 0.5 } },
    { name: "Survey landings", duration: 0, usage: { Landings: 40 }, demands: { gear: 40 } },
  ];
  const detail = { mission: { phases: stored }, blocks: [{ id: "gear" }, { id: "pump" }], votes: [] };
  // A save that only renames (the pane always sends its phases) gives back the same counts.
  const renamed = changedPhases(detail, (rows) => rows.map((r, i) => (i === 0 ? { ...r, name: "Departure" } : r)));
  assert.deepEqual(renamed.errors, []);
  assert.deepEqual(renamed.phases[0], { ...stored[0], name: "Departure" });
  assert.deepEqual(renamed.phases[1], stored[1]);
  // Reload (read the saved phases back into the pane) and save again: still the same.
  const again = cleanPhases(renamed.phases.map(editablePhase), { blocks: detail.blocks });
  assert.deepEqual(again.phases, renamed.phases);
  // Moving and adding keep them too; a block no longer in the RBD drops its own entries.
  assert.deepEqual(changedPhases(detail, (rows) => movePhase(rows, 1, -1)).phases[0].usage, { Landings: 40 });
  assert.deepEqual(changedPhases(detail, withNewPhase).phases[1].demands, { gear: 40 });
  assert.equal(changedPhases({ ...detail, blocks: [{ id: "gear" }] }, (r) => r).phases[0].usage_rates, undefined);
  // A count typed in the pane is saved as a number; a negative one is refused in words.
  const typed = cleanPhases([editablePhase({ name: "A", duration: 0, usage: { Landings: "12", Starts: "" } })]);
  assert.deepEqual(typed.phases[0].usage, { Landings: 12 });
  assert.deepEqual(cleanPhases([editablePhase({ name: "A", duration: 0, usage: { Landings: "-1" } })]).errors,
    ["“A”: its landings must be a number of 0 or more."]);
  // A phase of landings only reads as its landings, not "0 flight hours".
  assert.equal(phaseLengthText({ duration: 0, usage: { Landings: 40 } }, "flight hours"), "40 landings");
  assert.equal(phaseLengthText({ duration: 0.5, usage: { Landings: 1 } }, "hours"), "0.5 hours · 1 landing");
  assert.equal(phaseLengthText({ duration: 2 }, "hours"), "2 hours");
  assert.equal(missionLengthText({ duration: 0.1, unit: "hours", phase_usage: [{ Landings: 1 }, { Landings: 40 }] }), "0.1 hours · 41 landings");
});

test("missionHref opens a built item's mission or its design's in the Explorer (#967)", async () => {
  const { missionHref } = await import("./explorerMissions.js");
  assert.equal(missionHref({ top: "t1", position: "p1", rbdId: "r1" }),
    "/asset-register/explorer?root=t1&sel=p1&arrange=positions&tab=missions&mission=r1%3Amission&on=p1");
  assert.equal(missionHref({ position: "p1", rbdId: "r1" }).startsWith("/asset-register/explorer?root=p1&"), true);
  assert.equal(missionHref({ position: null, rbdId: "r1" }), null);
});

test("New mission says which position it makes the mission on", async () => {
  const { newMissionLabel } = await import("./explorerMissions.js");
  assert.equal(newMissionLabel("Pump A"), "New mission on Pump A…");
  assert.equal(newMissionLabel(""), "New mission…");
  assert.equal(newMissionLabel("A very long position name that keeps on going"), "New mission on A very long position name that k…");
});

test("a phase that only counts landings takes no time; a blank duration shows blank", () => {
  const { phases, errors } = cleanPhases([{ name: "Patrol", duration: "10" }, { name: "Landings", duration: "", usage: { Landings: "50" } }]);
  assert.deepEqual(errors, []);
  assert.deepEqual(phases[1], { name: "Landings", duration: 0, usage: { Landings: 50 } });
  assert.deepEqual(cleanPhases([{ name: "Hot", duration: "" }]).errors, ["“Hot” needs a duration of 0 or more."]);
});

test("a result worked out before a saved model was edited says so", () => {
  assert.equal(modelsChangedText({}), "");
  assert.equal(modelsChangedText({ models_changed: ["Engine life"] }),
    "Worked out before Engine life was edited: this figure is from the earlier version. Calculate it again for the new one.");
  assert.match(modelsChangedText({ models_changed: ["A", "B", "C"] }), /^Worked out before A, B and 1 more were edited/);
});

test("a standby cell's Chance it starts: 100 when none is set, a typed percentage saved 0–1", async () => {
  const { startPctOf, withStartChance } = await import("./explorerMissions.js");
  const p = { standby: ["b"], start_probability: { c: 0.5 } };
  assert.equal(startPctOf(p, "b"), "100");
  assert.equal(startPctOf({ start_probability: { b: 0.98 } }, "b"), "98");
  assert.deepEqual(withStartChance(p, "b", "98"), { start_probability: { c: 0.5, b: 0.98 } });
  assert.deepEqual(withStartChance({ start_probability: { b: 0.98 } }, "b", "100"), { start_probability: {} });
  assert.deepEqual(withStartChance({ start_probability: { b: 0.98 } }, "b", ""), { start_probability: {} });
  assert.equal(withStartChance(p, "b", "120"), null);
  assert.equal(withStartChance(p, "b", "abc"), null);
});

test("FLT-J08: every models' reload in the Explorer reads the missions again (no stale 'needs a life model')", async () => {
  const { readFileSync } = await import("node:fs");
  const { readdirSync } = await import("node:fs");
  const dir = new URL("./features/explorer/", import.meta.url);
  // The only direct models' read is inside reloadModels, which also reloads the missions.
  for (const f of readdirSync(dir).filter((x) => /\.jsx?$/.test(x))) {
    assert.equal((readFileSync(new URL(f, dir), "utf8").match(/pmodels\.load\(/g) || []).length, 0, f);
  }
  const src = readFileSync(new URL("rows.js", dir), "utf8");
  assert.match(src, /const reloadModels = useCallback\(\(at = null\) => \{\n\s*const done = loadModels\(at\);\n\s*missionsReload\.current\?\.\(\);/);
  assert.match(src, /missionsReload\.current = missionsOn \? pmissions\.load : null;/);
});
