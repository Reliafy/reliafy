import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatNumber, formatPercent, formatWithUnit } from "../format.js";
import { fitLine, optimumMarker, referenceLine } from "../plotTheme.js";
import { unitInText } from "./unitText.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { formatCost, formatCostRate } from "../money.js";
import FriendlyUnitSwitch, { useFriendlyUnit } from "./FriendlyUnit.jsx";
import { dutyBasis, friendlyRange, friendlyText } from "../friendlyTime.js";
import { csvFileName } from "../csv.js";
import { currentInterval, optimumInterval, replacementCsvRows, savingsAYear, sensitivityRange } from "../strategyExport.js";
import { wholeYear } from "../strategyTools.js";
import { StrategyPythonButton } from "./StrategyExport.jsx";

// Presentational renderer for an optimal-replacement result — used by the live
// tool and by saved analyses (which render the stored payload without refetch).
// Key figures first (#311): the optimal age and the cost-rate change, the cost-rate
// curve, then the cost rates and MTTF under Details. ``actions`` (the live
// tool's Save) sits with the answer. The best age's 90% two-sided interval (from the fit's parameter
// uncertainty, gap 1.5) is the tile's hint; without one, the one-at-a-time check sits under Details, named
// for what it is, never beside the answer. With the interval in use now (``result.current``), its cost rate
// and how far that is above the lowest sit beside the answer, and the curve marks it. ``inputs`` (the calculator's) adds Download as Python; the
// chart's CSV button saves the curve.
export default function ReplacementResult({ result, name = null, actions = null, wt, inputs = null }) {
  const unit = result?.unit || "";
  const u = unit ? ` (${unit})` : "";
  const currency = useCurrency();
  const per = unit ? unitInText(unit).replace(/s$/, "") : "unit time";
  const c = result.curve;
  // The answers also in a friendlier calendar unit ("9,730 days (≈ 26.6 years)").
  const friendly = useFriendlyUnit(unit, result.optimal_time ?? result.mttf);
  const words = unitInText(unit);
  const rateText = (v) => formatCostRate(v, currency, words);
  // Each point's own words when pointed at or tapped: the policy, the age and the cost rate, with their units.
  const at = (name) => ({ hovertemplate: `<b>${name}</b><br>at %{customdata[0]}: %{customdata[1]}<extra></extra>` });
  const traces = [fitLine({ x: c.t, y: c.cost_rate, name: "Age replacement", connectgaps: false, ...at("Age replacement"),
    customdata: c.t.map((t, i) => [formatWithUnit(t, words), rateText(c.cost_rate[i])]) })];
  if (result.run_to_failure_cost_rate != null) {
    traces.push(referenceLine({
      x: [c.t[0], c.t[c.t.length - 1]],
      y: [result.run_to_failure_cost_rate, result.run_to_failure_cost_rate],
      name: "Run-to-failure",
    }));
  }
  if (result.optimal_time != null && result.optimal_cost_rate != null) {
    traces.push(optimumMarker({
      x: [result.optimal_time],
      y: [result.optimal_cost_rate],
      name: "Optimum",
      text: [`Optimum ${formatNumber(result.optimal_time)}`],
      ...at("Optimum"),
      customdata: [[formatWithUnit(result.optimal_time, words), rateText(result.optimal_cost_rate)]],
    }));
  }
  // The interval in use now, under the curve so its label never sits on the optimum's.
  const now = currentInterval(result.current, words, currency);
  if (now) {
    traces.push(optimumMarker({
      x: [result.current.interval],
      y: [result.current.cost_rate],
      name: "Now",
      marker: { symbol: "diamond" },
      text: [`Now ${formatNumber(result.current.interval)}`],
      textposition: "bottom center",
      ...at("Now"),
      customdata: [[formatWithUnit(result.current.interval, words), rateText(result.current.cost_rate)]],
    }));
  }
  const yMax = result.run_to_failure_cost_rate
    ? Math.max(result.run_to_failure_cost_rate * 2.5, (result.current?.cost_rate || 0) * 1.1)
    : undefined;
  const layout = {
    height: 400,
    showlegend: true,
    xaxis: { title: { text: `Replacement age${u}` } },
    yaxis: {
      title: { text: `Long-run cost (${currency}) per ${per}` },
      rangemode: "tozero",
      range: yMax ? [0, yMax] : undefined,
    },
  };

  const pays = result.beneficial && result.optimal_time != null;
  const age = formatWithUnit(result.optimal_time, unitInText(unit));
  const saving = formatPercent(result.savings);
  // The best age's 90% two-sided interval from the fit's covariance (strategy_uncertainty.py), when there is one.
  const ci = result.optimal_time_interval || null;
  const interval = ci ? optimumInterval(ci, unitInText(unit)) : "";
  // Without it, the one-at-a-time check (each parameter at its bounds): a sensitivity, under Details only.
  const span = result.optimal_time_range;
  const sensitivity = !ci && pays && span?.lower != null && span?.upper != null && span.upper > span.lower
    ? sensitivityRange(span, unitInText(unit)) : "";
  // The calendar reading uses the duty typed with the costs (6,000 h a year), and
  // says so; without one it says "if it runs all the time".
  const yearly = result.yearly;
  // A model in calendar time used all year: a year is a year, so there's no duty to say.
  const allYear = yearly != null && yearly.use_per_year === wholeYear(unit);
  const perYear = allYear ? undefined : yearly?.use_per_year;
  const basis = dutyBasis(perYear, unitInText(unit));
  const withBasis = (text) => (text ? `${text} ${basis}` : "");
  const ageAlso = pays ? withBasis(friendlyText(result.optimal_time, unit, friendly, undefined, perYear)) : "";
  const rangeAlso = ci && ci.lower != null && ci.upper != null
    ? withBasis(friendlyRange(ci.lower, ci.upper, unit, friendly, undefined, perYear)) : "";
  const savingInDetails = !!now && yearly?.saving_per_year != null && yearly?.fleet_saving_per_year != null;
  const money = (v) => formatCost(v, currency, { sig: 3 });
  // Which plan a saving is against is said on it: run to failure and, with one typed, the interval in use now.
  const [one, all] = [savingsAYear(result), savingsAYear(result, yearly?.units || 1)];
  const againstNow = (v) => (v == null ? null : `${money(v)} vs the interval now`);

  return (
    <>
      {pays ? (
        <ResultSummary
          wt={wt}
          stats={[
            { label: "Optimal replacement age",
              value: <>{age}{ageAlso && <span className="friendly-unit text-muted xs">{ageAlso}</span>}</>,
              hint: interval ? `${interval}${rangeAlso ? ` (${rangeAlso})` : ""}` : undefined },
            { label: "Cost rate vs run to failure", value: `−${saving}` },
            now?.stat,
            // Four tiles at most: with the interval now and a fleet, the saving per unit is a row under Details.
            !savingInDetails && yearly?.saving_per_year != null && {
              label: "Saving a year vs run to failure, per unit", value: money(yearly.saving_per_year),
              hint: [againstNow(one.now), allYear ? `${money(yearly.cost_per_year)} a year against ${money(yearly.run_to_failure_per_year)}`
                : `at ${formatWithUnit(yearly.use_per_year, unitInText(unit))} a year`].filter(Boolean).join(", "),
            },
            yearly?.fleet_saving_per_year != null && {
              label: `Saving a year vs run to failure, ${formatNumber(yearly.units, { sig: 6 })} units`, value: money(yearly.fleet_saving_per_year),
              hint: againstNow(all.now) || undefined,
            },
          ]}
        />
      ) : (
        <ResultSummary
          wt={wt}
          stats={[
            { label: "Lowest-cost plan", value: "Run to failure", hint: interval ? `Range of the best age: ${interval}` : undefined },
            { label: "Run-to-failure cost rate", value: formatCostRate(result.run_to_failure_cost_rate, currency, unit, { sig: 4 }) },
            now?.stat,
          ]}
        />
      )}
      {(actions || inputs) && (
        <div className="rs-actions">
          {actions}
          {inputs && <StrategyPythonButton kind="optimal-replacement" inputs={inputs} />}
        </div>
      )}
      {pays && <FriendlyUnitSwitch unit={unit} value={friendly}
        note={perYear ? `Calendar time at ${formatWithUnit(perYear, unitInText(unit))} a year (the use you typed).` : undefined} />}

      <Plot data={traces} layout={layout} download={`${name || "Optimal replacement"} — cost rate`}
            csv={{ rows: () => replacementCsvRows(result), filename: csvFileName(name || "Optimal replacement", "cost rate") }} />

      <ResultDetails
        rows={[
          pays && { label: "Cost rate at the optimum", value: formatCostRate(result.optimal_cost_rate, currency, unit, { sig: 4 }) },
          now?.row,
          { label: "Run-to-failure cost rate", value: formatCostRate(result.run_to_failure_cost_rate, currency, unit, { sig: 4 }) },
          { label: `MTTF${u}`, value: formatNumber(result.mttf, { sig: 4 }) },
          sensitivity && { label: "Optimum with each parameter at its 90% bounds, one at a time", value: sensitivity },
          savingInDetails && { label: "Saving a year vs run to failure, per unit", value: money(yearly.saving_per_year) },
          savingInDetails && one.now != null && { label: "Saving a year vs the interval now, per unit", value: money(one.now) },
          result.current?.cost_per_year != null && { label: "Cost a year now, per unit", value: money(result.current.cost_per_year) },
          yearly?.cost_per_year != null && { label: "Cost a year, per unit", value: money(yearly.cost_per_year) },
          yearly?.run_to_failure_per_year != null && { label: "Run to failure a year, per unit", value: money(yearly.run_to_failure_per_year) },
        ]}
      >
        <p className="text-muted sm mt-1 mb-0">Cost rates are long-run costs per {per}.</p>
        <p className="text-muted sm mt-1 mb-0">
          Replacing at planned shutdowns? Use the <Link to="/strategy/replacement?mode=calendar">shutdown rule</Link>:
          replace at the shutdown if older than a set age.
        </p>
        {ci && result.optimal_time_interval_note && <p className="text-muted sm mt-1 mb-0">{result.optimal_time_interval_note}</p>}
        {!ci && result.optimal_time_range_note && <p className="text-muted sm mt-1 mb-0">{result.optimal_time_range_note}</p>}
      </ResultDetails>
    </>
  );
}
