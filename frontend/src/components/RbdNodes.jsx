import { createContext, useCallback, useContext, useEffect, useRef } from "react";
import { Handle, Position, useStore } from "reactflow";
import { maintenanceChips } from "./RbdBlockCosts.jsx";
import { unitInText } from "./unitText.js";
import { blockConversion, needsUsageRate, normalizeUnit, rateWords } from "../unitConvert.js";
import { formatChanceSig, formatCount, formatNumber, formatPercent } from "../format.js";
import { blockUnit, lifeLine, linkedModelName, repairLine } from "./rbdModelText.js";
import { capacitySummary } from "../rbdCapacity.js";
import { jointBlockLine } from "../joint.js";
import { describeStandby, hasOwnUnits, kindOf, standbyCounts, standbyWaiting } from "../standbyWords.js";
import { endName } from "../rbdBuilderOps.js";
import { junctionTip, voteLabel, voteNeed, voteNote, voteState, voteWords } from "../rbdVotes.js";
import { TextInput } from "./ui/Controls.jsx";

// The React Flow node components of a reliability block diagram, shared by the
// builder (interactive) and the public read-only view (/p/:token). Pure
// presentation: what a block shows is the node data plus the three contexts
// below, which the host canvas provides.

// A spare's chance of starting on the block: "97%", "100%" (a perfect switch).
export function startWords(p) {
  const v = p == null || p === "" ? 1 : Number(p);
  return Number.isFinite(v) ? formatChanceSig(v) : "—";
}

// The RBD's unit is provided to node components so they can flag a model whose
// unit doesn't match.
export const RbdUnitContext = createContext("");
// Whether the RBD is repairable — component blocks then also show/prompt for a
// repair-time distribution.
export const RbdRepairableContext = createContext(false);
// Whether the RBD is a safety function: its constant rates then read as λ per hour.
export const RbdSafetyContext = createContext(false);
// The measures (normalised: "landing") the diagram's phases or missions count (rbdMission.countedUnits):
// a block in one of them runs on that count, so it isn't asked for a usage rate (#990).
export const RbdCountedContext = createContext(null);
// Map of component id -> common-cause beta (or "shocks"), so grouped blocks show a CC badge.
export const RbdCcfContext = createContext({});
// Inline rename (#289), provided by the builder only (the read-only view has
// none): { renaming: node id | null, start(id), commit(id, label), cancel() }.
export const RbdRenameContext = createContext(null);
// Set a vote node's number needed in one click ("Make it 1 of 2"), provided by the builder only:
// (node id, n) => void.
export const RbdVoteFixContext = createContext(null);
// The saved models the blocks link to, by their names now ({model id: name}, from the
// diagram's GET): a block names the model it uses even after the model is renamed.
export const RbdModelNamesContext = createContext({});
// {block id: the data the Calculator uses} where it differs from what's drawn (a tree-linked block
// takes its position's plan: rbdTreePlan.calcDataById). The block's chips show that plan.
export const RbdCalcDataContext = createContext({});

// "2oo3": a vote of M out of N branches, as IEC 61508 / 61511 write it (#298).
export const moonText = (m, n) => `${m || "M"}oo${n || "N"}`;

// With a mouse only: a finger selects the block, and "Open …" shows under the canvas (EditorCanvas.jsx).
const TO_OPEN = <span className="rbd-hint-mouse"> — double-click</span>;

