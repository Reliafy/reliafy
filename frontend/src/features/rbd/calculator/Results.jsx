// Reliability results of a diagram: the answer at a time, the curves, the design life and bounds,
// the importance measures and the notes that say what the figures are from.
import { useMemo, useRef, useState } from "react";
import Plot from "../../../components/Plot.jsx";
import { COLORWAY, DATA_INK, fitLine, legendBg, pointMarker, referenceShape, seriesDash } from "../../../plotTheme.js";
import { takenAsNew } from "../../../rbdAgesNow.js";
import { BandNote, BandTargets, bandTraces, hasBand } from "../../../components/RbdBand.jsx";
import MethodTag from "../../../components/MethodTag.jsx";
import { unitInText } from "../../../components/unitText.js";
import SegmentedControl from "../../../components/ui/SegmentedControl.jsx";
import ResultSummary, { ResultDetails } from "../../../components/ui/ResultSummary.jsx";
import { formatBound, formatChanceSig, formatNumber, roundSig } from "../../../format.js";
import { NO_REPAIRS_NOTE, REPAIRS_WHERE, blockCounts, boundsStatement, rbdKeyFigures, reliabilityBoundOf, reliabilityMethod, timeInWords } from "../../../rbdCalcText.js";
import { VoteFix } from "../../../components/RbdValidation.jsx";
import CovariateMethod from "../../../components/CovariateMethod.jsx";
import { heldSaidBeside } from "../../../covariateMethod.js";
import { ProLink } from "../../../components/ui/ProPrompt.jsx";
import Card from "../../../components/ui/Card.jsx";
import { againstTarget, targetName, typedTarget } from "../../../reportDesigns.js";
import { exactAt } from "./calcInputs.js";
import SeriesParts from "./SeriesParts.jsx";
import Button from "../../../components/ui/Button.jsx";
import { Importance, PathAndCutSets } from "./Structure.jsx";
import { firstFailureStartsText, setBlocksText } from "./availabilityText.js";

// Linear interpolation of y at xq on the (x, y) grid (null y = gap).
function interp(x, y, xq) {
  if (!x || !y || xq < x[0] || xq > x[x.length - 1]) return null;
  for (let i = 1; i < x.length; i++) {
    if (xq <= x[i]) {
      const y0 = y[i - 1];
      const y1 = y[i];
      if (y0 == null || y1 == null) return null;
      const x0 = x[i - 1];
      const x1 = x[i];
      const f = x1 === x0 ? 0 : (xq - x0) / (x1 - x0);
      return y0 + f * (y1 - y0);
    }
  }
  return null;
}

const FUNCS = [
  { id: "sf", label: "Reliability, R(t)" },
  { id: "ff", label: "Unreliability, F(t)" },
];
// The system is the accent; its blocks take the next series colours.
const NODE_COLORS = COLORWAY.slice(1);



// A schedule's "held at the edge of the model's data" warning, already said beside the answer
// (covariate_schedules): not repeated above it (it stays in Details).
function heldBesideAnswer(w, result) {
  return heldSaidBeside(w, result.covariate_schedules);
}

// What "as of now" assumed (#173): the failed and running blocks, and the
// system's reliability now.
function AsOfNote({ result, idToLabel }) {
  const unit = result.unit ? ` ${unitInText(result.unit)}` : "";
  const parts = Object.entries(result.current_state || {}).map(([id, st]) =>
    st.failed ? `${idToLabel[id] || id} failed`
      : st.down ? `${idToLabel[id] || id} down, ${formatNumber(st.since, { sig: 4 })}${unit} into its repair`
      : st.level != null ? `${idToLabel[id] || id} at its measured wear of ${st.level}`
        : `${idToLabel[id] || id} running ${formatNumber(st.age, { sig: 4 })}${unit}`
  );
  const failed = parts.length > 0 && result.reliability_now === 0;
  const asNew = takenAsNew(result);
  return (
    <Card size="inner" pad="sm" className={"rbd-asof-note" + (failed ? " is-failed" : "")} role="status">
      <b>As of now:</b> {parts.length ? `${parts.join(" · ")}.` : "every block taken as new."}{" "}
      {parts.length > 0 && asNew.length > 0 && <>Taken as new (no age given): {asNew.join(", ")}.{" "}</>}
      {!parts.length
        ? "No block has an age or a failure set, so these are the figures for new equipment. Set each block's age above (a diagram built from the tree reads them from what's fitted)."
        : failed
        ? (result.kind === "first_failure" ? "The system is down now: the blocks in repair leave no working path."
          : "The system has failed: the failed blocks leave no working path.")
        : `Curves, lives and importance run from now (system reliability now ${formatChanceSig(result.reliability_now ?? 1, { sig: 4 })}).`}
    </Card>
  );
}

