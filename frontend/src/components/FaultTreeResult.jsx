// A saved fault tree's analysis, read-only: the figures first (up to four
// tiles), its notes, the tree drawn and the cut sets. The editor
// (views/FaultTreeEditor.jsx) and a report's fault tree section (the share
// page) both say the top event the same way.
import { ReactFlowProvider } from "reactflow";
import "reactflow/dist/style.css";
import ResultSummary from "./ui/ResultSummary.jsx";
import { CutSetTable, TreeCanvas } from "./RbdFaultTree.jsx";
import { formatBound, formatCount, formatNumber, formatProbability } from "../format.js";
import { plainUnit, shareText, timeText } from "../faultTree.js";
import "./RbdFaultTree.css";
import Callout from "./ui/Callout.jsx";

// The figures first: the top event's probability, the reliability, the cut sets and the
// largest cut set's share, as tiles; ``note`` is a factual line for under them (or null).
export function topEventAnswer(result, unitWord) {
  const p = result.top_event_probability;
  const timed = result.kind === "reliability";
  const when = timed ? `${formatNumber(result.t)}${unitWord ? ` ${unitWord}` : ""}` : "";
  const events = Object.fromEntries((result.events || []).map((e) => [e.id, e]));
  const cuts = result.cut_sets || {};
  const lead = cuts.basis !== "low_order" && cuts.basis !== "none" ? cuts.listed?.[0] : null;
  const leadLabel = lead ? [...lead.events.map((id) => events[id]?.label || id),
                            ...(lead.not_occurred || []).map((id) => `not ${events[id]?.label || id}`)].join(" + ") : null;
  const prime = cuts.basis === "prime_implicants";
  const range = result.top_event_range;
  const sim = result.simulation;
  const tiles = [
    { label: timed ? `Top event probability by ${when}` : "Top event probability",
      value: formatProbability(p),
      hint: range ? formatBound(p, { lower: range.low, upper: range.high }, { level: range.level, fmt: formatProbability })
        : timed ? "chance it has occurred by then" : "chance it occurs" },
    // A chance per demand or per year isn't a reliability: it's said as what it is.
    { label: timed ? "Reliability" : "Chance it doesn't occur", value: p == null ? "—" : formatProbability(1 - p), hint: "1 − the top event probability" },
    sim && { label: "Seed", value: String(sim.seed), hint: `${formatCount(sim.samples)} simulations in ${sim.batches} batches` },
    cuts.basis !== "none" && (prime
      ? { label: "Prime implicants", value: formatCount(cuts.count), hint: "smallest groups of events occurring and not occurring that cause it" }
      : { label: "Minimal cut sets", value: formatCount(cuts.count), hint: "smallest groups of failures that cause it" }),
    lead && lead.share != null && p != null && { label: prime ? "Largest prime implicant" : "Largest cut set", value: shareText(lead.share), hint: leadLabel },
  ];
  const note = p == null ? "The top event's probability couldn't be worked out."
    : timed ? null : "Every basic event is a fixed probability, so time doesn't enter.";
  const guessed = (result.events || []).some((e) => e.placeholder);
  return { tiles, note, tone: p == null || guessed || result.notes?.length ? "caveat" : "neutral" };
}

// How the numbers were found, one line for under the tiles: exact for AND, OR and vote gates; exact
// from the decision diagram with NOT gates; numerical integration with dynamic gates.
export function methodText(result) {
  if (result.method === "simulation") {
    return `Simulated: the dynamic gates share basic events, so ${formatCount(result.simulation.samples)} ` +
      `simulations of the parts of the tree holding them, in ${result.simulation.batches} batches, with the rest ` +
      "exact. The range is from the spread between batches; the same seed gives the same numbers. " +
      "The order of failures matters, so there are no cut sets or importance measures.";
  }
  if (result.logic === "dynamic") {
    return "Numerical integration of each dynamic gate over its inputs' distributions (to about 1e-9). " +
      "The order of failures matters, so there are no cut sets or importance measures.";
  }
  if (result.logic === "non_coherent") {
    return "Exact, from the tree's decision diagram; a basic event that sits under several gates is counted once. " +
      "With a NOT gate the cut sets are prime implicants.";
  }
  return "Exact; a basic event that sits under several gates is counted once.";
}

// Basic events fitted in another unit of the tree's kind, converted before the analysis.
export function UnitConversions({ result }) {
  return (result.unit_conversions || []).map((c) => <p className="text-muted" key={c.id}>{c.note}</p>);
}

// A report's section: the stored tree analysed when the page opened.
export default function FaultTreeResult({ result, name }) {
  if (!result) return null;
  const answer = topEventAnswer(result, plainUnit(result.unit));
  return (
    <div className="ft-public">
      <ResultSummary tone={answer.tone} stats={answer.tiles}>
        {answer.note ? `${answer.note} ` : ""}
        {timeText(result)}
        {methodText(result)}
      </ResultSummary>
      <UnitConversions result={result} />
      {result.notes?.map((n, i) => <Callout tone="warning" role={null} key={i}>{n}</Callout>)}
      <div className="ft-section">
        <div className="rbd-section-head">The tree, drawn</div>
        <ReactFlowProvider>
          <TreeCanvas result={result} name={name} active />
        </ReactFlowProvider>
      </div>
      <CutSetTable result={result} name={name} />
    </div>
  );
}