// A block's name: select the block and press F2 (or More › Rename) to rename
// it in place. Enter or leaving the field keeps the new name; Escape keeps the
// old one. A double-click anywhere on a block, its name too, opens the block
// (the name is also in there): double-clicking the name used to rename it,
// so the block's settings looked unreachable.
function NodeTitle({ nodeId, label, className, children }) {
  const ctx = useContext(RbdRenameContext);
  const ref = useRef(null);
  const editing = !!ctx && ctx.renaming === nodeId;
  useEffect(() => {
    if (editing) ref.current?.select();
  }, [editing]);
  if (editing) {
    return (
      <TextInput
        ref={ref}
        className="rbd-rename nodrag nopan"
        defaultValue={label || ""}
        aria-label="Block name"
        maxLength={80}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Enter") ctx.commit(nodeId, e.currentTarget.value);
          else if (e.key === "Escape") ctx.cancel();
        }}
        onBlur={(e) => ctx.commit(nodeId, e.currentTarget.value)}
        onDoubleClick={(e) => e.stopPropagation()}
      />
    );
  }
  return (
    <div
      className={className}
      // The full name, which the block may clamp to two lines.
      title={ctx ? `${label ? `${label}\n` : ""}Double-click to open · F2 to rename` : undefined}
    >
      {children}
    </div>
  );
}

// Warn only when a model has an explicit unit that differs from the RBD unit
// and can't be converted to it (cycles in an hours diagram). A unitless model
// (e.g. entered as parameters) assumes the RBD unit — good. A unit of the same
// kind (days in hours) is converted by the analysis: the block says so instead.
export function unitWarning(model, rbdUnit, counted = null) {
  if (!rbdUnit || !model) return null;
  const u = (model.unit || "").trim();
  if (!u || u === rbdUnit || normalizeUnit(u) === normalizeUnit(rbdUnit)) return null;
  if (blockConversion(model, rbdUnit)) return null;
  if (needsUsageRate(model, rbdUnit)) {
    // Its phases count this measure (landings each phase): it runs on that, no rate needed.
    if (counted?.has(normalizeUnit(u) || u.toLowerCase())) return null;
    // Usage counts are phase behaviour: the phases' counts first, the block's rate only as a fallback.
    const w = rateWords(u, rbdUnit);
    return `Model in ${w.from}, diagram in ${w.to}: count its ${w.from} on the mission's phases (Phases: each `
      + `phase has a ${w.from} box). As a fallback for answers over time, double-click the block to give its `
      + `usage rate (${w.from} per ${w.per}).`;
  }
  return `Unit mismatch — model is ${unitInText(u)}, RBD is ${unitInText(rbdUnit)}`;
}

// The unit a block's life line is written in: the model's own whenever it has
// one (its parameters are in it: a days model reads in days, a cycles model in
// cycles, never "η 200,000 h"), else the diagram's.
export function lineUnit(model, rbdUnit) {
  return blockUnit(model, rbdUnit);
}

// The visible tag on a block whose model's unit can't be converted to the
// diagram's ("! cycles, not hours"): the full warning is its title.
export function mismatchChip(model, rbdUnit, counted = null) {
  const warn = unitWarning(model, rbdUnit, counted);
  if (!warn) return null;
  const text = needsUsageRate(model, rbdUnit) ? `! count ${unitInText(model.unit)} on phases`
    : `! ${unitInText(model.unit)}, not ${unitInText(rbdUnit)}`;
  return { key: "unit-mismatch", text, title: warn, warn: true };
}

function UnitWarn({ title }) {
  return (
    <span className="rbd-unit-warn" title={title} aria-label={title}>
      ⚠
    </span>
  );
}

// Marks a non-repairable model the assistant filled in as a guessed starting point
// (data.model.placeholder) — the numbers are illustrative until replaced.
function PlaceholderBadge() {
  const title = "Placeholder parameters — set real values before trusting the results";
  return (
    <span className="rbd-placeholder-chip" title={title} aria-label={title}>
      Placeholder
    </span>
  );
}

// Manual working/failed status badge (top-left corner).
function StatusBadge({ state }) {
  if (state !== "working" && state !== "failed") return null;
  const working = state === "working";
  return (
    <span
      className={"rbd-status rbd-status-" + state}
      title={working ? "Working" : "Failed"}
    >
      {working ? "✓" : "✕"}
    </span>
  );
}

const stateClass = (state) =>
  state === "working" || state === "failed" ? " state-" + state : "";