// Condition-based blocks (one unit of a joint model, given its readings) run
// from their unit's age now, whatever the rest of the diagram does.
function JointAgesNote({ result }) {
  const blocks = (result.nodes || []).filter((n) => n.joint_age != null);
  if (!blocks.length) return null;
  const unit = result.unit ? ` ${unitInText(result.unit)}` : "";
  return (
    <p className="text-muted rbd-joint-note" role="note">
      Condition and life {blocks.length === 1 ? "block" : "blocks"}{" "}
      {blocks.map((b) => `${b.label} (runs from age ${formatNumber(b.joint_age, { sig: 4 })}${unit})`).join(", ")}:{" "}
      {blocks.length === 1 ? "its" : "their"} reliability is from now, given {blocks.length === 1 ? "its" : "their"} readings.
    </p>
  );
}

// A repairable diagram's Reliability view: how the time to the first failure was worked out (exact,
// free; or simulated, Pro, with the free quick run's note), in words, beside the answer.
// The covariate values the answer was worked out with, block by block, and
// which of them nobody set (ANA-UNC-03): beside the answer, not only on the bar.
export function CovariatesUsed({ used }) {
  return (
    <p className="rbd-bounds-note rbd-covariates-used text-muted sm" role="note">{used.text}</p>
  );
}

function FirstFailureMethod({ result }) {
  const ff = result.first_failure;
  if (!ff) return null;
  const sim = result.simulation;
  const starts = firstFailureStartsText(result.start_chance);
  return (
    <p className="rbd-bounds-note text-muted sm" role="note">
      <MethodTag method={ff.exact ? "exact" : "simulated"} /> {ff.words}
      {starts && <> Starts on demand: {starts}.</>}
      {sim && <> From {formatNumber(sim.n_simulations)} histories{sim.quick ? ": a quick estimate" : ""}.</>}
      {sim && sim.mean != null && sim.mean_lower != null && sim.mean_upper != null && (
        <> Mean {sim.mean_is_lower_bound ? "at least " : ""}{formatBound(sim.mean, { lower: sim.mean_lower, upper: sim.mean_upper },
          { level: sim.confidence || 0.9, unit: result.unit ? unitInText(result.unit) : "", form: "sentence", fmt: (n) => formatNumber(n, { sig: 4 }) })}, from the sampling.</>
      )}
      {ff.why_simulated && <> No exact route: {ff.why_simulated}</>}
      {sim?.quick && <> <ProLink>Pro runs the full simulation</ProLink> for a tighter estimate.</>}
    </p>
  );
}

