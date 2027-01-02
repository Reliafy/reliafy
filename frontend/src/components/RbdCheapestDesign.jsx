import { useState } from "react";
import { cheapestRbdDesign } from "../api.js";
import { availabilityPct, downPct, HIGH_AVAILABILITY } from "./availabilityPrecision.js";
import { graphSignature } from "./RbdValidation.jsx";
import { fmtMoney } from "./AvailabilityCosts.jsx";
import { copiesText, horizonWords } from "../rbdOwnership.js";
import { unitInText } from "./unitText.js";
import Button from "./ui/Button.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import ProTag from "./ProTag.jsx";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { formatNumber } from "../format.js";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";
import Reason from "./ui/Reason.jsx";

import Card from "./ui/Card.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
// The Design tab for a repairable diagram (#99): how many copies of each block
// with a purchase price own the system at the lowest total cost over a
// horizon — buying them, running them (repairs, parts, maintenance, tests)
// and the lost production they save — optionally keeping it at least so
// available. RePyability's allocate_redundancy scores every design exactly.
// "Apply to diagram" draws the copies on the canvas, unsaved (as the
// non-repairable Design panel does). A discount rate (% a year, prefilled
// from the diagram's costs) makes every total a present value, and the design
// chosen the one with the lowest (#219). Trains (#227, RePyability 0.12): pick
// the blocks of a chain in series — a pump with its valve and motor — and the
// search weighs whole copies of it, each another path into the node the train
// feeds (a vote there gains a branch: 2-out-of-3 becomes 2-out-of-4).
// About four significant figures; above 99.9% with the downtime beside it.
const pct = (v) =>
  v == null || !Number.isFinite(v) ? "—" : v > HIGH_AVAILABILITY ? `${availabilityPct(v)} (down ${downPct(v)})` : availabilityPct(v);

