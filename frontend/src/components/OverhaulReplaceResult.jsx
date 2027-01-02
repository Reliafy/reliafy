import "./OverhaulReplace.css";
import { CardHeader } from "./ui/Card.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import Plot from "./Plot.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatNumber, formatWithUnit } from "../format.js";
import { ACCENT, optimumMarker, withAlpha } from "../plotTheme.js";
import { unitInText } from "./unitText.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { formatCost, formatCostRate } from "../money.js";
import { nearBestText, vsBestAYear, vsBestPct, vsBestWords } from "../overhaulReplace.js";
import { intervalFigure, intervalWords, planOf, recordEndMarker, recordEndWords, repairsOnlyWords } from "../overhaulAnswer.js";
import { beyondDataWords, endNumber, horizonWords, intervalRangeText } from "../recurrentResults.js";
import { LEVEL_TEXT } from "../levels.js";

// An overhaul-and-replace answer (POST /api/strategy/overhaul-replace, or a saved analysis's
// stored results): the plan as labelled figures, the cost rate against X for a few N (shaded where it's
// within 1% of the lowest, the interval in use now marked), the comparisons, the best X for every N, then
// how it's worked out. With the use a year (`use_per_year`) the cost rates are said a year too. Used by the
// live tool (Strategy page, the repairable model's Plan ahead tab, the Explorer's table pane) and the
// saved-analysis page.
export default function OverhaulReplaceResult({ result, name = null, actions = null, compact = false }) {
  const currency = useCurrency();
  const unit = result?.unit || "";
  const ut = unitInText(unit);
  const u = unit ? ` (${ut})` : "";
  const rate = (v) => (v == null ? "—" : formatCostRate(v, currency, unit, { sig: 4 }));
  const best = result?.best;

  if (!result?.pays || !best) {
    return (
      <>
        <ResultSummary
          stats={[
            { label: "Lowest-cost plan", value: "Run to failure" },
            (result?.comparisons || [])[0]?.cost_rate != null
              && { label: "Run-to-failure cost rate", value: rate(result.comparisons[0].cost_rate), hint: "Long-run average, not discounted" },
          ]}
        />
        {actions && <div className="rs-actions">{actions}</div>}
      </>
    );
  }

  const only = !!result.replace_only; // repaired and replaced, never overhauled
  // Saved from a repairable model's Overhaul interval, where the renewal may be either: named as it was there.
  const either = only && !!result.either;
  const renewal = either ? "Overhaul or replacement interval" : "Replacement interval";
  const every = either ? "Overhaul or replace every" : "Replace every";
  const end = only ? result.at_end : null; // one system's age at the end of its record
  const recordEnd = recordEndWords(end, best.interval, ut);
  const had = end?.failures || null;
  // Repairs alone, as Plan ahead › Overhaul interval compares it: over so many intervals, having no long-run rate.
  const never = result.repairs_only || null;
  const againstRepairs = never && repairsOnlyWords(never.saving_pct, never.horizon, best.interval, ut);
  // From the fit, when the model is a saved one: the interval's range, and how far past its record it is.
  const range = intervalRangeText(result.interval_range, ut);
  const beyond = beyondDataWords(result.beyond_data, ut);
  const cheaper = (result.comparisons || []).find((c) => c.id === result.cheaper) || null;
  // The interval in use now first, then the other plans, then sooner and later than the best.
  const others = [...(result.comparisons || [])].sort((a, b) => (b.id === "now") - (a.id === "now")).concat(result.either_side || []);
  const now = others.find((c) => c.id === "now") || null;
  const timed = others.some((c) => c.expected_time != null);
  const perYear = Number(result.use_per_year) > 0 ? Number(result.use_per_year) : null;
  const money = (v) => formatCost(v, currency);
  const near = result.near_best || null;
  const nearText = nearBestText(near, ut);
  // Every other plan against this one, as a % of this plan's cost rate (from the rates, so a saved
  // analysis from before reads the same way).
  const vsBest = (c) => vsBestPct(c?.cost_rate, best.cost_rate);
  const traces = (result.curve?.series || []).map((s) => ({
    type: "scatter", mode: "lines", x: result.curve.t, y: s.cost_rate, connectgaps: false,
    name: only ? "Cost rate" : s.overhauls === 0 ? "Replace only (N = 0)" : `N = ${s.overhauls}`,
    line: { width: s.overhauls === best.overhauls ? 3 : 1.5 },
  }));
  if (end) traces.push(recordEndMarker(end, best.interval));
  traces.push(optimumMarker({ x: [best.interval], y: [best.cost_rate], name: "Best plan",
                              text: [only ? intervalFigure(best.interval, end) : `X ${formatNumber(best.interval)}, N ${best.overhauls}`] }));
  if (now?.cost_rate != null && only) {
    traces.push(optimumMarker({ x: [now.interval], y: [now.cost_rate], name: "Now", marker: { symbol: "diamond" },
                                text: [`Now ${formatNumber(now.interval)}`], textposition: "bottom center" }));
  }
  // The repairs are a row under Details when the cost a year and a range take their place.
  const repairs = { label: only ? "Repairs between renewals" : "Repairs per replacement cycle", value: `≈ ${formatNumber(best.repairs_per_cycle)}` };
  const repairsBelow = !!perYear && (!only || !!range);
  const layout = {
    height: compact ? 300 : 380, showlegend: !only,
    // The intervals within 1% of the lowest cost rate, shaded.
    shapes: nearText ? [{ type: "rect", xref: "x", yref: "paper", x0: near.from, x1: near.to, y0: 0, y1: 1,
                          fillcolor: withAlpha(ACCENT, 0.08), line: { width: 0 }, layer: "below" }] : [],
    xaxis: { title: { text: `${only ? renewal : "Overhaul interval X"}${u}` } },
    yaxis: { title: { text: `Long-run cost (${currency}) per ${ut ? ut.replace(/s$/, "") : "unit of time"}` },
             rangemode: "tozero", range: [0, Math.max(best.cost_rate * 2.2, (only && now?.cost_rate * 1.15) || 0)] },
  };

  return (
    <>
      <ResultSummary
        tone={(cheaper && !either) || beyond ? "caveat" : "neutral"}
        stats={[
          !only && { label: "Overhaul every", value: best.overhauls ? formatWithUnit(best.interval, ut) : "None" },
          only ? { label: every, value: intervalWords(best.interval, end, ut),
                   hint: nearText ? `${nearText}: within ${formatNumber(near.pct)}% of the lowest cost` : undefined } : { label: "Replace after", value: best.overhauls ? `${best.overhauls} overhaul${best.overhauls === 1 ? "" : "s"}` : formatWithUnit(best.interval, ut),
            hint: `every ${formatWithUnit(best.replace_every, ut)}` },
          recordEnd,
          againstRepairs,
          // With all of the others there, the cost rate is the first row of the table under the chart.
          !(recordEnd && againstRepairs && range) && { label: "Cost rate", value: rate(best.cost_rate), hint: "Long-run average, not discounted" },
          perYear && { label: "Cost a year", value: money(best.cost_rate * perYear), hint: `at ${formatWithUnit(perYear, ut)} a year` },
          range && { label: `${every}, ${LEVEL_TEXT} two-sided range`, value: range, hint: result.interval_range.reason || "From the fit's uncertainty" },
          !repairsBelow && repairs,
        ]}
      >
        {/* Labelled figures: the plan, when its failure comes, its cost rate and that against this plan's. */}
        {beyond}{beyond && cheaper && !either ? " " : ""}
        {/* From Overhaul interval, a cheaper plan is the row of the table named for what it's best at, as there. */}
        {cheaper && !either ? <>A plan with a lower cost rate{only ? "" : ", outside those searched"}: {lowerFirst(planOf(cheaper, either, had).replace(/^Run to failure: /, ""))}
          {cheaper.expected_time != null ? `, about ${formatWithUnit(cheaper.expected_time, ut)} in` : ""}.{" "}
          <b>{rate(cheaper.cost_rate)}</b>, {vsBestWords(vsBest(cheaper)).replace(/^costs /, "")} than this plan.</> : null}
      </ResultSummary>
      {(result.warnings || []).filter((w) => !cheaper || !w.includes(cheaper.label)).map((w) => (
        <p key={w} className="text-muted" role="note">! {w}</p>
      ))}
      {actions && <div className="rs-actions">{actions}</div>}

      <Plot data={traces} layout={layout} download={`${name || "Overhaul and replace"} — cost rate`} />

      <CardHeader level={3} spaced title="Against the other plans" />
      <div className={`maint-scroll or-scroll or-plans${perYear ? " has-year" : ""}`}>
        <table className="table table-numbers">
          <thead><tr><th scope="col">Plan</th><th scope="col">Interval{u}{timed && <> <ColumnTip about="Interval">≈ is when that failure comes, on average</ColumnTip></>}</th><th scope="col" className="num or-rate">Cost rate</th><th scope="col" className="num">Against this plan</th>{perYear && <th scope="col" className="num">A year</th>}</tr></thead>
          <tbody>
            <tr className="or-best"><th scope="row">This plan: {best.overhauls ? `overhaul every X, replace after ${best.overhauls}` : either ? "overhaul or replace at the best interval" : only ? "replace at the best interval" : "replace every X"}</th>
              <td>{intervalFigure(best.interval, end)}</td><td className="num or-rate">{rate(best.cost_rate)}</td><td className="num">—</td>
              {perYear && <td className="num">—</td>}</tr>
            {others.map((c) => (
              <tr key={c.id}>
                <th scope="row">{planOf(c, either, had)}</th>
                <td>{c.interval != null ? formatNumber(c.interval) : c.expected_time != null ? `≈ ${formatNumber(c.expected_time)}` : "—"}</td>
                <td className="num or-rate">{c.cost_rate != null ? rate(c.cost_rate) : c.reason || "—"}</td>
                <td className="num">{vsBestWords(vsBest(c))}</td>
                {perYear && <td className="num">{vsBestAYear(c.cost_rate, best.cost_rate, perYear, money) || "—"}</td>}
              </tr>
            ))}
            {either && end && (
              <tr>
                <th scope="row">Renewed at the end of its record</th>
                <td>{endNumber(end.t)}</td>
                <td className="num or-rate">{rate(end.cost_rate)}</td>
                <td className="num">{vsBestWords(vsBest(end))}</td>
                {perYear && <td className="num">{vsBestAYear(end.cost_rate, best.cost_rate, perYear, money) || "—"}</td>}
              </tr>
            )}
            {never && (
              <tr>
                <th scope="row">Repairs only, over {horizonWords(never.horizon, best.interval, ut)}</th>
                <td>—</td>
                <td className="num or-rate">{rate(never.cost_rate)}</td>
                <td className="num">{vsBestWords(vsBest(never))}</td>
                {perYear && <td className="num">{vsBestAYear(never.cost_rate, best.cost_rate, perYear, money) || "—"}</td>}
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {!only && <ResultDetails summary="The best X for each number of overhauls">
        <div className="maint-scroll or-scroll">
          <table className="table table-numbers">
            <thead><tr><th scope="col">Overhauls before replacing (N)</th><th scope="col" className="num">Best X{u}</th><th scope="col" className="num">Replace every{u}</th><th scope="col" className="num">Cost rate</th></tr></thead>
            <tbody>
              {(result.by_overhauls || []).map((r) => (
                <tr key={r.overhauls} className={r.best ? "or-best" : undefined}>
                  <td>{r.overhauls}{r.best ? " · best" : ""}</td>
                  <td className="num">{r.interval != null ? formatNumber(r.interval) : "no limit"}</td>
                  <td className="num">{r.replace_every != null ? formatNumber(r.replace_every) : "—"}</td>
                  <td className="num">{rate(r.cost_rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ResultDetails>}
      <ResultDetails summary="How it's worked out" rows={repairsBelow ? [repairs] : []}>
        {only ? (
          <p className="text-muted sm mt-1 mb-0">
            The interval with the lowest long-run cost per {ut ? ut.replace(/s$/, "") : "unit of time"}: the repairs expected
            before a replacement and the replacement itself, divided by the interval. Exact, from the model's failure
            intensity (RePyability).
          </p>
        ) : <p className="text-muted sm mt-1 mb-0">
          For each number of overhauls N, the interval X with the lowest long-run cost per {ut ? ut.replace(/s$/, "") : "unit of time"} is
          found; the cheapest pair is the plan. A replacement cycle is N + 1 periods of X: the repairs expected over
          it (the unit ages through each period, and each overhaul takes off part of its age), N overhauls and one
          replacement, divided by its length. Exact, from the model's failure intensity (RePyability).
        </p>}
        <ul className="text-muted sm mt-1 mb-0">{(result.assumptions || []).map((a) => <li key={a}>{a}</li>)}</ul>
      </ResultDetails>
    </>
  );
}

const lowerFirst = (s) => s.charAt(0).toLowerCase() + s.slice(1);
