import { useMemo, useState } from "react";
import Plot from "./Plot.jsx";
import { ACCENT, DATA_INK, SURFACE, fitLine, optimumMarker, referenceShape } from "../plotTheme.js";
import { applyRbdDesign, designRbd } from "../api.js";
import { formatDecimals, formatNumber, formatPercent, roundSig } from "../format.js";
import RbdCheapestDesign from "./RbdCheapestDesign.jsx";
import RbdIntervals from "./RbdIntervals.jsx";
import { designLeavesOut, designNeeds, maintainedBlocks, unplannedBlocks } from "../rbdIntervals.js";
import RbdEmptyState from "./RbdEmptyState.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { diagramGap } from "../rbdReadiness.js";
import LifeModelModal from "./LifeModelModal.jsx";
import Select from "./Select.jsx";
import { modelSummary } from "./RbdNodes.jsx";
import { lifeLine } from "./rbdModelText.js";
import { graphSignature } from "./RbdValidation.jsx";
import "./RbdDesignPanel.css";
import { unitInText } from "./unitText.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Callout from "./ui/Callout.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { sameAtAnyTime } from "../oneShot.js";
import { decimalsBelow, keepTab, tabSettings } from "../tabSettings.js";
import { pctNear1 } from "../rbdCapacity.js";
import { NOT_BLOCKS } from "../rbdGraph.js";

import Card from "./ui/Card.jsx";
import Reason from "./ui/Reason.jsx";
// "Design for a target" (redundancy allocation, #98): how many copies of each
// block a non-repairable diagram needs — the most reliable design within a
// budget, or the cheapest that reaches a target reliability at a mission time
// — and the cost–reliability trade-off around it. A chosen design is drawn
// onto the canvas (unsaved) for the user to review and save.

// Blocks that can be given copies: single components, and parallel blocks of
// identical units (whose n becomes the number of copies).
const DESIGNABLE = new Set(["component", "parallel"]);
const MAX_COPIES = 8;
const MAX_TYPES = 3; // alternatives next to the block's own model
// A block's name, for its table inputs' accessible names.
const blockName = (n) => n.data?.label || n.id;
const KIND_NAMES = {
  standby: "standby",
  loadshare: "load-sharing",
  series: "series",
  subsystem: "sub-system",
};
const STRATEGIES = [
  { value: "active", label: "Active" },
  { value: "cold", label: "Cold standby" },
  { value: "choose", label: "Best of both" },
];

// A reliability to four significant figures; near 1 the failure probability
// (1 − R) carries the detail rather than six decimals.
const fmtR = (v) =>
  v == null || !Number.isFinite(v) ? "—"
    : v >= 0.999 && v < 1 ? `${formatDecimals(v, { min: 4, max: 4 })} (1 − R = ${formatNumber(1 - v, { sig: 2 })})` : formatDecimals(v, { min: 4, max: 4 });
// A figure short of its target never rounds up to it.
const fmtAgainst = (v, target) => {
  const d = target == null ? 4 : decimalsBelow(v, target);
  return d > 4 ? formatDecimals(v, { min: d, max: d }) : fmtR(v);
};
const num = (v) => (v === "" || v == null ? null : Number(v));

function defaults(node) {
  const current = node.type === "parallel" ? Math.max(Number(node.data?.n) || 1, 1) : 1;
  return {
    include: true,
    cost: "1",
    weight: "",
    volume: "",
    max: String(Math.min(Math.max(3, current + 1), MAX_COPIES)),
    required: "1",
    strategy: "active",
    switching: "1",
    types: [],
  };
}

