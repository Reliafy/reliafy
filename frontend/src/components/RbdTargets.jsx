import { useEffect, useMemo, useState } from "react";
import Fold from "./ui/Fold.jsx";
import { allocateRbd } from "../api.js";
import { diagramGap } from "../rbdReadiness.js";
import { pctNear1 } from "../rbdCapacity.js";
import { furthestFirst, heldWords, neededLife, neededRepair, neededText, needsDiagram, toGain } from "../rbdTargets.js";
import { formatNumber, roundSig } from "../format.js";
import { keepTab, tabSettings } from "../tabSettings.js";
import { needsNoTime, sameAtAnyTime } from "../oneShot.js";
import { csvFileName } from "../csv.js";
import { hasCapacity } from "../rbdCapacity.js";
import CsvButton from "./CsvButton.jsx";
import RbdDiagramView from "./RbdDiagramView.jsx";
import RbdEmptyState from "./RbdEmptyState.jsx";
import Select from "./Select.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { graphSignature } from "./RbdValidation.jsx";
import { unitAbbr } from "./rbdModelText.js";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { percentApiMessage } from "../percent.js";
import "./RbdTargets.css";
import "./RbdDesignPanel.css";
import ScrollCue from "./ui/ScrollCue.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Callout from "./ui/Callout.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import Reason from "./ui/Reason.jsx";

// The Targets tab (#53): design to a system target. Enter a target — a
// reliability at a mission time, or a repairable diagram's long-run
// availability — pick a method, and see what each block needs against what it
// has now. The allocation comes from RePyability; nothing is saved.

// The methods, in plain words: what each does, when to use it, and its limits
// (after RePyability's comparison of them).
export const NONREPAIRABLE_METHODS = [
  {
    value: "cost_based",
    label: "Cost-based",
    what: "The cheapest way to the target: improving a block costs more the closer it gets to its best, and rises faster for a block that is hard to improve.",
    use: "Any diagram, when you know roughly how far and how easily each block can be improved (under Settings for each block).",
    limits: "The cost is a model, not your prices: it ranks the effort, it doesn't price it.",
  },
  {
    value: "improvement",
    label: "Improvement",
    what: "Cuts every block's chance of failing by the same factor, keeping their ratios. Fixed blocks stay as they are.",
    use: "Improving an existing design evenly, holding blocks you can't change.",
    limits: "A block that is already very good is asked to improve by the same factor as a weak one.",
  },
  {
    value: "minimum_effort",
    label: "Minimum effort",
    what: "Raises only the weakest blocks, to one common level, and leaves the rest as they are: the least total improvement.",
    use: "A series system whose weak blocks can be improved.",
    limits: "Series systems only (every block on the one path).",
  },
  {
    value: "simple",
    label: "Simple (weighted)",
    what: "Starts every block at 50% and makes the smallest change that meets the target; the blocks that matter most to the system move furthest. A weight makes a block take more or less of the change.",
    use: "Early design, from the diagram alone, before you have block data.",
    limits: "Ignores how reliable the blocks are today, so a block you can't change isn't held at its figure: use Equal for that.",
  },
  {
    value: "equal",
    label: "Equal",
    what: "Every block gets the same reliability. Fixed blocks stay as they are, and the rest share what's left.",
    use: "A quick first budget when nothing is known about the blocks.",
    limits: "Asks as much of a simple, reliable block as of a complex, weak one.",
  },
];

// These read the diagram alone: they run before any block has a life.
const STRUCTURE_METHODS = ["equal", "simple"];

export const REPAIRABLE_METHODS = [
  {
    value: "availability",
    label: "Availability",
    what: "The availability each block needs, and the longer mean life (at today's repair time) or the shorter repair time (at today's mean life) that gives it.",
    use: "Setting availability targets for suppliers or maintenance, block by block.",
    limits: "Blocks with scheduled maintenance, proof tests, standby, instant repair or a common-cause group keep theirs, and every repair must have a crew.",
  },
  {
    value: "mttf_mttr",
    label: "Mean life and repair time",
    what: "The cheapest pair of mean life and repair time for each block: a longer life or a quicker repair, whichever costs less at the margin.",
    use: "Choosing between reliability and maintainability improvements; or repair times only (maintainability allocation).",
    limits: "As for availability; the cost is a model that ranks the effort, not your prices.",
  },
];