export function modelSummary(model) {
  // A condition-based block: one unit of a joint model, given its readings.
  if (model.kind === "joint") return `${model.name || "Condition and life"} · ${jointBlockLine(model)}`;
  // Proportional-hazards models depend on covariates entered on the calculator;
  // summarise by the covariate names rather than the baseline parameters.
  if (model.kind === "regression") {
    const cov = (model.covariates || []).map((c) => c.name).join(", ");
    return `${model.distribution}${cov ? ` · covariates: ${cov}` : ""}`;
  }
  const ps = (model.params || [])
    .map((p) => `${p.name}=${formatNumber(p.value, { sig: 4 })}`)
    .join(", ");
  return `${model.distribution}${ps ? ` · ${ps}` : ""}`;
}

// Custom component block: shows the assigned non-repairable model (or a prompt to set
// one) with left/right handles for the left-to-right flow. A repeated block —
// a linked copy of another component (data.repeat_of) — shows that component.
export function ComponentNode(props) {
  return props.data?.repeat_of ? <RepeatedNode {...props} /> : <ComponentCard {...props} />;
}

// A linked copy reads the original's data live from the canvas, so editing
// the original (its label, model, repair time or pinned state) shows on every
// copy at once.
function RepeatedNode({ id, data }) {
  const source = data.repeat_of;
  const original = useStore(useCallback((s) => s.nodeInternals.get(source)?.data, [source]));
  const shown = original || { label: data.label };
  return <ComponentCard id={source} nodeId={id} data={shown} repeat missing={!original} />;
}