// "Valve and Skid"; "Valve, Skid, Controller and 2 more"
const namesInShort = (names, most = 3) => {
  const list = names.length > most ? [...names.slice(0, most), `${names.length - most} more`] : names;
  return list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`;
};

// How a design builds one block, in words.
function arrangement(b) {
  if (b.copies === 1) return "1 unit";
  if (b.strategy === "cold") {
    const spares = b.copies - 1;
    return `1 running + ${spares} cold spare${spares === 1 ? "" : "s"}`;
  }
  if (b.required > 1) return `${b.required}-out-of-${b.copies} active`;
  return `${b.copies} active in parallel`;
}

// ``readOnly``: a sample or a view-only share — ``onSaveCopy`` saves a copy to edit.
// Under the budget: what the blocks as drawn cost (one of each designed block
// at its unit cost) and what the budget leaves to spend on top of that.
export function spendWords(current, budget) {
  const n = (v) => formatNumber(v, { sig: 6 });
  if (!(current > 0)) return "The whole design's cost, copies included.";
  if (!Number.isFinite(budget)) return `As drawn: ${n(current)}.`;
  const extra = budget - current;
  return extra >= 0
    ? `As drawn: ${n(current)} · up to ${n(extra)} more on copies.`
    : `As drawn: ${n(current)} — the total must be at least that.`;
}

// ``kept`` and ``onKeep``: the tab's settings as the diagram keeps them (tabSettings.js), and what
// changes them; without ``onKeep`` they last as long as the tab. ``askedTime``: the time typed in the Calculator.
// ``needsLife``: the blocks with no life yet ([{id, label}], the builder's own check): a design can't be scored
// until they have one, so the button waits and says which.
export default function RbdDesignPanel({ graph, onApply, onView, onBuild, onCalc = null, readOnly = false, onSaveCopy = null,
                                         kept = null, onKeep = null, askedTime = null, onCosts = null, needsLife = [] }) {
  const nodes = graph.nodes || [];
  // A component drawn in several places (a repeated block, #102) — the copy
  // or its original — can't be given copies; it stays as drawn.
  const repeated = useMemo(() => {
    const ids = new Set();
    for (const n of nodes) if (n.data?.repeat_of) { ids.add(n.id); ids.add(n.data.repeat_of); }
    return ids;
  }, [nodes]);
  const canDesign = (n) => DESIGNABLE.has(n.type) && n.data?.model && !repeated.has(n.id);
  const designable = useMemo(() => nodes.filter(canDesign), [nodes, repeated]); // eslint-disable-line react-hooks/exhaustive-deps
  const fixed = useMemo(
    () => nodes.filter((n) => !NOT_BLOCKS.has(n.type) && !canDesign(n)), // a vote is where paths join, no block
    [nodes, repeated] // eslint-disable-line react-hooks/exhaustive-deps
  );
  const [own, setOwn] = useState(null);
  const keep = onKeep || setOwn;
  const { t, goal, budget, target, weight: useWeight, volume: useVolume, mixing, blocks: settings } =
    tabSettings(onKeep ? kept : own, "design", askedTime);
  const set = (patch) => keep((k) => keepTab(k, "design", patch, null, askedTime));
  const setLimit = (key, v) => keep((k) => keepTab(k, "design", { budget: { ...tabSettings(k, "design").budget, [key]: v } }, null, askedTime));
  const [phase, setPhase] = useState("idle"); // idle | working
  const [failed, setFailed] = useState(null); // { message, of }
  const [run, setRun] = useState(null); // { result, blocks, drawn, asked }
  const [picked, setPicked] = useState(null); // index into result.front, or null = the answer
  const [applied, setApplied] = useState(null); // { prev, reliability, sig }
  const [modelFor, setModelFor] = useState(null); // { id, index } of a type being edited

  const timeless = sameAtAnyTime(nodes);
  const tValue = timeless ? "1" : t;
  const row = (n) => settings[n.id] || defaults(n);
  const update = (id, patch) =>
    keep((k) => {
      const rows = tabSettings(k, "design").blocks;
      const node = nodes.find((n) => n.id === id);
      return keepTab(k, "design", { blocks: { ...rows, [id]: { ...(rows[id] || defaults(node)), ...patch } } },
                        new Set(nodes.map((n) => n.id)), askedTime);
    });
  const updateType = (id, index, patch) => {
    const node = nodes.find((n) => n.id === id);
    const types = [...row(node).types];
    types[index] = { ...types[index], ...patch };
    update(id, { types });
  };

  const included = designable.filter((n) => row(n).include);
  const currentCost = included.reduce(
    (sum, n) => sum + (Number(row(n).cost) || 0) * (n.type === "parallel" ? Math.max(Number(n.data?.n) || 1, 1) : 1),
    0
  );
  // Nobody has typed a price yet: each unit counts as 1.
  const unpriced = included.length > 0 && included.every((n) => row(n).cost === "1" && !row(n).types.length);
  const budgetCost = budget.cost === "" ? String(roundSig(2 * currentCost, 4)) : budget.cost;

  const targetCheck = readPercents("rbdDesign", { target });
  // What an answer is for: the diagram and every setting. Change one and the answer goes, with its
  // Apply (Dec 2026: a design for the question before was still on offer).
  const drawn = graphSignature(graph);
  const asked = JSON.stringify([tValue, goal, goal === "budget" ? budgetCost : target, useWeight && budget.weight,
    useVolume && budget.volume, mixing, included.map((n) => [n.id, row(n)])]);
  // So does a refusal: it was about the question before.
  const question = drawn + asked;
  const error = failed?.of === question ? failed.message : null;
  const setError = (message) => setFailed(message ? { message, of: question } : null);
  const needsTime = !timeless && !(Number(tValue) > 0);
  // The cost is the designed blocks' alone: say which blocks it leaves out.
  const notCosted = [...new Set([...fixed, ...designable.filter((n) => !row(n).include)].map(blockName))];
  const leavesOut = notCosted.length ? `Leaves out ${namesInShort(notCosted)}, which ${notCosted.length === 1 ? "stays" : "stay"} as drawn.` : "";

  // Nothing to design yet (#271) — nor, on a repairable diagram, any
  // intervals to choose: one next step for the whole tab.
  const gap = diagramGap(graph);
  if (gap) {
    return (
      <RbdEmptyState
        gap={gap}
        goal={graph.repairable ? "design it and choose its maintenance intervals" : "design for a target"}
        onBuild={onBuild}
      />
    );
  }

  if (graph.repairable) {
    // Nothing to design with yet — no purchase price, no scheduled maintenance and no
    // block with a life and a repair to plan for: one line on what the tab does, one on what it
    // needs, and the way there (a sample is read-only: a copy of it can be edited).
    const maintained = maintainedBlocks(graph);
    const priced = (graph.nodes || []).some((n) => ["component", "series", "parallel"].includes(n.type) && Number(n.data?.costs?.acquisition) > 0);
    if (!priced && !maintained.replacement.length && !maintained.proof_test.length && !unplannedBlocks(graph).length) {
      const need = designNeeds(graph);
      return (
        <EmptyState status className="rbd-gap" title={need.title} body={need.body}
          actions={[
            ...(need.calc && onCalc ? [{ id: "rbd-calc", label: "Go to the Calculator", onSelect: onCalc }] : []),
            ...(readOnly
              ? (onSaveCopy ? [{ id: "save-copy", label: "Save a copy to edit", onSelect: onSaveCopy }] : [])
              : (onBuild ? [{ id: "rbd-builder", label: "Go to the Builder", onSelect: onBuild }] : [])),
          ]} />
      );
    }
    // Repairable diagrams: the copies with the lowest total cost of ownership
    // (#99), and the maintenance and proof-test intervals chosen together (#228).
    // The one that has something to work on comes first.
    const parts = [
      <RbdCheapestDesign key="copies" graph={graph} onApply={onApply} onView={onView} onCosts={onCosts} />,
      <RbdIntervals key="intervals" graph={graph} onApply={onApply} onView={onView} />,
    ];
    const left = designLeavesOut(graph);
    return <>{left && <p className="text-muted">{left.line}</p>}{priced ? parts : parts.reverse()}</>;
  }

  const payloadBlocks = () =>
    included.map((n) => {
      const r = row(n);
      const amounts = (x) => ({
        cost: num(x.cost),
        ...(useWeight && x.weight !== "" ? { weight: num(x.weight) } : {}),
        ...(useVolume && x.volume !== "" ? { volume: num(x.volume) } : {}),
      });
      return {
        id: n.id,
        name: "Current",
        ...amounts(r),
        max_copies: num(r.max),
        required: num(r.required),
        strategy: r.strategy,
        switching: num(r.switching),
        types: r.types.map((ty) => ({ name: ty.name, model: ty.model, ...amounts(ty) })),
      };
    });

  const find = async () => {
    if (goal === "target" && !targetCheck.ready) return;
    setPhase("working");
    setError(null);
    const blocks = payloadBlocks();
    const limits = {
      ...(goal === "budget" ? { cost: num(budgetCost) } : {}),
      ...(useWeight && budget.weight !== "" ? { weight: num(budget.weight) } : {}),
      ...(useVolume && budget.volume !== "" ? { volume: num(budget.volume) } : {}),
    };
    try {
      const result = await designRbd({
        graph,
        t: num(tValue),
        blocks,
        budget: Object.keys(limits).length ? limits : null,
        target: goal === "target" ? targetCheck.fractions.target : null,
        mixing,
      });
      setRun({ result, blocks, drawn, asked });
      setPicked(null);
    } catch (e) {
      setRun(null); // the design before was for another question
      setError(e.message);
    } finally {
      setPhase("idle");
    }
  };

  const result = run?.result;
  const stale = run != null && (run.drawn !== drawn || run.asked !== asked);
  const shown = result ? (picked == null ? result.design : result.front[picked]) : null;
  const unit = graph.unit ? ` ${graph.unit}` : "";
  const hasTypes = included.some((n) => row(n).types.length > 0);

  const apply = async () => {
    setError(null);
    try {
      const res = await applyRbdDesign({
        graph,
        blocks: run.blocks,
        design: shown.blocks,
        t: result.t,
      });
      // Common-cause groups too: a grouped block's copies join its group.
      const prev = { nodes: graph.nodes, edges: graph.edges, ccf_groups: graph.ccf_groups || [] };
      onApply(res.graph);
      setApplied({
        prev,
        reliability: res.reliability,
        notes: res.notes || [],
        sig: graphSignature({ ...graph, ...res.graph }),
      });
    } catch (e) {
      setError(e.message);
    }
  };
  const undo = () => {
    onApply(applied.prev);
    setApplied(null);
  };
  const appliedCurrent = applied && applied.sig === drawn;

  return (
    <div className="rbd-design">
      <p className="text-muted rbd-design-intro">
        Choose how many copies of each block to fit: the most reliable design within a budget, or
        the cheapest one that reaches a target reliability at the mission time. Exact, and free.
      </p>

      <div className="calc-controls rbd-design-goal">
        {!timeless && (
          <Field label="Mission time">
            <QuantityInput label={`Mission time${graph.unit ? ` (${graph.unit})` : ""}`} unit={graph.unit ? unitInText(graph.unit) : null} chars={8}
                           min="0" value={tValue} onChange={(v) => set({ t: v })} />
          </Field>
        )}
        <div className="calc-t">
          <span>Goal</span>
          <SegmentedControl
            label="Goal"
            value={goal}
            onChange={(v) => set({ goal: v })}
            options={[
              { value: "budget", label: "Most reliable within a budget" },
              { value: "target", label: "Cheapest to reach a target" },
            ]}
          />
        </div>
        {goal === "budget" ? (
          <Field label={notCosted.length ? "Total cost of the designed blocks" : "Total cost of the design"} title="What the designed blocks may cost in all: as drawn, plus any copies added"
                 help={[spendWords(currentCost, Number(budgetCost)), leavesOut].filter(Boolean).join(" ")}>
            <TextInput
              type="number" inputMode="decimal" min="0" step="any" value={budgetCost}
              onChange={(e) => setLimit("cost", e.target.value)}
            />
          </Field>
        ) : (
          <PercentField label="Target reliability" value={target} onChange={(v) => set({ target: v })} check={targetCheck.checks.target} />
        )}
        {useWeight && (
          <Field label="Weight limit">
            <TextInput
              type="number" inputMode="decimal" min="0" step="any" placeholder="none" value={budget.weight}
              onChange={(e) => setLimit("weight", e.target.value)}
            />
          </Field>
        )}
        {useVolume && (
          <Field label="Volume limit">
            <TextInput
              type="number" inputMode="decimal" min="0" step="any" placeholder="none" value={budget.volume}
              onChange={(e) => setLimit("volume", e.target.value)}
            />
          </Field>
        )}
      </div>

      <div className="rbd-design-toggles">
        <Checkbox checked={useWeight} onChange={(e) => set({ weight: e.target.checked })} label="Weight" />
        <Checkbox checked={useVolume} onChange={(e) => set({ volume: e.target.checked })} label="Volume" />
        <Checkbox title="With alternative types, a block's copies may be of different types"
                  checked={mixing} onChange={(e) => set({ mixing: e.target.checked })} label="Mix types within a block" />
      </div>

      {designable.length === 0 ? (
        <p className="text-muted">
          Add components with non-repairable models on the Builder tab — each one can then be given copies.
        </p>
      ) : (
        <ScrollCue className="rbd-design-scroll rbd-design-grid">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>Block</th>
                <th>Now <ColumnTip about="Now">Copies as drawn</ColumnTip></th>
                <th>Unit cost</th>
                {useWeight && <th>Weight</th>}
                {useVolume && <th>Volume</th>}
                <th>Max copies <ColumnTip about="Max copies">The most copies of this block. To leave a block as it&rsquo;s drawn, untick it.</ColumnTip></th>
                <th>Must work <ColumnTip about="Must work">How many copies must work (k-out-of-n)</ColumnTip></th>
                <th className="lbl">Redundancy</th>
                <th className="lbl">Types</th>
              </tr>
            </thead>
            <tbody>
              {designable.map((n) => {
                const r = row(n);
                const off = !r.include;
                return [
                  <tr key={n.id} className={off ? "off" : ""}>
                    <td className="rbd-design-block">
                      <Checkbox title={off ? "Stays as drawn" : "Designed"}
                                checked={r.include} onChange={(e) => update(n.id, { include: e.target.checked })}
                                label={<span>
                                  <b>{n.data.label || n.id}</b>
                                  <small className="text-muted xs" title={modelSummary(n.data.model)}>{lifeLine(n.data.model, graph.unit)}</small>
                                </span>} />
                    </td>
                    <td>{n.type === "parallel" ? Math.max(Number(n.data.n) || 1, 1) : 1}</td>
                    <td><TextInput size="compact" className="rbd-design-num" aria-label={`${blockName(n)}: unit cost`} type="number" inputMode="decimal" min="0" step="any" disabled={off} value={r.cost} onChange={(e) => update(n.id, { cost: e.target.value })} /></td>
                    {useWeight && (
                      <td><TextInput size="compact" className="rbd-design-num" aria-label={`${blockName(n)}: weight`} type="number" inputMode="decimal" min="0" step="any" disabled={off} placeholder="0" value={r.weight} onChange={(e) => update(n.id, { weight: e.target.value })} /></td>
                    )}
                    {useVolume && (
                      <td><TextInput size="compact" className="rbd-design-num" aria-label={`${blockName(n)}: volume`} type="number" inputMode="decimal" min="0" step="any" disabled={off} placeholder="0" value={r.volume} onChange={(e) => update(n.id, { volume: e.target.value })} /></td>
                    )}
                    <td><TextInput size="compact" className="rbd-design-num sm" aria-label={`${blockName(n)}: max copies`} type="number" inputMode="numeric" min="1" max={MAX_COPIES} step="1" disabled={off} value={r.max} onChange={(e) => update(n.id, { max: e.target.value })} /></td>
                    <td>
                      <TextInput
                        size="compact" className="rbd-design-num sm" aria-label={`${blockName(n)}: copies that must work`} type="number" inputMode="numeric" min="1" step="1"
                        disabled={off || r.strategy !== "active"}
                        title={r.strategy !== "active" ? "Standby spares run one unit at a time" : undefined}
                        value={r.strategy !== "active" ? "1" : r.required}
                        onChange={(e) => update(n.id, { required: e.target.value })}
                      />
                    </td>
                    <td className="lbl">
                      <div className="rbd-design-strategy">
                        <Select
                          value={r.strategy}
                          disabled={off}
                          onChange={(v) => update(n.id, { strategy: v, ...(v !== "active" ? { required: "1" } : {}) })}
                          options={STRATEGIES}
                        />
                        {r.strategy !== "active" && (
                          <label className="rbd-design-switch" title="Chance a spare starts when called (one that fails to start is skipped and the next tried), as on a standby block">
                            <span>starts</span>
                            <TextInput size="compact" className="rbd-design-num sm" aria-label={`${blockName(n)}: chance a spare starts`} type="number" inputMode="decimal" min="0" max="1" step="any" disabled={off} value={r.switching} onChange={(e) => update(n.id, { switching: e.target.value })} />
                          </label>
                        )}
                      </div>
                    </td>
                    <td className="lbl">
                      <button
                        type="button"
                        className="link"
                        disabled={off || r.types.length >= MAX_TYPES}
                        onClick={() => {
                          update(n.id, {
                            types: [...r.types, { name: `Type ${r.types.length + 2}`, model: null, cost: r.cost, weight: "", volume: "" }],
                          });
                          setModelFor({ id: n.id, index: r.types.length });
                        }}
                      >
                        + type
                      </button>
                    </td>
                  </tr>,
                  ...r.types.map((ty, i) => (
                    <tr key={`${n.id}-t${i}`} className={"rbd-design-type" + (off ? " off" : "")}>
                      <td className="rbd-design-block">
                        <span className="rbd-design-type-name">
                          <TextInput size="compact" value={ty.name} disabled={off} onChange={(e) => updateType(n.id, i, { name: e.target.value })} aria-label="Type name" />
                          <button type="button" className="link" disabled={off} onClick={() => setModelFor({ id: n.id, index: i })}>
                            {ty.model ? lifeLine(ty.model, graph.unit) : "Set non-repairable model"}
                          </button>
                        </span>
                      </td>
                      <td />
                      <td><TextInput size="compact" className="rbd-design-num" aria-label={`${ty.name || `Type ${i + 2}`}: unit cost`} type="number" inputMode="decimal" min="0" step="any" disabled={off} value={ty.cost} onChange={(e) => updateType(n.id, i, { cost: e.target.value })} /></td>
                      {useWeight && (
                        <td><TextInput size="compact" className="rbd-design-num" aria-label={`${ty.name || `Type ${i + 2}`}: weight`} type="number" inputMode="decimal" min="0" step="any" disabled={off} placeholder="0" value={ty.weight} onChange={(e) => updateType(n.id, i, { weight: e.target.value })} /></td>
                      )}
                      {useVolume && (
                        <td><TextInput size="compact" className="rbd-design-num" aria-label={`${ty.name || `Type ${i + 2}`}: volume`} type="number" inputMode="decimal" min="0" step="any" disabled={off} placeholder="0" value={ty.volume} onChange={(e) => updateType(n.id, i, { volume: e.target.value })} /></td>
                      )}
                      <td colSpan={3} className="lbl rbd-design-type-note text-muted sm">alternative type</td>
                      <td className="lbl">
                        <button
                          type="button" className="ghost sm" disabled={off} title="Remove"
                          aria-label={`Remove ${ty.name || `type ${i + 2}`}`}
                          onClick={() => update(n.id, { types: r.types.filter((_, j) => j !== i) })}
                        >
                          ×
                        </button>
                      </td>
                    </tr>
                  )),
                ];
              })}
            </tbody>
          </table>
        </ScrollCue>
      )}
      {fixed.length > 0 && (
        <p className="text-muted rbd-design-fixed">
          Stay as drawn —{" "}
          {Object.entries(
            fixed.reduce((groups, n) => {
              const kind = repeated.has(n.id) ? "repeated block"
                : DESIGNABLE.has(n.type) ? "no life yet" : KIND_NAMES[n.type] || n.type;
              return { ...groups, [kind]: [...(groups[kind] || []), n.data?.label || n.id] };
            }, {})
          )
            .map(([kind, labels]) => `${kind}: ${[...new Set(labels)].join(", ")}`)
            .join("; ")}
          . Only single components and parallel blocks of identical units can be given copies.
        </p>
      )}

      <div className="rbd-calc-actions">
        <button type="button" onClick={find} disabled={phase === "working" || included.length === 0 || needsLife.length > 0 || needsTime || (goal === "target" && !targetCheck.ready)}>
          {phase === "working" ? "Finding design…" : result && !stale ? "Find again" : "Find design"}
        </button>
        {needsLife.length > 0 ? (
          <Reason>
            {namesInShort(needsLife.map((b) => b.label))} {needsLife.length === 1 ? "has" : "have"} no life yet, so no design can be worked out.
            {onBuild && !readOnly && <> <button type="button" className="link" onClick={onBuild}>Give {needsLife.length === 1 ? "it" : "them"} one on the Builder tab</button></>}
          </Reason>
        ) : needsTime && <Reason>Type a mission time first</Reason>}
        {stale && !appliedCurrent && (
          <span className="text-muted">{run.drawn !== drawn ? "The diagram has changed" : "The settings have changed"}: find the design again.</span>
        )}
        {unpriced && <span className="text-muted sm">Every unit costs 1 until you type its Unit cost, so the cost here counts units.</span>}
      </div>

      {error && <Callout tone="danger">{error}</Callout>}

      {appliedCurrent && (
        <Card className="note rbd-design-applied cluster justify-between gap-3" role="status">
          <p>
            <b>Drawn on the diagram — not saved.</b> Its reliability{!timeless && ` at t = ${formatNumber(result.t, { sig: 6 })}${unit && ` ${unitInText(unit)}`}`} is {fmtR(applied.reliability)}. Review it on the Builder tab, then Save RBD to keep it.
          </p>
          {applied.notes.map((note) => <p key={note}>{note}</p>)}
          <div className="actions flex-nowrap items-stretch">
            <button type="button" onClick={onView}>View the diagram</button>
            <button type="button" className="secondary" onClick={undo}>Undo</button>
          </div>
        </Card>
      )}

      {result && !stale && (
        <DesignResult
          result={result}
          shown={shown}
          picked={picked}
          onPick={setPicked}
          unit={unit}
          timeless={timeless}
          hasTypes={hasTypes}
          designable={designable}
          leavesOut={leavesOut}
          onApply={apply}
        />
      )}

      {modelFor && (
        <LifeModelModal
          initial={{ model: row(nodes.find((n) => n.id === modelFor.id)).types[modelFor.index]?.model }}
          onClose={() => {
            // A new type with no model yet is dropped when the picker is cancelled.
            const node = nodes.find((n) => n.id === modelFor.id);
            const types = row(node).types;
            if (!types[modelFor.index]?.model) update(modelFor.id, { types: types.filter((_, j) => j !== modelFor.index) });
            setModelFor(null);
          }}
          onSubmit={({ model }) => {
            updateType(modelFor.id, modelFor.index, { model });
            setModelFor(null);
          }}
        />
      )}
    </div>
  );
}

function DesignResult({ result, shown, picked, onPick, unit, timeless = false, hasTypes, designable, leavesOut, onApply }) {
  const extra = result.resources.filter((r) => r !== "cost");
  const nowCopies = Object.fromEntries(
    designable.map((n) => [n.id, n.type === "parallel" ? Math.max(Number(n.data.n) || 1, 1) : 1])
  );
  const front = result.front || [];
  const target = result.mode === "target" ? result.target : null;
  const falls = (d) => target != null && d.reliability < target;
  // No time to say where every block is one-shot.
  const R = timeless ? "Reliability" : `R(t = ${formatNumber(result.t, { sig: 6 })}${unit})`;
  const traces = [
    fitLine({
      x: front.map((d) => d.cost),
      y: front.map((d) => d.reliability),
      mode: "lines+markers",
      line: { shape: "hv" },
      marker: { color: ACCENT, size: 7 },
      name: "Best design for its cost",
      hovertemplate: "Cost %{x:,}<br>R(t) %{y:.6f}<extra>click to inspect</extra>",
    }),
    // Short of the target: hollow, as every point read as one that would do. Drawn over the curve's own
    // points, which take the click.
    front.some(falls) && {
      x: front.filter(falls).map((d) => d.cost),
      y: front.filter(falls).map((d) => d.reliability),
      type: "scatter",
      mode: "markers",
      marker: { color: SURFACE, size: 8, line: { color: ACCENT, width: 2 } },
      name: "Short of the target",
      hoverinfo: "skip",
    },
    {
      x: [result.current.cost],
      y: [result.current.reliability],
      type: "scatter",
      mode: "markers",
      marker: { color: DATA_INK, size: 10, symbol: "diamond", line: { color: SURFACE, width: 1.5 } },
      name: "As drawn",
      hovertemplate: "As drawn<br>Cost %{x:,}<br>R(t) %{y:.6f}<extra></extra>",
    },
    optimumMarker({
      x: [shown.cost],
      y: [shown.reliability],
      mode: "markers",
      marker: { size: 12 },
      name: picked == null ? (result.mode === "target" ? "Cheapest reaching the target" : "Best within the budget") : "Selected design",
      showlegend: true,
      hovertemplate: "Cost %{x:,}<br>R(t) %{y:.6f}<extra></extra>",
    }),
  ].filter(Boolean);
  const shapes = [];
  if (result.mode === "budget" && result.budget.cost != null) shapes.push(referenceShape({ x: result.budget.cost }));
  if (result.mode === "target") shapes.push(referenceShape({ y: result.target }));
  return (
    <div className="rbd-design-result">
      <div className="params">
        <div className="stat">
          <div className="value">{fmtAgainst(result.current.reliability, target)} → {fmtAgainst(shown.reliability, target)}</div>
          <div className="name">
            {R}, as drawn → design{target != null && ` (target ${formatNumber(target, { sig: 6 })}${shown.reliability < target ? ", not reached" : ""})`}
          </div>
        </div>
        <div className="stat">
          <div className="value">{formatNumber(result.current.cost, { sig: 6 })} → {formatNumber(shown.cost, { sig: 6 })}</div>
          <div className="name">
            Cost{result.mode === "budget" && result.budget.cost != null ? ` (budget ${formatNumber(result.budget.cost, { sig: 6 })})` : ""}
            {shown.cost != null && result.current.cost != null && shown.cost !== result.current.cost
              ? ` · ${shown.cost > result.current.cost ? "+" : "−"}${formatNumber(Math.abs(shown.cost - result.current.cost), { sig: 6 })} on the design as drawn`
              : ""}
            {leavesOut && `. ${leavesOut.replace(/\.$/, "")}`}
          </div>
        </div>
        {extra.map((r) => (
          <div className="stat" key={r}>
            <div className="value">{formatNumber(result.current.resources[r], { sig: 6 })} → {formatNumber(shown.resources[r], { sig: 6 })}</div>
            <div className="name">
              {r[0].toUpperCase() + r.slice(1)}
              {result.budget[r] != null ? ` (limit ${formatNumber(result.budget[r], { sig: 6 })})` : ""}
            </div>
          </div>
        ))}
      </div>
      {(result.common_cause || []).map((g) => (
        <p className="text-muted" key={g.id}>
          Common-cause group {g.members.join(" · ")} (β = {formatPercent(g.beta)}{g.basis === "probability" ? ", probability basis" : ""}) is included
          {g.designed.length
            ? ": extra copies are in the group, and the reliabilities count its common-cause failures."
            : " in every design's reliability."}
        </p>
      ))}
      {result.method === "greedy" && (
        <p className="text-muted">
          Too many combinations for a proven optimum in reasonable time, so this is the library's
          fast greedy search: usually optimal, not guaranteed. Fewer max copies or blocks gives an
          exact answer.
        </p>
      )}

      <div className="rbd-design-head cluster flex-nowrap items-baseline gap-4">
        <div className="rbd-section-head">
          {picked == null
            ? result.mode === "target"
              ? `Cheapest design reaching ${pctNear1(result.target)}`
              : "Most reliable design within the budget"
            : "Selected from the trade-off curve"}
        </div>
        {picked != null && (
          <button type="button" className="link" onClick={() => onPick(null)}>
            Back to the {result.mode === "target" ? "cheapest" : "best"} design
          </button>
        )}
      </div>
      <div className="table-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Block</th>
              <th>Now</th>
              <th className="lbl">Design</th>
              {hasTypes && <th className="lbl">Types</th>}
              <th>Cost</th>
              {extra.map((r) => <th key={r}>{r[0].toUpperCase() + r.slice(1)}</th>)}
            </tr>
          </thead>
          <tbody>
            {shown.blocks.map((b) => (
              <tr key={b.id} className={b.copies !== nowCopies[b.id] ? "changed" : ""}>
                <td>{b.label}</td>
                <td>{nowCopies[b.id] ?? "—"}</td>
                <td className="lbl">{arrangement(b)}</td>
                {hasTypes && <td className="lbl">{b.mix.map((m) => `${m.copies}× ${m.name}`).join(", ")}</td>}
                <td>{formatNumber(b.resources.cost, { sig: 6 })}</td>
                {extra.map((r) => <td key={r}>{formatNumber(b.resources[r], { sig: 6 })}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="rbd-calc-actions">
        <button type="button" onClick={onApply} title="Draw this design on the canvas — nothing is saved until you save">
          Apply to diagram
        </button>
        <span className="text-muted">Draws the design on the canvas for you to review; nothing is saved until you press Save (or Save as new, to keep this diagram as it is).</span>
      </div>

      {front.length > 1 && (
        <>
          <div className="rbd-section-head">Cost–reliability trade-off</div>
          <Plot
            download="Cost and reliability trade-off"
            data={traces}
            layout={{
              height: 380,
              xaxis: { title: { text: "Cost" } },
              yaxis: { title: { text: R } },
              shapes,
              hovermode: "closest",
            }}
            onClick={(ev) => {
              const p = ev?.points?.[0];
              if (p && p.curveNumber === 0) onPick(p.pointIndex);
            }}
          />
          <p className="text-muted m-0">
            Each point is the most reliable design for its cost
            {extra.length ? ` within the ${extra.join(" and ")} limits` : ""}. Click one to
            inspect it and apply it instead.
            {result.front_note ? ` ${result.front_note}` : ""}
          </p>
        </>
      )}
      {front.length <= 1 && result.front_note && <p className="text-muted">{result.front_note}</p>}
    </div>
  );
}