const APPORTION = [
  { value: "cost_based", label: "Cost-based" },
  { value: "improvement", label: "Improvement" },
  { value: "minimum_effort", label: "Minimum effort (series)" },
  { value: "equal", label: "Equal" },
];

// The per-block options each method reads, and what each is called on the fold's line.
const COLUMN_NAMES = { fixed: "fixed", weight: "weight", max: "best it can reach", feasibility: "how easily it improves",
  max_mttf: "longest life", min_mttr: "shortest repair" };
const COLUMNS = {
  equal: ["fixed"],
  simple: ["weight"],
  minimum_effort: [],
  improvement: ["fixed", "weight"],
  cost_based: ["fixed", "max", "feasibility"],
  availability: ["fixed"],
  "availability:improvement": ["fixed", "weight"],
  "availability:cost_based": ["fixed", "max", "feasibility"],
  mttf_mttr: ["fixed", "max_mttf", "min_mttr", "mttf_feasibility", "mttr_feasibility"],
};

const num = (v) => (v === "" || v == null ? null : Number(v));

function MethodHelp({ methods }) {
  return (
    <Fold className="rbd-targets-help" title="How the methods compare">
      <ScrollCue className="rbd-targets-help-scroll">
        <table className="table">
          <thead>
            <tr><th>Method</th><th>What it does</th><th>Use it for</th><th>Limits</th></tr>
          </thead>
          <tbody>
            {methods.map((m) => (
              <tr key={m.value}>
                <td><b>{m.label}</b></td>
                <td>{m.what}</td>
                <td>{m.use}</td>
                <td>{m.limits}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </Fold>
  );
}

// The settings that can put a target out of reach, by the block that has them.
function limitsInUse(blocks, opts, columns) {
  const named = (test) => blocks.filter((n) => test(opts[n.id] || {})).map((n) => n.data?.label || n.id).join(", ");
  const set = (o, k) => o[k] !== undefined && o[k] !== "";
  const fixed = columns.includes("fixed") ? named((o) => o.fixed) : "";
  const none = columns.includes("weight") ? named((o) => set(o, "weight") && Number(o.weight) === 0) : "";
  const limit = named((o) => ["max", "max_mttf", "min_mttr"].some((k) => columns.includes(k) && set(o, k)));
  return [fixed && `Fixed: ${fixed}.`, none && `Weight 0: ${none}.`, limit && `With a limit: ${limit}.`].filter(Boolean);
}

// ``needsLife``: the blocks with no life model yet ([{id, label}], the builder's own check). ``kept``
// and ``onKeep``: the tab's settings as the diagram keeps them (tabSettings.js), and what changes them.
// ``askedTime``: the time typed in the Calculator, which the mission time starts at.
// ``onDesign``: goes to the Design tab.
export default function RbdTargets({ graph, onBuild, onDesign = null, needsLife = [], kept = null, onKeep = null, askedTime = null }) {
  const repairable = !!graph.repairable;
  const nodes = graph.nodes || [];
  const blocks = useMemo(
    () => nodes.filter((n) => !["input", "output", "knode"].includes(n.type) && !n.data?.repeat_of),
    [nodes]
  );
  const methods = repairable ? REPAIRABLE_METHODS : NONREPAIRABLE_METHODS;
  const [own, setOwn] = useState(null);
  const keep = onKeep || setOwn;
  const { method, apportion, levers, target, t, blocks: opts } = tabSettings(onKeep ? kept : own, "targets", askedTime);
  const set = (patch) => keep((k) => keepTab(k, "targets", patch, null, askedTime));
  const [phase, setPhase] = useState("idle");
  const [error, setError] = useState(null); // {message, reachable?, held?}
  const [run, setRun] = useState(null); // {result, sig}

  // Before the blocks have lives, Equal: the methods that start from today's figures can't run yet.
  const bare = repairable ? [] : needsLife;
  const first = bare.length ? "equal" : methods[0].value;
  const chosen = methods.some((m) => m.value === method) ? method : first;
  const needsLives = bare.length > 0 && !STRUCTURE_METHODS.includes(chosen);
  const about = methods.find((m) => m.value === chosen);
  const targetValue = target ?? (repairable ? "99.9" : "99");
  // Every block works or doesn't, whatever the time: none is asked for.
  const timeless = !repairable && needsNoTime(nodes);
  const tValue = timeless ? "" : t;
  const sig = graphSignature(graph);
  const unit = graph.unit || "";
  const u = unitAbbr(unit) ? ` ${unitAbbr(unit)}` : unit ? ` ${unit.toLowerCase()}` : "";
  const columnKey = chosen === "availability" && COLUMNS[`availability:${apportion}`] ? `availability:${apportion}` : chosen;
  const columns = COLUMNS[columnKey] || [];

  // What an answer, or a refusal, is for: the diagram and every setting.
  const asked = JSON.stringify([chosen, targetValue, tValue, sig, columns, opts, apportion, levers]);
  useEffect(() => { setError(null); }, [asked]);

  const gap = diagramGap(graph);
  if (gap) return <RbdEmptyState gap={gap} goal="set a target for it" note="The target is saved with the diagram." onBuild={onBuild} />;

  const setOpt = (id, key, value) => keep((k) => {
    const rows = tabSettings(k, "targets").blocks;
    return keepTab(k, "targets", { blocks: { ...rows, [id]: { ...rows[id], [key]: value } } }, new Set(nodes.map((n) => n.id)), askedTime);
  });
  // Equal and Simple read the diagram alone, but a block held where it is needs a figure to be held at.
  const lifeless = new Set(bare.map((b) => b.id));
  const held = columns.includes("fixed") ? blocks.filter((n) => opts[n.id]?.fixed && !lifeless.has(n.id)) : [];
  const timeOptional = STRUCTURE_METHODS.includes(chosen) && !held.some((n) => !sameAtAnyTime([n]));
  const needsTime = !repairable && !timeless && !timeOptional && !(Number(tValue) > 0);
  const options = () => {
    const out = {};
    const pick = (key, scale = 1) => {
      const m = {};
      for (const n of blocks) {
        const v = opts[n.id]?.[key];
        if (v !== undefined && v !== "") m[n.id] = Number(v) / scale;
      }
      return Object.keys(m).length ? m : null;
    };
    if (columns.includes("fixed")) {
      if (held.length) out.fixed = held.map((n) => n.id);
    }
    if (columns.includes("weight")) out.weights = pick("weight");
    if (columns.includes("max")) out.max = pick("max", 100);
    if (columns.includes("feasibility")) out.feasibility = pick("feasibility");
    if (columns.includes("max_mttf")) out.max_mttf = pick("max_mttf");
    if (columns.includes("min_mttr")) out.min_mttr = pick("min_mttr");
    if (columns.includes("mttf_feasibility")) out.mttf_feasibility = pick("mttf_feasibility");
    if (columns.includes("mttr_feasibility")) out.mttr_feasibility = pick("mttr_feasibility");
    if (chosen === "availability") out.availability_method = apportion;
    if (chosen === "mttf_mttr") out.levers = levers;
    for (const k of Object.keys(out)) if (out[k] == null) delete out[k];
    return out;
  };

  const targetCheck = readPercents("rbdTargets", { target: targetValue });
  const allocate = async (goal = targetValue) => {
    const goalPct = readPercents("rbdTargets", { target: goal });
    if (!goalPct.ready) return;
    setPhase("working");
    setError(null);
    try {
      const result = await allocateRbd({
        graph,
        target: goalPct.fractions.target,
        method: chosen,
        t: repairable ? null : num(tValue),
        options: options(),
      });
      setRun({ result, sig, method: about.label,
        unweighted: chosen === "simple" ? blocks.filter((n) => Number(opts[n.id]?.weight || 1) === 0).map((n) => n.id) : [],
        asked: JSON.stringify([chosen, goal, tValue, sig, columns, opts, apportion, levers]) });
    } catch (e) {
      setRun(null);
      setError({ message: percentApiMessage(e.message), reachable: e.data?.reachable || null, held: e.data?.held || [] });
    } finally {
      setPhase("idle");
    }
  };

  const result = run?.result;
  const stale = run != null && run.asked !== asked;
  const measure = repairable ? "availability" : "reliability";

  // An unreachable target: the range, and one step to the most it can reach.
  const reach = error?.reachable;
  const reachable = reach && reach.high > 0
    ? Number((Math.floor(reach.high * (reach.high_reached ? 1e5 : 1e5 - 1e-3)) / 1e3).toFixed(3))
    : null;

  const canTry = reachable != null && reachable > 0 && reach.high_reached;
  const inUse = limitsInUse(blocks, opts, columns);
  // With the server's own figures for the blocks it held, only the limits are left to name.
  const limits = !reach ? [] : [heldWords(error.held, reach.high), ...inUse.filter((l) => !error.held.length || l.startsWith("With a limit"))].filter(Boolean);

  return (
    <div className="rbd-targets">
      <p className="text-muted rbd-targets-intro">
        Set a target for the whole system and see what each block needs to meet it. Exact, and free.
        {repairable && (hasCapacity(graph)
          ? <> The target here is the share of time with any output in the long run, not the share of the output. To check
              a guarantee on output or on hours, month by month, use <b>Guaranteed output or availability</b> on the Calculator tab.</>
          : <> To check a guarantee month by month, use <b>Guaranteed availability</b> on the Calculator tab.</>)}
      </p>

      <div className="calc-controls rbd-targets-controls">
        <PercentField label={`Target ${repairable ? "availability" : "reliability"}`} value={targetValue}
          onChange={(v) => set({ target: v })} check={targetCheck.checks.target} />
        {!repairable && !timeless && (
          <Field label="Mission time" optional={timeOptional}>
            <QuantityInput label={`Mission time${unit ? ` (${unit.toLowerCase()})` : ""}`} unit={unit ? unit.toLowerCase() : null}
                           min="0" chars={8} value={tValue} onChange={(v) => set({ t: v })} />
          </Field>
        )}
        <Field label="Method" className="rbd-targets-method">
          <Select value={chosen} onChange={(v) => set({ method: v })} options={methods.map((m) => ({ value: m.value, label: m.label }))} />
        </Field>
        {chosen === "availability" && (
          <Field label="Apportion by" className="rbd-targets-method">
            <Select value={apportion} onChange={(v) => set({ apportion: v })} options={APPORTION} />
          </Field>
        )}
        {chosen === "mttf_mttr" && (
          <div className="calc-t">
            <span>Change</span>
            <SegmentedControl
              label="Change"
              value={levers}
              onChange={(v) => set({ levers: v })}
              options={[
                { value: "both", label: "Both" },
                { value: "mttf", label: "Mean life" },
                { value: "mttr", label: "Repair time" },
              ]}
            />
          </div>
        )}
        <button type="button" onClick={() => allocate()} disabled={phase === "working" || !blocks.length || !targetCheck.ready || needsLives || needsTime}>
          {phase === "working" ? "Allocating…" : "Allocate"}
        </button>
        {needsTime && !needsLives && <Reason>Type a mission time first</Reason>}
        {needsLives && (
          <Reason>{about.label} starts from how reliable each block is now, and {bare.length === 1 ? "this one has" : "these have"} no
            life yet: {bare.map((b) => b.label).join(", ")}. Equal and Simple (weighted) need none.</Reason>
        )}
      </div>
      <p className="rbd-targets-about">{about.what} <span className="text-muted">{about.limits}</span></p>
      <MethodHelp methods={methods} />

      {columns.length > 0 && (
        <Fold className="rbd-targets-advanced" title="Settings for each block"
              summary={inUse.join(" ") || columns.map((c) => COLUMN_NAMES[c]).filter(Boolean).join(", ")}>
          <ScrollCue className="rbd-design-scroll rbd-targets-grid">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th>Block</th>
                  {columns.includes("fixed") && <th>Fixed <ColumnTip about="Fixed">Keeps what it has now</ColumnTip></th>}
                  {columns.includes("weight") && <th>Weight <ColumnTip about="Weight">A larger weight takes more of the change. At 0 the block takes none and stays where the method starts it. Blank counts as 1.</ColumnTip></th>}
                  {columns.includes("max") && <th>Best (%) <ColumnTip about="Best (%)">{`The most this block's ${measure} can reach (default: towards 100%)`}</ColumnTip></th>}
                  {columns.includes("feasibility") && <th>Feasibility <ColumnTip about="Feasibility">How easily it improves, 0 to 0.99 (default 0.5): higher is easier</ColumnTip></th>}
                  {columns.includes("max_mttf") && <th>Longest life{u} <ColumnTip about="Longest life">The longest mean life it can reach</ColumnTip></th>}
                  {columns.includes("min_mttr") && <th>Shortest repair{u} <ColumnTip about="Shortest repair">The shortest repair time it can reach</ColumnTip></th>}
                  {columns.includes("mttf_feasibility") && <th>Life feasibility <ColumnTip about="Life feasibility">How easily its mean life rises, 0 to 0.99 (default 0.5)</ColumnTip></th>}
                  {columns.includes("mttr_feasibility") && <th>Repair feasibility <ColumnTip about="Repair feasibility">How easily its repair time falls, 0 to 0.99 (default 0.5)</ColumnTip></th>}
                </tr>
              </thead>
              <tbody>
                {blocks.map((n) => {
                  const o = opts[n.id] || {};
                  const field = (key, props = {}) => (
                    <td>
                      <TextInput
                        size="compact" className="rbd-design-num" type="number" inputMode="decimal" step="any" min="0" placeholder="—"
                        aria-label={`${n.data?.label || n.id}: ${key}`} disabled={columns.includes("fixed") && !!o.fixed}
                        value={o[key] ?? ""} onChange={(e) => setOpt(n.id, key, e.target.value)} {...props}
                      />
                    </td>
                  );
                  return (
                    <tr key={n.id}>
                      <td className="rbd-design-block">
                        {n.data?.label || n.id}
                        {columns.includes("fixed") && lifeless.has(n.id) && <span className="text-muted sm"> · no life yet to hold it at</span>}
                      </td>
                      {columns.includes("fixed") && (
                        <td>
                          <Checkbox
                            aria-label={`Fix ${n.data?.label || n.id}`} checked={!!o.fixed && !lifeless.has(n.id)} disabled={lifeless.has(n.id)}
                            onChange={(e) => setOpt(n.id, "fixed", e.target.checked)}
                          />
                        </td>
                      )}
                      {columns.includes("weight") && field("weight", { placeholder: "1" })}
                      {columns.includes("max") && field("max", { max: "100" })}
                      {columns.includes("feasibility") && field("feasibility", { max: "0.99" })}
                      {columns.includes("max_mttf") && field("max_mttf")}
                      {columns.includes("min_mttr") && field("min_mttr")}
                      {columns.includes("mttf_feasibility") && field("mttf_feasibility", { max: "0.99" })}
                      {columns.includes("mttr_feasibility") && field("mttr_feasibility", { max: "0.99" })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </ScrollCue>
        </Fold>
      )}

      {error && reach && (
        <ResultSummary
          tone="caveat"
          stats={[
            { label: `Target ${measure}`, value: `${String(targetValue).trim()}%`, hint: "not reachable this way", tone: "bad" },
            { label: `Reachable ${measure}`,
              value: reach.low != null ? `${pctNear1(reach.low)} to ${pctNear1(reach.high)}` : pctNear1(reach.high),
              hint: reach.high_reached ? undefined : "the upper end only if every other block never fails" },
          ]}
        >
          {limits.length > 0 && <p className="m-0">{limits.join(" ")}</p>}
          <div className="cluster gap-4">
            {canTry && (
              <button type="button" className="link" onClick={() => { set({ target: String(reachable) }); allocate(String(reachable)); }}>
                Try {reachable}%
              </button>
            )}
            {onDesign && !repairable && (
              <button type="button" className="link" onClick={onDesign}>Add copies of a block, on the Design tab</button>
            )}
          </div>
        </ResultSummary>
      )}
      {error && !reach && <Callout tone="danger">{error.message}</Callout>}

      {result && <TargetResult result={result} graph={graph} method={run.method} unweighted={run.unweighted} stale={stale}
                               changed={run.sig !== sig ? "diagram has" : "settings have"} unit={u} timeless={timeless} />}
    </div>
  );
}

// A diagram with more blocks than this is too small to read in the answer's picture.
const DRAWN_MOST = 20;

function TargetResult({ result, graph, method, stale, changed, unit, timeless, unweighted }) {
  const repairable = result.kind === "availability";
  const measure = repairable ? "availability" : "reliability";
  const rows = furthestFirst(result.blocks);
  const drawnNeeds = useMemo(() => needsDiagram(graph, result.blocks, unweighted), [graph.nodes, graph.edges, result]); // eslint-disable-line react-hooks/exhaustive-deps
  // A block with no life yet has no "now": nothing to compare its target with.
  const compared = rows.filter((b) => b.current != null);
  const free = compared.filter((b) => !b.fixed);
  const raise = free.filter((b) => b.required > b.current * (1 + 1e-9) + 1e-12);
  const known = result.system.current != null;
  const met = known && result.system.current >= result.target - 1e-12;
  const at = repairable || timeless || result.t == null ? "" : ` at ${formatNumber(result.t)}${unit}`;
  const showMeans = rows.some((b) => b.required_mttf != null);
  const showLevers = repairable && rows.some((b) => b.mttf != null);
  const life = (v) => (v == null ? "—" : `${formatNumber(v)}${unit}`);
  const inUnit = unit.trim() ? ` (${unit.trim()})` : "";
  // The table as a file, at full precision: what to send a supplier.
  const about = { [`Target ${measure}`]: result.target, ...(repairable || timeless || result.t == null ? {} : { [`Mission time${inUnit}`]: result.t }), Method: method };
  const csv = () => [
    ["Block", compared.length > 0 && `${measure} now`, `${measure} needed`, compared.length > 0 && `${measure} to gain`, showMeans && `Mean life needed${inUnit}`,
      showLevers && `Mean life to give it${inUnit}`, showLevers && `Repair time to give it${inUnit}`, ...Object.keys(about)],
    ...rows.map((b) => [b.label, compared.length > 0 && (b.current ?? ""), b.required, compared.length > 0 && (b.current == null ? "" : roundSig(b.required - b.current, 6)), showMeans && (b.required_mttf ?? ""),
      showLevers && (b.mttf ?? ""), showLevers && (b.mttr ?? ""), ...Object.values(about)]),
  ].map((r) => r.filter((v) => v !== false));

  return (
    <div className={"rbd-targets-result" + (stale ? " stale" : "")}>
      {stale && <Callout tone="warning">The {changed} changed since: allocate again to update.</Callout>}
      <ResultSummary
        stats={[
          { label: `Target ${measure}${at}`, value: pctNear1(result.target),
            ...(known ? { hint: met ? "met now" : "not met now", tone: met ? "good" : "bad" } : {}) },
          known && { label: "System now", value: pctNear1(result.system.current) },
          { label: "With these targets", value: pctNear1(result.system.allocated) },
          free.length > 0 && { label: "Blocks to improve", value: `${raise.length} of ${free.length}` },
        ].filter(Boolean)}
      />
      {rows.length > 1 && rows.length <= DRAWN_MOST && !stale && (
        <RbdDiagramView className="rbd-targets-diagram" inset graph={drawnNeeds}
                        label={`The diagram, with the ${measure} each block needs: ${rows.map((b) => `${b.label} ${neededText(b)}`).join(", ")}`} />
      )}
      <div className="cluster justify-between">
        <div className="rbd-section-head">What each block needs · {method}</div>
        <CsvButton rows={csv} filename={csvFileName(`${measure} targets`)} what="the targets" />
      </div>
      {rows.length > 1 && <p className="text-muted sm m-0">All together: the target is met when every block meets its own figure, not when one does.</p>}
      <ScrollCue className="rbd-design-scroll rbd-targets-grid">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Block</th>
              {compared.length > 0 && <th>Now</th>}
              <th>Needs</th>
              {compared.length > 0 && <th>To gain <ColumnTip about="To gain">{`What it needs less what it has now, in percentage points of ${measure}. The largest first.`}</ColumnTip></th>}
              {showMeans && <th>As a mean life{unit && ` (${unit.trim()})`} <ColumnTip about="As a mean life">The mean life (MTTF or MTBF) at a constant failure rate that gives it over the mission time: what to ask a supplier for</ColumnTip></th>}
              {showLevers && <th>Mean life <ColumnTip about="Mean life">The mean life that gives it, at today's repair time</ColumnTip></th>}
              {showLevers && <th>Repair time <ColumnTip about="Repair time">The repair time that gives it, at today's mean life</ColumnTip></th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((b) => {
              const up = b.current != null && b.required > b.current * (1 + 1e-9) + 1e-12;
              const down = b.current != null && b.required < b.current * (1 - 1e-9) - 1e-12;
              return (
                <tr key={b.id}>
                  <td className="rbd-design-block">
                    {b.label}
                    {b.fixed && <span className="text-muted sm"> · fixed</span>}
                    {unweighted.includes(b.id) && <span className="text-muted sm"> · weight 0: left where the method starts</span>}
                    {b.kept && !b.fixed && <span className="text-muted sm"> · keeps its own</span>}
                  </td>
                  {compared.length > 0 && <td>{pctNear1(b.current)}</td>}
                  <td className={up ? "rbd-targets-up" : ""}>
                    {neededText(b)}
                    {down && <span className="text-muted sm"> (can fall)</span>}
                  </td>
                  {compared.length > 0 && <td>{toGain(b)}</td>}
                  {showMeans && <td>{b.required_mttf == null ? "—" : neededLife(b.required_mttf)}</td>}
                  {showLevers && (
                    <td>{b.mttf == null ? "—" : result.method === "mttf_mttr" || Math.abs(b.mttf - b.current_mttf) > 1e-9 * b.current_mttf
                      ? <>{life(b.current_mttf)} → <b>{neededLife(b.mttf)}{unit}</b></> : life(b.current_mttf)}</td>
                  )}
                  {showLevers && (
                    <td>{b.mttr == null ? "—" : result.method === "mttf_mttr" || Math.abs(b.mttr - b.current_mttr) > 1e-9 * b.current_mttr
                      ? <>{life(b.current_mttr)} → <b>{neededRepair(b.mttr)}{unit}</b></> : life(b.current_mttr)}</td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollCue>
      {repairable && result.method === "availability" && (
        <p className="text-muted">Either the mean life or the repair time shown gives a block its availability (or any pair in the same ratio).</p>
      )}
      {result.notes?.length > 0 && (
        <ResultDetails summary="Notes">
          <ul className="rbd-targets-notes">
            {result.notes.map((n, i) => <li key={i}>{n}</li>)}
          </ul>
        </ResultDetails>
      )}
    </div>
  );
}