// Reliability results (non-repairable RBD): headline MTTF / B-lives, the
// system + per-node R(t)/F(t) curves, importance measures, and the structural
// path/cut sets. Also used by the public read-only view.
// ``bandAsked`` / ``bandReason``: whether the confidence band was on for this run, and why not
// (bandDefault), for the one statement on bounds every result carries. ``graphNodes``:
// the diagram's blocks, for the Blocks card's units. ``voteNodes`` / ``onFixVote``: the check's
// vote nodes and the builder's fix, for "Make it 1 of 2" beside a 2-of-2 warning. ``kept``: the diagram's
// tab_settings; a target typed there for the time answered at is set beside the answer and on the chart.
export function Results({ result, t, tMax, conditionalAge = 0, name = null, onBandTargets = null, onRankAt = null, ranking = false, onTargets = null,
                          bandAsked = null, bandReason = null, timeChosen = true, graphNodes = null, voteNodes = null, onFixVote = null,
                          covUsed = null, before = null, kept = null }) {
  const x = result.time;
  const [active, setActive] = useState("sf");
  const answered = useRef({ result: null, t: null }); // the last time this result answered at
  const unit = result.unit;
  const cond = conditionalAge > 0;
  // One-shot blocks alone: one chance, whatever the running time, so no time, chart or life is shown.
  const anyTime = !!result.any_time;
  // As of now (#173): the curves, MTTF and B-lives run from now.
  const now = !!result.current_state;
  const sLabel = `${conditionalAge}${unit ? ` ${unit}` : ""}`;
  // When conditioning, the x-axis is additional time beyond the survived age s.
  const tLabel = now
    ? `time from now${unit ? ` (${unit})` : ""}`
    : cond
    ? `additional time${unit ? ` (${unit})` : ""}`
    : unit
    ? `t (${unit})`
    : "t";
  const baseLabel = FUNCS.find((f) => f.id === active)?.label || active;
  const activeLabel = cond
    ? baseLabel.replace("R(t)", `R(t | ${sLabel})`).replace("F(t)", `F(t | ${sLabel})`)
    : baseLabel;

  const idToLabel = useMemo(
    () => Object.fromEntries((result.nodes || []).map((n) => [n.id, n.label])),
    [result.nodes]
  );

  const target = cond || now || !timeChosen ? null : typedTarget(kept, t);
  const sysY = active === "sf" ? result.system.sf : result.system.ff;
  // Exact at the time asked: a point of the result's grid (the backend puts it there). A time typed
  // since the result was worked out isn't on it: the answer stays the last one, which says its own
  // time, until Calculate, and the chart's marker stays with it.
  const tAsked = t == null || t === "" ? null : Number(t);
  const tExact = tAsked != null && exactAt(x, result.system.sf, tAsked) != null;
  if (tExact) answered.current = { result, t: tAsked };
  const tTold = tExact ? tAsked : answered.current.result === result ? answered.current.t : null;
  // A time nobody chose isn't marked on the chart.
  const tMarked = timeChosen ? tTold ?? tAsked : null;
  const sysAtT = tMarked == null ? null : interp(x, sysY, tMarked);
  // Confidence band (#103), when asked for: shaded under the system curve.
  const band = result.band || null;

  // System curve plus a thinner broken curve per node.
  const traces = [
    ...bandTraces(band, x, active),
    fitLine({ x, y: sysY, line: { width: 2.5 }, name: "System", connectgaps: false }),
  ];
  (result.nodes || []).forEach((n, i) => {
    const y = active === "sf" ? n.sf : n.sf.map((v) => (v == null ? null : 1 - v));
    traces.push({
      x,
      y,
      mode: "lines",
      // Past the series colours, blocks are plain ink (colours aren't reused).
      // Each has a dash of its own too, so they're told apart without colour.
      line: { color: NODE_COLORS[i] || DATA_INK, width: 1.5, dash: seriesDash(i) },
      name: n.label,
      type: "scatter",
      connectgaps: false,
    });
  });
  if (sysAtT != null) {
    traces.push({ ...pointMarker(), x: [tMarked], y: [sysAtT] });
  }

  const layout = {
    height: 440,
    showlegend: true,
    xaxis: {
      title: { text: tLabel },
      range: [0, tMax != null ? Number(tMax) : x[x.length - 1]],
    },
    yaxis: { title: { text: activeLabel }, range: [0, 1.02] },
    shapes: [
      ...(tMarked == null ? [] : [referenceShape({ x: tMarked, line: { dash: "dot" } })]),
      ...(target ? [referenceShape({ y: active === "sf" ? target : 1 - target })] : []),
    ],
    annotations: target ? [{ xref: "paper", x: 1, xanchor: "right", y: active === "sf" ? target : 1 - target, yanchor: "bottom",
      showarrow: false, text: targetName(target), bgcolor: legendBg(0.9) }] : [],
  };

  // A shared page has no Evaluate box: the headings say the time, and nothing asks for another.
  const sharedPage = String(bandReason).startsWith("shared");
  // One statement on bounds, on every result: what they are, or why there are none.
  // The band draws one-shot blocks from their test counts: when it carries them, its bound is the one
  // stated, and the separate one-shot bound (every other block at its point value) isn't shown beside it.
  const shotInBand = hasBand(band) && (band.uncertain || []).some((u) => u.from_counts);
  const shot = shotInBand ? null : result.one_shot_bound;
  const bounds = bandAsked == null ? null : boundsStatement({ band, asked: bandAsked, reason: bandReason, shot });
  const counts = blockCounts(result.nodes, graphNodes);
  // Exact or simulated, and free or Pro, on the card itself (EDU-J05).
  const figureMethod = reliabilityMethod(result);
  // The key figures (StatTile): the answer at the time asked about, common cause with and without,
  // the lives; the rest under Details below the chart.
  const rAtT = anyTime ? result.system.sf[0] : tTold == null ? null : exactAt(x, result.system.sf, tTold);
  const figures = rbdKeyFigures({
    kind: result.kind, unit, now, survived: cond ? conditionalAge : 0, t: tTold, r: rAtT,
    bound: hasBand(band) && rAtT != null ? reliabilityBoundOf(band, (ys) => (anyTime ? ys[0] : exactAt(x, ys, tTold))) : null,
    ccf: result.ccf, mttf: result.mttf, blife: result.blife, band, designLife: result.design_life, counts, anyTime, timeChosen, before,
    shot: shot?.sf_lower && rAtT != null ? { low: anyTime ? shot.sf_lower[0] : exactAt(x, shot.sf_lower, tTold), blocks: shot.blocks || [], level: shot.level } : null,
  });

  const aim = target && rAtT != null && Number(tTold) === Number(t) ? againstTarget(rAtT, target) : null;
  // Blocks set as failed or working on the diagram: said under the first figure.
  const given = setBlocksText(result.nodes);
  const tiles = figures.tiles.map((tile, i) => (i === 0 && given ? { ...tile, hint: [given, tile.hint].filter(Boolean).join(" · ") } : tile)).map((tile) => (tile.key === "answer" && aim
    ? { ...tile, hint: [tile.hint, `${targetName(target)}: ${aim.value.toLowerCase()}, ${aim.hint}`].filter(Boolean).join(" · ") } : tile));

  return (
    <div className="calc">
      {(result.warnings || []).filter((w) => !(anyTime && w.startsWith("No mean life")) && (t == null || t === "" || !heldBesideAnswer(w, result))).map((w) => (
        <p className="text-muted" key={w}>⚠ {w} <VoteFix message={w} voteNodes={voteNodes} onFix={onFixVote} /></p>
      ))}
      {/* Blocks fitted in another unit of the diagram's kind, converted before the analysis. */}
      {(result.unit_conversions || []).map((c) => (
        <p className="text-muted" key={`${c.id}-${c.repair}`}>{c.note}</p>
      ))}
      {(now || result.as_of_all_new) && <AsOfNote result={result} idToLabel={idToLabel} />}
      <JointAgesNote result={result} />
      <ResultSummary className="rbd-key-figures" stats={tiles.map(({ key, ...tile }) => (key === "mttf" && now && result.mean_residual_life
        ? { ...tile, label: <>{tile.label} <MethodTag method={result.mean_residual_life.method} /></> } : tile))} />
      {/* A block on a covariate schedule: how the changing value is applied (proportional hazards and
          cumulative wear give different answers) and what is held at the fitted range, by the number. */}
      {figures.tiles.some((f) => f.key === "answer") && (
        <CovariateMethod as="p" schedules={result.covariate_schedules} className="rbd-covariate-method text-muted sm" />
      )}
      {/* onRankAt: the live Calculator, where it can be changed; a shared page only says it. */}
      {figureMethod && !anyTime && <p className="mt-2 mb-2">{NO_REPAIRS_NOTE}{onRankAt ? ` ${REPAIRS_WHERE}` : ""}</p>}
      {covUsed && <CovariatesUsed used={covUsed} />}
      {bounds && <p className={"rbd-bounds-note text-muted sm" + (bounds.bounds ? "" : " is-none")} role="note">{bounds.text}</p>}
      {figureMethod && (
        <p className="rbd-bounds-note text-muted sm" role="note"><MethodTag method={figureMethod.method} /> {figureMethod.text}</p>
      )}
      <FirstFailureMethod result={result} />
      {onTargets && (
        <p className="rbd-bounds-note text-muted sm">
          No target set for it. <Button variant="link" size="sm" onClick={onTargets}>Set one on the Targets tab</Button>
        </p>
      )}

      {!anyTime && <div className="calc-controls">
        <SegmentedControl
          label="Function"
          value={active}
          onChange={setActive}
          options={FUNCS.map((f) => ({ value: f.id, label: f.id === "sf" ? "R(t)" : "F(t)", title: f.label }))}
        />
      </div>}

      {!anyTime && <Plot data={traces} layout={layout} download={`${name || "System"} — ${activeLabel}`} />}
      <SeriesParts result={result} t={tTold} reliability={rAtT} anyTime={anyTime}
                   when={anyTime || tTold == null ? "" : `${timeInWords(roundSig(tTold, 4), unit)}${cond ? ` past ${sLabel}` : ""}`} />
      <BandNote band={band} />
      <BandTargets band={band} unit={unit} onChange={onBandTargets} />

      <div className="stack gap-1">
        {figures.rows.length > 0 && <ResultDetails rows={figures.rows} />}
        <Importance result={result} t={t} unit={unit} shared={sharedPage} anyTime={anyTime} idToLabel={idToLabel}
                    onRankAt={onRankAt} ranking={ranking} />
        <PathAndCutSets structure={result.structure} shared={sharedPage} />
      </div>
    </div>
  );
}