// ``units``: how many identical units the card stands for (RbdUnitsNode.jsx), or null for one block.
export function ComponentCard({ id, nodeId = id, data, repeat = false, missing = false, units = null }) {
  const rbdUnit = useContext(RbdUnitContext);
  const counted = useContext(RbdCountedContext);
  const repairable = useContext(RbdRepairableContext);
  const rate = useContext(RbdSafetyContext);
  const ccf = useContext(RbdCcfContext);
  const modelNames = useContext(RbdModelNamesContext);
  const calcData = useContext(RbdCalcDataContext)[id];
  const linkedName = linkedModelName(data.model, modelNames);
  const beta = ccf[id];
  const warn = unitWarning(data.model, rbdUnit, counted);
  const converted = blockConversion(data.model, rbdUnit);
  const placeholder = !!data.model?.placeholder;
  const repeatTitle = `Repeated block — the same component as “${data.label}”, drawn again. ` +
    "It works or fails wherever it is drawn; edit the original to change it.";
  // The block shows its name and its life (and, repairable, its repair) in
  // plain words, each on a line of its own that reads at fit-to-view (#314);
  // the full models are on its tooltip.
  const life = data.model ? lifeLine(data.model, lineUnit(data.model, rbdUnit), { short: repairable, repairable, rate }) : "";
  const rep = !repairable ? "" : data.instant_repair ? "instant repair" : repairLine(data.repair, rbdUnit);
  const detail = [
    linkedName ? `Saved model: ${linkedName}` : null,
    data.model ? `Life: ${modelSummary(data.model)}` : null,
    data.model_source ? `From: ${data.model_source}` : null,
    repairable && data.repair && !data.instant_repair ? `Repair: ${modelSummary(data.repair)}` : null,
    repairable && data.instant_repair ? "Repaired instantly" : null,
  ].filter(Boolean).join("\n");
  const title = [data.label, repeat ? repeatTitle : null, detail,
    units ? `${formatCount(units)} identical units, wired alike. Double-click to edit them together; right-click to show them all.` : null].filter(Boolean).join("\n");
  let body;
  if (missing) body = <div className="rbd-comp-empty warn">The block it repeats was removed</div>;
  // A picture of an answer (the Targets tab): the block's figure in place of its life.
  else if (data.note) body = <div className="rbd-comp-model one-line">{data.note}</div>;
  // Marked as never failing (Status › Working): it needs no model, so nothing is missing.
  else if (!data.model && data.state === "working") body = <div className="rbd-comp-model one-line">Never fails</div>;
  else if (!data.model) body = <div className="rbd-comp-empty">No failure data{TO_OPEN}</div>;
  else if (repairable && !data.repair && !data.instant_repair) {
    body = (
      <>
        <div className="rbd-comp-model">{life}</div>
        <div className="rbd-comp-empty warn">No repair time{TO_OPEN}</div>
      </>
    );
  } else if (repairable) {
    body = (
      <>
        <div className="rbd-comp-model">{life}</div>
        <div className="rbd-comp-model one-line">{rep}</div>
      </>
    );
  } else body = <div className="rbd-comp-model">{life}</div>;
  return (
    <div className={"rbd-comp" + (repeat ? " repeat" : "") + (warn ? " unit-warn" : "") + (placeholder ? " placeholder" : "") + stateClass(data.state)}
         title={title}>
      <Handle type="target" position={Position.Left} />
      <StatusBadge state={data.state} />
      {warn && <UnitWarn title={warn} />}
      {placeholder && <PlaceholderBadge />}
      {units ? <div className="rbd-comp-title">{data.label}</div> : (
        <NodeTitle nodeId={nodeId} label={data.label} className="rbd-comp-title">
          {repeat && <span className="rbd-repeat-mark" aria-label="Repeated block">↺ </span>}
          {data.label}
        </NodeTitle>
      )}
      {units && <div className="rbd-comp-model one-line">× {formatCount(units)}</div>}
      {linkedName && !missing && (
        <div className="rbd-comp-model one-line" title={`Uses the saved model “${linkedName}”`}>{linkedName}</div>
      )}
      {body}
      <BlockChips data={calcData || data} unit={rbdUnit} beta={beta} maintenance={repairable} converted={converted} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

// The block's chips (#314): one neutral style, an icon each — a proof test
// (⏱ 8,760 h), scheduled replacement (↻), condition-based (◎), a maintenance
// group (⧉) and a common-cause group (⚭ β 5%); and a model converted to the
// diagram's unit ("Fitted in days, shown in hours"), and a capacity.
function BlockChips({ data, unit, beta, maintenance, converted = null }) {
  const counted = useContext(RbdCountedContext);
  const chips = maintenance ? maintenanceChips(data, unit) : [];
  if (converted) chips.unshift(conversionChip(converted));
  // What it delivers while it works, so a plant's capacities can be checked at a glance.
  if (data.capacity != null) {
    const each = data.n > 1 ? " each" : "";
    chips.push({ key: "capacity", text: `Capacity ${capacitySummary(data.capacity)}${each}`,
      title: `What ${each ? "each unit" : "it"} delivers while it works, for the production availability` });
  }
  const mismatch = mismatchChip(data.model, unit, counted);
  if (mismatch) chips.unshift(mismatch);
  if (beta === "shocks") {
    chips.push({ key: "ccf", text: "⚭ shocks", title: "Common-cause group — shocks at a rate fail its members together" });
  } else if (beta != null) {
    chips.push({ key: "ccf", text: `⚭ β ${formatPercent(beta)}`, title: `Common-cause group — β = ${formatPercent(beta)}` });
  }
  if (!chips.length) return null;
  return (
    <div className="rbd-chips">
      {chips.map((c) => (
        <span className={"rbd-chip" + (c.warn ? " is-warn" : "")} key={c.key} title={c.title}>{c.text}</span>
      ))}
    </div>
  );
}

function conversionChip(c) {
  return { key: "unit", text: c.text, title: `${c.text}: the analysis converts its life to ${c.to} before working anything out.` };
}

// n-out-of-k voting block: the system through this node works if at least n of
// the branches wired into it work. n is edited in a modal (right-click the node);
// the branches are the wires coming in (never a total typed on the node), so the
// node shows "2oo3" only when three are wired in. The single output handle can
// fan out to multiple downstream nodes.
export function KNode({ id, data }) {
  const inputs = useStore((s) => s.edges.reduce((c, e) => c + (e.target === id ? 1 : 0), 0));
  const fix = useContext(RbdVoteFixContext);
  const rename = useContext(RbdRenameContext);
  const need = voteNeed(data);
  const state = voteState(need, inputs);
  // Its own name, never the id the server stamps on an unnamed node ("k7"); editable only in the
  // builder (the vote fix's provider), so a share page doesn't say "double-click to edit".
  const label = voteLabel(id, data);
  const editable = !!fix;
  // n = 1 is a junction: any one branch is enough. Same node and same maths (a
  // perfectly reliable gate), but drawn as a bare dot, because "1-out-of-k
  // voting" is a confusing way to describe merging branches back together and
  // there is no number worth showing inside it.
  // Its name, once given (right-click › Rename… or F2), sits under the dot; renaming shows the field
  // there (NET-J01: Rename on a junction used to do nothing, as the dot had no title to edit).
  if (state === "ok" && need === 1) {
    const renaming = rename?.renaming === id;
    return (
      <div className={"rbd-junction" + stateClass(data.state)} role="img"
           aria-label={label || voteWords(1, inputs)} title={junctionTip(label, inputs, editable)}>
        <Handle type="target" position={Position.Left} />
        <StatusBadge state={data.state} />
        {(label || renaming) && (
          <div className={"rbd-junction-name" + (renaming ? " is-renaming" : "")}>
            <NodeTitle nodeId={id} label={label || ""}>{label}</NodeTitle>
          </div>
        )}
        <Handle type="source" position={Position.Right} />
      </div>
    );
  }
  const moon = moonText(Number.isFinite(need) ? need : "M", inputs || "N");
  const note = voteNote(need, inputs);
  const cls = state === "too_many" ? " invalid" : state === "all_must_work" ? " warn" : "";
  return (
    <div className={"rbd-knode" + cls + stateClass(data.state)}
         title={state === "all_must_work"
           ? `${need} of ${inputs}: all must work, so these add no redundancy. Did you mean 1 of ${inputs}?`
           : editable ? "Double-click to change how many must work" : undefined}>
      <Handle type="target" position={Position.Left} />
      <StatusBadge state={data.state} />
      <NodeTitle nodeId={id} label={label || ""} className="rbd-knode-title">
        {label || moon}
      </NodeTitle>
      <div className="rbd-knode-sub">
        {note ? <>{state === "too_many" ? "✕ " : "! "}{note}</>
          : label ? `${moon} voting` : voteWords(need, inputs).replace(/^Voting node: /, "")}
      </div>
      {state === "all_must_work" && fix && (
        <button type="button" className="secondary sm nodrag rbd-knode-fix"
                onClick={(e) => { e.stopPropagation(); fix(id, 1); }}
                onDoubleClick={(e) => e.stopPropagation()}>
          Make it 1 of {inputs}
        </button>
      )}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

// Input and Output: the quiet "In" and "Out" markers (rbd-canvas.css draws the circle and its word).
// One given a name of its own (a network's ends: "Plant", "Town") shows it under the marker, as a
// junction does; renaming shows the field there.
export function EndNode({ id, type, data, isConnectable }) {
  const rename = useContext(RbdRenameContext);
  const renaming = rename?.renaming === id;
  const own = endName({ data });
  return (
    <>
      {type === "output" && <Handle type="target" position={Position.Left} isConnectable={isConnectable} />}
      {own || renaming ? (
        <div className={"rbd-end-name" + (renaming ? " is-renaming" : "")}>
          <NodeTitle nodeId={id} label={own || ""}>{own}</NodeTitle>
        </div>
      ) : data.label || (type === "input" ? "Input" : "Output")}
      {type === "input" && <Handle type="source" position={Position.Right} isConnectable={isConnectable} />}
    </>
  );
}

// Structural block types (standby / series / parallel / sub-system). Each is a
// distinct labelled block; the sub-system represents a nested RBD. Series and
// parallel blocks hold a non-repairable model and a count n of identical units.
export const BLOCK_TYPES = {
  standby: { label: "Standby", sub: "redundancy", cls: "rbd-standby" },
  loadshare: { label: "Load-sharing", sub: "shared load", cls: "rbd-loadshare" },
  series: { label: "Series", sub: "subsystem", cls: "rbd-series", count: true },
  parallel: { label: "Parallel", sub: "subsystem", cls: "rbd-parallel", count: true },
  subsystem: { label: "Sub-system", sub: "nested RBD", cls: "rbd-subsystem" },
};

// A parallel block of n works while any one of its units does.
const enoughWords = (n) => (n === 2 ? "either is enough" : "any one is enough");

export const BLOCK_HAS_MODEL = (kind) => kind === "series" || kind === "parallel";

export function StructureNode({ id, data: nodeData, type }) {
  // `kind` is set by the builder; graphs built elsewhere (import, the MCP
  // server, the assistant) carry only the node's type, which is the same thing.
  const data = nodeData.kind ? nodeData : { ...nodeData, kind: type };
  const meta = BLOCK_TYPES[data.kind] || {};
  const rbdUnit = useContext(RbdUnitContext);
  const counted = useContext(RbdCountedContext);
  const repairs = useContext(RbdRepairableContext);
  const rate = useContext(RbdSafetyContext);
  const repairable = repairs && data.kind === "standby";
  // Series/parallel/standby carry a non-repairable model whose unit can be checked.
  const warn = unitWarning(data.model, rbdUnit, counted);
  const converted = BLOCK_HAS_MODEL(data.kind) || data.kind === "standby" ? blockConversion(data.model, rbdUnit) : null;

  const count = BLOCK_HAS_MODEL(data.kind) && data.n ? data.n : null;
  let body;
  if (BLOCK_HAS_MODEL(data.kind)) {
    const rep = !repairs ? "" : data.instant_repair ? "instant repair" : data.repair ? repairLine(data.repair, rbdUnit) : "";
    body = data.model && repairs ? (
      // On a repairable diagram, as a single block: a unit's life, then its repair.
      <>
        {/* "each" on the shorter line: on the life's it was cut off, and the shape with it. */}
        <div className="rbd-block-model one-line">{lifeLine(data.model, lineUnit(data.model, rbdUnit), { short: true, repairable: true, rate })}{count > 1 && !rep && " each"}</div>
        {rep ? <div className="rbd-block-model one-line">{rep}{count > 1 && " each"}</div> : <div className="rbd-comp-empty warn">No repair time{TO_OPEN}</div>}
      </>
    ) : data.model ? (
      // The life is one unit's, not the group's: "MTTF 2,000 h each". Units side by side say how many must work.
      <>
        <div className="rbd-block-model">{lifeLine(data.model, lineUnit(data.model, rbdUnit))}{count > 1 && " each"}</div>
        {data.kind === "parallel" && count > 1 && <div className="rbd-block-sub one-line">{enoughWords(count)}</div>}
      </>
    ) : data.state === "working" ? (
      <div className="rbd-block-sub">Never fails</div>
    ) : (
      <div className="rbd-block-sub">No failure data{TO_OPEN}</div>
    );
  } else if (data.kind === "standby") {
    // "4 running + 3 spares", how they wait ("cold · starts 98%"), then a line each for the unit's life and
    // (repairable, #156) each failed unit's repair.
    body = (
      <>
        {/* The stock held is what's read here: a long count wraps, never ends in an ellipsis. */}
        <div className="rbd-block-sub" title={describeStandby(data)}>
          {standbyCounts(data)}
        </div>
        <div className="rbd-block-sub one-line">
          {standbyWaiting(data)}
          {/* A spare's chance of starting is part of the answer: shown on the block (cold always,
              warm or hot once it's set below 100%). */}
          {kindOf(data) === "cold" || (!repairable && startWords(data.startProb) !== "100%")
            ? ` · starts ${startWords(data.startProb)}` : ""}
          {repairable && data.repair_one_at_a_time ? " · one repairer" : ""}
        </div>
        {!repairable && (hasOwnUnits(data) || data.standbyModel || data.simulate) && (
          /* #363: units on models of their own, and a block that's simulated (no exact reliability). */
          <div className="rbd-block-sub one-line">
            {[hasOwnUnits(data) || data.standbyModel ? "units differ" : null, data.simulate ? "simulated" : null]
              .filter(Boolean).join(" · ")}
          </div>
        )}
        {data.model && <div className="rbd-block-model one-line">{lifeLine(data.model, lineUnit(data.model, rbdUnit), { short: true, repairable, rate })}</div>}
        {repairable && data.repair && <div className="rbd-block-model one-line">{repairLine(data.repair, rbdUnit)}</div>}
        {repairable && !data.repair && (
          <div className="rbd-comp-empty warn">No repair time{TO_OPEN}</div>
        )}
      </>
    );
  } else if (data.kind === "loadshare") {
    body = (
      <>
        <div className="rbd-block-sub">
          {`${data.units ?? 2} units · load ${data.load ?? "?"} · k=${data.k ?? 1}`}
        </div>
        <div className={data.model ? "rbd-block-model" : "rbd-block-sub"}>
          {data.model ? modelSummary(data.model) : "No load-life model"}
        </div>
      </>
    );
  } else if (data.kind === "subsystem") {
    body = (
      <div className={data.rbd ? "rbd-block-model" : "rbd-block-sub"}>
        {data.rbd ? data.rbd.name : <>No RBD{TO_OPEN}</>}
      </div>
    );
  } else {
    body = <div className="rbd-block-sub">{meta.sub}</div>;
  }

  const placeholder = !!data.model?.placeholder;
  // Units side by side: drawn as a stack, two deep or three, so a pair doesn't look like one unit.
  const stack = data.kind === "parallel" && count > 1 ? ` is-stack${count > 2 ? " is-deep" : ""}` : "";
  const title = [
    data.label,
    data.model ? `Life: ${modelSummary(data.model)}` : null,
    data.model_source ? `From: ${data.model_source}` : null,
    repairable && data.repair ? `Repair: ${modelSummary(data.repair)}` : null,
    data.kind === "subsystem" && !data.rbd ? "Double-click (or right-click › Select RBD…) to pick a saved RBD" : null,
  ].filter(Boolean).join("\n");

  return (
    <div
      className={
        "rbd-block " + (meta.cls || "") + stack + (warn ? " unit-warn" : "") + (placeholder ? " placeholder" : "") + stateClass(data.state)
      }
      title={title}
    >
      <Handle type="target" position={Position.Left} />
      <StatusBadge state={data.state} />
      {warn && <UnitWarn title={warn} />}
      {placeholder && <PlaceholderBadge />}
      <NodeTitle nodeId={id} label={data.label} className="rbd-block-title">
        {/* Before the name: after it, a long name's ellipsis hid how many there are. */}
        {count ? <span className="rbd-block-count">{count} ×</span> : null}
        {data.label}
      </NodeTitle>
      {body}
      <BlockChips data={data} unit={rbdUnit} maintenance={repairs && BLOCK_HAS_MODEL(data.kind)} converted={converted} />
      <Handle type="source" position={Position.Right} />
    </div>
  );
}


// Node type -> component map for a React Flow canvas showing an RBD.
export const RBD_NODE_TYPES = {
  input: EndNode,
  output: EndNode,
  component: ComponentNode,
  knode: KNode,
  standby: StructureNode,
  loadshare: StructureNode,
  series: StructureNode,
  parallel: StructureNode,
  subsystem: StructureNode,
};