export default function RbdCheapestDesign({ graph, onApply, onView, onCosts = null }) {
  const priced = (graph.nodes || []).filter((n) => ["component", "series", "parallel"].includes(n.type) && Number(n.data?.costs?.acquisition) > 0);
  const components = (graph.nodes || []).filter((n) => n.type === "component");
  const componentIds = new Set(components.map((n) => n.id));
  const [trainsDraft, setTrains] = useState([]); // [{name, blocks: [ids]}]
  const [singles, setSingles] = useState(true); // also copy priced blocks outside the trains
  // Blocks deleted from the canvas leave their trains.
  const trains = trainsDraft.map((t) => ({ ...t, blocks: t.blocks.filter((b) => componentIds.has(b)) }));
  const ownerOf = {};
  trains.forEach((t, i) => t.blocks.forEach((b) => { ownerOf[b] = i; }));
  const usedTrains = trains.filter((t) => t.blocks.length > 0);
  const addTrain = () => setTrains([...trains, { name: `Train ${trains.length + 1}`, blocks: [] }]);
  const updateTrain = (i, patch) => setTrains(trains.map((t, j) => (j === i ? { ...t, ...patch } : t)));
  const toggleBlock = (i, id) => {
    const t = trains[i];
    updateTrain(i, { blocks: t.blocks.includes(id) ? t.blocks.filter((b) => b !== id) : [...t.blocks, id] });
  };
  const [horizon, setHorizon] = useState(graph.costs?.horizon != null ? String(graph.costs.horizon) : "");
  const [floor, setFloor] = useState("");
  const floorPct = readPercents("rbdCheapest", { floor });
  const [discount, setDiscount] = useState(graph.costs?.discount_rate != null ? String(graph.costs.discount_rate) : "");
  const [phase, setPhase] = useState("idle");
  const [run, setRun] = useState(null); // {result, sig}
  const [error, setError] = useState(null);
  const [needsPro, setNeedsPro] = useState(false);
  const [applied, setApplied] = useState(null); // {prev, sig}
  const sig = graphSignature(graph);
  const unit = graph.unit ? ` ${unitInText(graph.unit)}` : "";

  const find = async () => {
    setPhase("working");
    setError(null);
    setNeedsPro(false);
    try {
      const result = await cheapestRbdDesign({
        graph,
        horizon: horizon === "" ? null : Number(horizon),
        minAvailability: floorPct.fractions.floor,
        discountRate: discount === "" ? 0 : Number(discount),
        trains: usedTrains.length ? usedTrains.map((t) => ({ name: t.name, blocks: t.blocks })) : null,
        blocks: usedTrains.length && !singles ? [] : null,
      });
      setRun({ result, sig });
    } catch (e) {
      setRun(null);
      if (e.status === 402 && e.code === "pro_required") setNeedsPro(true);
      else setError(e.message);
    } finally {
      setPhase("idle");
    }
  };

  const result = run?.result;
  const pv = result?.discount_rate > 0 ? ` (present value at ${result.discount_rate}% a year)` : "";
  const appliedCurrent = applied && applied.sig === sig;
  const stale = run != null && run.sig !== sig && !appliedCurrent;
  const apply = () => {
    // Common-cause groups too: a grouped block's copies join its group (#226).
    const prev = { nodes: graph.nodes, edges: graph.edges, ccf_groups: graph.ccf_groups || [] };
    onApply(result.graph);
    setApplied({ prev, sig: graphSignature({ ...graph, ...result.graph }) });
  };
  const undo = () => {
    onApply(applied.prev);
    setApplied(null);
  };

  return (
    <div className="rbd-design rbd-cheapest">
      <div className="ds-section-h">Copies of each block</div>
      <p className="text-muted mt-0">
        The cheapest design: how many copies of each block with a purchase price own this system at the
        lowest total cost — buying the copies, running them (repairs, parts, maintenance, tests), and the
        lost production they save. Every design is scored exactly.
      </p>
      {priced.length === 0 && (
        <Card className="note" role="status">
          Give at least one block a <b>purchase price</b> (double-click it on the Builder tab →
          Costs){Number(graph.costs?.downtime_rate) > 0 ? "" : <>, and set the <b>system downtime cost</b>{onCosts ? <> (<Button variant="link" size="sm" onClick={onCosts}>under Costs</Button>)</> : " under Costs"}</>}, so
          extra copies can be weighed against the downtime they save.
        </Card>
      )}
      {priced.length > 0 && (
        <>
          <div className="param-fields rbd-cheapest-inputs">
            <Field label="Ownership horizon" title="How long the system is owned: purchase prices plus running cost over this long." help={graph.unit || "time"} size="compact">
              <TextInput type="number" inputMode="decimal" step="any" min="0" value={horizon} placeholder="e.g. 87600"
                         onChange={(e) => setHorizon(e.target.value)} />
            </Field>
            <PercentField size="compact" title="Only designs at least this available (long run). Blank: no floor."
              label="Minimum availability" value={floor} onChange={setFloor} placeholder="optional"
              check={floorPct.checks.floor} hint="e.g. 99.95" />
            <Field label="Discount rate" title="Makes the totals present values: copies bought now, running costs and the downtime they save discounted over the horizon. Blank or 0: undiscounted." help="% a year (e.g. 7)" size="compact">
              <TextInput type="number" inputMode="decimal" step="any" min="0" max="100" value={discount} placeholder="optional"
                         onChange={(e) => setDiscount(e.target.value)} />
            </Field>
          </div>
          <div className="rbd-trains">
            <div className="stack gap-0-5">
              <b>Trains</b>
              <span className="text-muted">
                Optional: copy a whole chain of blocks in series — a pump with its valve and motor. A copy is another
                path alongside it into the node it feeds, so copies of a train into a 2-out-of-3 vote make it
                2-out-of-4. Pick one of identical trains.
              </span>
            </div>
            {trains.map((t, i) => (
              <div className="rbd-train" key={i}>
                <div className="cluster">
                  <TextInput size="compact" className="rbd-train-name" value={t.name} maxLength={80} aria-label={`Train ${i + 1} name`}
                             onChange={(e) => updateTrain(i, { name: e.target.value })} />
                  <button type="button" className="secondary" onClick={() => setTrains(trains.filter((_, j) => j !== i))}>
                    Remove
                  </button>
                </div>
                <div className="cluster items-stretch" role="group" aria-label={`Blocks in ${t.name || `train ${i + 1}`}`}>
                  {components.map((n) => {
                    const on = t.blocks.includes(n.id);
                    const elsewhere = ownerOf[n.id] != null && ownerOf[n.id] !== i;
                    return (
                      <Checkbox key={n.id} className={"cov-chip" + (on ? " on" : "") + (elsewhere ? " disabled" : "")}
                                checked={on} disabled={elsewhere} onChange={() => toggleBlock(i, n.id)}
                                label={<>{n.data?.label || n.id}{elsewhere && <> <Reason>In {trains[ownerOf[n.id]].name}</Reason></>}</>} />
                    );
                  })}
                </div>
              </div>
            ))}
            <div className="cluster">
              <button type="button" className="secondary" onClick={addTrain} disabled={trains.length >= 6}>
                + Add a train
              </button>
              {usedTrains.length > 0 && (
                <Checkbox className="rbd-train-singles" checked={singles} onChange={(e) => setSingles(e.target.checked)}
                          label="Also copy single priced blocks outside the trains" />
              )}
            </div>
          </div>
          <div className="rbd-calc-actions">
            <button type="button" onClick={find} disabled={phase === "working" || horizon === "" || !floorPct.ready}>
              {phase === "working" ? "Finding…" : <>Find the cheapest design<ProTag /></>}
            </button>
            <span className="text-muted">
              Copies are active and repaired independently; {priced.length} priced block{priced.length === 1 ? "" : "s"}
              {" "}({priced.map((n) => n.data?.label || n.id).join(", ")}){usedTrains.length > 0 && (
                <>; {usedTrains.length} train{usedTrains.length === 1 ? "" : "s"} copied whole</>
              )}.
            </span>
          </div>
        </>
      )}
      {needsPro && (
        <ProPrompt>
          The cheapest design uses the exact availability and cost figures of the availability analysis —
          it's part of Pro.
        </ProPrompt>
      )}
      {error && <Callout tone="danger">{error}</Callout>}

      {result && (
        <div className={"rbd-cheapest-result" + (stale ? " stale" : "")}>
          {stale && <p className="text-muted">The diagram changed since this design was found — find it again.</p>}
          <ResultSummary stats={[
            { label: "Cheapest design", value: result.changed ? "Copies added" : "As drawn" },
            result.changed && { label: result.saving >= 0 ? "Saving" : "Extra cost",
                                value: fmtMoney(Math.abs(result.saving)),
                                hint: `Over ${formatNumber(result.horizon, { sig: 5 })}${unit}${pv}` },
            { label: "Long-run availability", value: pct(result.design.availability),
              hint: result.min_availability != null ? `Minimum set: ${pct(result.min_availability)}` : null },
          ].filter(Boolean)} />
          <ScrollCue className="rbd-avail-imp-scroll">
            <table className="table table-numbers">
              <thead>
                <tr><th>Block</th><th>Copies now</th><th>Cheapest</th><th>Price each</th></tr>
              </thead>
              <tbody>
                {(result.design.trains || []).map((t) => (
                  <tr key={`train-${t.name}`} className={t.copies !== 1 ? "changed" : ""}>
                    <td>
                      {t.name} <small className="text-muted xs">(train: {t.blocks.map((b) => b.label).join(" → ")})</small>
                    </td>
                    <td>1</td>
                    <td>{t.copies}</td>
                    <td>{fmtMoney(t.price)}</td>
                  </tr>
                ))}
                {result.design.blocks.map((b) => (
                  <tr key={b.id} className={b.copies !== (b.now ?? 1) ? "changed" : ""}>
                    <td>{b.label}</td>
                    <td>{b.now ?? 1}</td>
                    <td>{b.copies}</td>
                    <td>{fmtMoney(b.price)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
          <ScrollCue className="rbd-avail-imp-scroll">
            <table className="table table-numbers">
              <thead>
                <tr><th></th><th>As drawn</th><th>Cheapest</th></tr>
              </thead>
              <tbody>
                <tr><td>Total cost over {formatNumber(result.horizon, { sig: 5 })}{unit}{result.discount_rate > 0 && <><br /><small className="text-muted xs">present value, {result.discount_rate}% a year</small></>}</td><td>{fmtMoney(result.current.total_cost)}</td><td><b>{fmtMoney(result.design.total_cost)}</b></td></tr>
                <tr><td>Purchase</td><td>{fmtMoney(result.current.acquisition_cost)}</td><td>{fmtMoney(result.design.acquisition_cost)}</td></tr>
                <tr><td>Running cost{unit ? ` /${graph.unit.replace(/s$/, "")}` : " per unit time"}</td><td>{fmtMoney(result.current.cost_rate)}</td><td>{fmtMoney(result.design.cost_rate)}</td></tr>
                <tr><td>Long-run availability</td><td>{pct(result.current.availability)}</td><td>{pct(result.design.availability)}</td></tr>
              </tbody>
            </table>
          </ScrollCue>
          {/* The choice over several horizons (#319): the cheapest design at each. */}
          {(result.by_horizon?.rows || []).length > 1 && (
            <ScrollCue className="rbd-avail-imp-scroll">
              <table className="table table-numbers">
                <thead>
                  <tr><th>Owned for</th><th className="lbl">Cheapest design</th><th>As drawn</th><th>Cheapest</th><th>Saving</th></tr>
                </thead>
                <tbody>
                  {result.by_horizon.rows.map((r) => (
                    <tr key={r.endless ? "endless" : r.horizon} className={r.set ? "changed" : ""}>
                      <td>
                        {horizonWords(r, graph.unit)}
                        {r.set && <small className="text-muted xs"> (set)</small>}
                        {r.endless && <small className="text-muted xs"> (net present cost)</small>}
                      </td>
                      <td className="lbl">{r.error ? <span className="text-muted sm" title={r.error}>—</span> : copiesText(r.copies)}</td>
                      <td>{fmtMoney(r.current_total)}</td>
                      <td>{fmtMoney(r.design_total)}</td>
                      <td>{fmtMoney(r.saving)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollCue>
          )}
          {result.note && <p className="text-muted m-0">{result.note}</p>}
          {result.common_cause?.note && <p className="text-muted m-0">{result.common_cause.note}</p>}
          {result.changed && (!stale || appliedCurrent) && (
            <div className="rbd-calc-actions">
              {appliedCurrent ? (
                <>
                  <button type="button" onClick={() => onView?.()}>View on canvas</button>
                  <button type="button" className="secondary" onClick={undo}>Undo</button>
                  <span className="text-muted">Drawn on the canvas — review it and save when you're happy.</span>
                </>
              ) : (
                <>
                  <button type="button" onClick={apply} title="Draw these copies on the canvas — nothing is saved until you save">
                    Apply to diagram
                  </button>
                  <span className="text-muted">Draws the copies on the canvas for you to review; nothing is saved until you press Save (or Save as new, to keep this diagram as it is).</span>
                </>
              )}
            </div>
          )}
          <p className="text-muted m-0">
            RePyability {result.repyability_version} · allocate_redundancy ({result.method}), up to {result.max_copies} copies
            of each priced block{result.design.trains?.length ? " and train" : ""}. Copies of a proof-tested block are tested together.{" "}
            {result.discount_rate > 0
              ? `Totals are present values at ${result.discount_rate}% a year: purchases at the start, running costs discounted continuously${result.by_horizon?.rows?.some((r) => r.endless) ? "; for ever is the net present cost" : ""}.`
              : "Costs aren't discounted."}
          </p>
        </div>
      )}
    </div>
  );
}
