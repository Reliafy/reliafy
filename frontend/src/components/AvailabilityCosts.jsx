import { unitInText } from "./unitText.js";
import { horizonWords } from "../rbdOwnership.js";
import ScrollCue from "./ui/ScrollCue.jsx";
import { prefixCurrency } from "../money.js";
import { formatBound, formatChanceSig, formatCount, formatNumber, formatPercent, formatRange } from "../format.js";
import { levelPct } from "../levels.js";
import { pointsAt } from "./availabilityPrecision.js";
import ColumnTip from "./ui/ColumnTip.jsx";
import Fold from "./ui/Fold.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import Plot from "./Plot.jsx";
import { ACCENT, DANGER, SURFACE, referenceShape } from "../plotTheme.js";
import { hoursPerUnit } from "./rbdModelText.js";
import { costBasis } from "../features/rbd/calculator/availabilityText.js";
import { contractBars, contractNote, contractParts, contractStats, downtimeRiskNote, downtimeRiskStats, periodName, shareWithYearly } from "../rbdDowntimeRisk.js";

// Cost of ownership (#99) and the failures/maintenance downtime split (#100)
// in a repairable diagram's availability results. Shown only when the diagram
// prices or maintains something (``result.costs`` / ``result.downtime``).
// Every figure says whether it's exact (RePyability's long-run values) or
// simulated (limited repair crews for wear-out lives, say).

const CATEGORY_LABELS = {
  repair: "Repairs",
  replace: "Parts",
  preventive: "Scheduled replacement",
  inspection: "Proof tests",
  component_downtime: "Block downtime",
  setup: "Maintenance set-up",
  system_downtime: "Lost production",
};

// A cost with the workspace's currency symbol (Settings › Currency).
// A thousand or more in whole units ("$12,345"), smaller amounts at three figures ("$255").
export const fmtMoney = (v) =>
  v == null || !Number.isFinite(v) ? "—" : prefixCurrency(Math.abs(v) >= 1000 ? formatCount(v) : formatNumber(v));
export const per = (unit) => (unit ? ` /${unitInText(unit).replace(/s$/, "")}` : " per unit time");
// How a figure was found, in the headline's word for the same diagram (costBasis): "numerical" at the top
// and "exact" beside the costs read as two answers.
const basisTag = (basis, result, over) => (
  <span className={"rbd-basis " + (basis || "")}>{costBasis(basis, result, over)}</span>
);

// The cost of ownership over several horizons (#319): from new (RePyability's
// expected_cost, each cost discounted from when it falls) and at the long-run
// rate (total_cost), with for ever — the net present cost — when discounted.
function HorizonTable({ table, unit, disc }) {
  const rows = table?.rows || [];
  if (rows.length < 2) return null;
  const hasNew = rows.some((r) => r.from_new != null);
  return (
    <ScrollCue className="rbd-avail-imp-scroll">
      <table className="table table-numbers">
        <thead>
          <tr>
            <th>Owned for</th>
            {hasNew && <th>From new <ColumnTip about="From new">The expected cost of owning it from new: purchases plus every repair, part, test and hour of lost production as it falls</ColumnTip></th>}
            <th>At the long-run rate <ColumnTip about="At the long-run rate">Purchases plus the long-run running cost over the horizon</ColumnTip></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.endless ? "endless" : r.horizon} className={r.set ? "changed" : ""}>
              <td>
                {horizonWords(r, unit)}
                {r.set && <small className="text-muted xs"> (set)</small>}
                {r.endless && <small className="text-muted xs"> (net present cost)</small>}
              </td>
              {hasNew && <td>{r.endless ? <span className="text-muted sm" title="Worked out from new up to a finite horizon only">—</span> : fmtMoney(r.from_new)}</td>}
              <td>{fmtMoney(r.total_cost)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-muted m-0">
        {disc ? `Present values at ${disc}% a year. ` : ""}
        {hasNew
          ? "From new counts the early years as they are — a new system fails less (or more) than in the long run."
          : table.from_new_note || ""}
      </p>
    </ScrollCue>
  );
}

// Planned vs unplanned (the Maintenance plan's results): the system's downtime from failures vs
// from planned outages (maintenance and test time), and the running cost the same way. The split is
// RePyability's (maintenance_effect): the system is down unplanned when it would still be down with
// every block in planned work counted as up. Lost production is shared out as the downtime is.
export function DowntimeSplit({ result, unit }) {
  const d = result.downtime;
  if (!d) return null;
  const total = d.total || 0;
  const share = (v) => (total > 0 ? v / total : 0);
  const u = unit ? ` ${unitInText(unit)}` : "";
  const cost = result.planned_unplanned?.cost;
  const costTotal = cost ? (cost.planned || 0) + (cost.unplanned || 0) + (cost.not_split || 0) : 0;
  const bar = (label, v, of, help, planned, text) => (
    <div className="rbd-avail-bar" key={label} title={help}>
      <span className="rbd-avail-bar-label">{label}</span>
      <span className="rbd-avail-bar-track">
        <span className={"rbd-avail-bar-fill" + (planned ? " planned" : "")} style={{ width: `${Math.round((of > 0 ? v / of : 0) * 100)}%` }} />
      </span>
      <span className="rbd-avail-bar-pct text-muted sm">{text}</span>
    </div>
  );
  return (
    <div className="rbd-avail-nodes rbd-downtime-split">
      <div className="ds-section-h">
        Planned vs unplanned {basisTag(d.basis, result)}
      </div>
      <div className="rbd-split-sub">Downtime</div>
      {bar("Unplanned", d.failures, total, "Failures, including the time a hidden failure lies undetected until a proof test.", false, shareWithYearly(d.failures, d.units_per_year, unit))}
      {bar("Planned", d.maintenance, total, "The time scheduled replacements and proof tests take blocks off-line, where that takes the system down.", true, shareWithYearly(d.maintenance, d.units_per_year, unit))}
      {cost && costTotal > 0 && (
        <>
          <div className="rbd-split-sub">Running cost{per(unit)} {basisTag(cost.basis, result)}</div>
          {bar("Unplanned", cost.unplanned, costTotal, "Repairs and parts at failures, and the lost production failures cause.", false, fmtMoney(cost.unplanned))}
          {bar("Planned", cost.planned, costTotal, "Scheduled replacements, proof tests and condition inspections, and the lost production planned outages cause.", true, fmtMoney(cost.planned))}
          {cost.not_split > 0 && bar("Not split", cost.not_split, costTotal, "Maintenance-group set-up costs (charged at failures and planned work alike) and blocks' own downtime costs.", false, fmtMoney(cost.not_split))}
        </>
      )}
      <p className="text-muted m-0">
        Of the {formatPercent(total, { sig: 3 })} unavailability, {formatPercent(share(d.failures))} comes from failures and{" "}
        {formatPercent(share(d.maintenance))} from maintenance and test time
        {d.planned_outages_per_window != null && ` (${formatNumber(d.planned_outages_per_window)} planned outages of the system per ${formatNumber(result.t_simulation, { sig: 5 })}${u} window)`}.
        {" "}Method: downtime is unplanned when the system would still be down with every block in planned work counted as up, planned otherwise
        {d.basis === "simulation" && d.split_simulations
          ? ` (shares from ${formatCount(d.split_simulations)} simulations of the window, applied to this run's unavailability)`
          : ""}
        {cost?.lost_production ? "; lost production is shared out in the same proportions" : ""}.
      </p>
    </div>
  );
}

// What the scheduled replacements buy against running to failure (exact long-run values): failures
// avoided, by block and for the system, and the downtime and running cost with and without them.
export function PlanEffect({ result, unit }) {
  const e = result.plan_effect;
  if (!e) return null;
  if (!e.available) {
    return (
      <div className="rbd-avail-nodes rbd-plan-effect">
        <div className="ds-section-h">What the plan buys</div>
        <p className="text-muted m-0">{e.reason}</p>
      </div>
    );
  }
  // Per year where the diagram's unit is a calendar one, else per unit time.
  const yearly = e.units_per_year != null;
  const scale = yearly ? e.units_per_year : 1;
  const perTxt = yearly ? " a year" : unit ? ` per ${unitInText(unit).replace(/s$/, "")}` : " per unit time";
  const n = (v) => (v == null || !Number.isFinite(v) ? "—" : formatNumber(v * scale));
  const sys = e.system_failures;
  const una = e.unavailability;
  const c = e.cost_rate;
  return (
    <div className="rbd-avail-nodes rbd-plan-effect">
      <div className="ds-section-h">What the plan buys {basisTag(e.basis, result)}</div>
      <div className="rbd-avail-metrics">
        <div className="alt-metric" title={`Block failures${perTxt} with the scheduled replacements, against running every block to failure`}>
          <span className="k">Failures avoided{perTxt}</span>
          <span className="v">{n(e.block_failures_avoided)}</span>
        </div>
        <div className="alt-metric" title="The system's failures with the plan, and running to failure">
          <span className="k">System failures{perTxt}</span>
          <span className="v">{n(sys.with_plan)} <small className="text-muted xs">vs {n(sys.run_to_failure)}</small></span>
        </div>
        <div className="alt-metric" title="Long-run unavailability with the plan, and running to failure">
          <span className="k">Unavailability</span>
          <span className="v">{formatPercent(una.with_plan, { sig: 3 })} <small className="text-muted xs">vs {formatPercent(una.run_to_failure, { sig: 3 })}</small></span>
        </div>
        <div className="alt-metric" title="Long-run unavailability with the plan minus running to failure, in percentage points (planned work's time included)">
          <span className="k">Unavailability change, points</span>
          <span className="v">{pointsAt(una.with_plan - una.run_to_failure, 3)}</span>
        </div>
        {c && (
          <div className="alt-metric" title="Long-run running cost with the plan, and running to failure">
            <span className="k">Running cost{per(unit)}</span>
            <span className="v">{fmtMoney(c.with_plan)} <small className="text-muted xs">vs {fmtMoney(c.run_to_failure)}</small></span>
          </div>
        )}
      </div>
      {e.blocks.length > 0 && (
        <ScrollCue className="rbd-avail-imp-scroll">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>Block</th>
                <th>Failures{perTxt} <ColumnTip about="Failures">Its failures with the scheduled replacement</ColumnTip></th>
                <th>Run to failure <ColumnTip about="Run to failure">Its failures if it ran to failure</ColumnTip></th>
                <th>Avoided</th>
              </tr>
            </thead>
            <tbody>
              {e.blocks.map((b) => (
                <tr key={b.id}>
                  <td>{b.label}</td>
                  <td>{n(b.failures_with_plan)}</td>
                  <td>{n(b.failures_run_to_failure)}</td>
                  <td>{n(b.failures_avoided)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      )}
      <p className="text-muted m-0">
        Against the same diagram with no scheduled replacements (proof tests kept), in the long run.
      </p>
    </div>
  );
}

// Each simulated period against the contract's target (a guarantee), in view under the answer: the
// tiles, and the periods drawn either side of the target. On a diagram with ``capacities`` it comes
// twice, on output and then on hours, each headed with what it counts. Only with a simulation.
const AGAINST = {
  output: { head: "Output", axis: (one) => `Output in a ${one}, as a share` },
  hours: { head: "Hours with any output", axis: (one) => `Availability in a ${one}, any output` },
  null: { head: "Availability", axis: (one) => `Availability in a ${one}` },
};
export function ContractResult({ result, unit, capacities }) {
  const parts = contractParts(result.contract, capacities);
  if (!parts.length) return null;
  const hpu = hoursPerUnit(unit);
  const name = periodName(result.contract.period, hpu);
  const target = `${formatNumber(result.contract.target, { sig: 4 })}%`;
  return (
    <section className="rbd-costs stack" aria-label="Availability contract" data-testid="rbd-contract">
      {parts.map(({ by, c }) => {
        const bars = contractBars(c);
        const { head, axis } = AGAINST[by];
        const title = <>{head} against {target} <span className="rbd-basis simulation">simulated</span></>;
        // By output and by hours: the output is what's guaranteed on such a diagram, the hours are beside the answer already.
        const second = by === "hours" && parts.length > 1;
        const Box = second ? Fold : "section";
        return (
          <Box key={by || "availability"} {...(second ? { title, label: `${head} against ${target}` } : { className: "stack", "aria-label": `${head} against ${target}` })}>
            {!second && <div className="ds-section-h">{title}</div>}
            <ResultSummary stats={contractStats(c, hpu, by)}>{contractNote(c, unit, hpu, by)}</ResultSummary>
            {bars && (
              <Plot
                download={`${head} per ${name.one} against ${target}`}
                data={bars.map((b) => ({
                  type: "bar", x: b.x, y: b.y, width: b.width, name: b.name,
                  marker: { color: b.below ? DANGER : ACCENT, line: { color: SURFACE, width: 1 },
                            ...(b.below ? { pattern: { shape: "/", size: 6, solidity: 0.35 } } : {}) },
                  hovertemplate: `%{x:.4~g}%: %{y:.3~g}% of ${name.many}<extra>${b.name}</extra>`,
                }))}
                layout={{
                  height: 260, barmode: "overlay", bargap: 0, showlegend: true,
                  xaxis: { title: { text: `${axis(name.one)}${c.periods.first_and_below ? " (the first bar holds the worst too)" : ""}` }, ticksuffix: "%" },
                  yaxis: { title: { text: `Share of ${name.many}` }, ticksuffix: "%", rangemode: "tozero" },
                  shapes: [referenceShape({ x: c.target })],
                }}
              />
            )}
          </Box>
        );
      })}
    </section>
  );
}

// Downtime risk (gap 4.6): the spread of the window's downtime with every simulation (its cost and
// threshold once set under ⋯ › Costs…). Labelled numbers (rbdDowntimeRisk.js).
export function DowntimeRisk({ result, unit }) {
  const risk = result.downtime_risk;
  if (!risk && !result.downtime_risk_error) return null;
  return (
    <div className="rbd-costs stack">
      {result.downtime_risk_error && <p className="text-muted m-0" role="note">! {result.downtime_risk_error}</p>}
      {risk && (
        <>
          <div className="ds-section-h">Downtime risk <span className="rbd-basis simulation">simulated</span></div>
          <ResultSummary stats={downtimeRiskStats(risk, unit)}>{downtimeRiskNote(risk, unit)}</ResultSummary>
        </>
      )}
    </div>
  );
}

export default function AvailabilityCosts({ result, unit }) {
  const c = result.costs;
  if (!c) return null;
  const u = unit ? ` ${unitInText(unit)}` : "";
  const sim = c.simulated;
  // The window's mean cost is exact (RePyability's expected_cost) where it can
  // be; the interval and percentiles are the simulation's.
  const simMeanExact = !!sim && !!sim.mean_basis && sim.mean_basis !== "simulation";
  const cats = Object.entries(c.by_category || {}).filter(([, v]) => v > 0);
  const catTotal = cats.reduce((s, [, v]) => s + v, 0);
  const blocks = c.blocks || [];
  const hasAcq = c.acquisition_cost > 0;
  // A discount rate (% a year, #219) makes the total a present value.
  const disc = c.discount_rate > 0 ? c.discount_rate : null;
  // From new where RePyability has it (#319), else at the long-run rate; a
  // simulated rate has no present value (the undiscounted total stands).
  const fromNew = c.total_cost_from_new != null;
  const noPv = c.total_cost == null && c.present_value_note;
  const total = fromNew ? c.total_cost_from_new : noPv ? c.undiscounted_total_cost : c.total_cost;
  const totalTitle = fromNew
    ? `The expected cost of owning it from new: purchases plus every cost as it falls over ${formatNumber(c.horizon, { sig: 5 })}${u}${disc ? `, discounted at ${disc}% a year` : ""}. At the long-run rate: ${fmtMoney(c.total_cost)}.`
    : noPv ? c.present_value_note
    : `Purchase prices + running cost over ${formatNumber(c.horizon, { sig: 5 })}${u}${disc ? `, discounted at ${disc}% a year (present value; undiscounted ${fmtMoney(c.undiscounted_total_cost)})` : ""}${c.horizon_basis === "window" ? " (the simulated window — set an ownership horizon under Costs on the Builder tab)" : ""}`;

  return (
    <div className="rbd-costs stack">
      <div className="ds-section-h">Cost of ownership</div>
      <div className="rbd-avail-metrics">
        {c.priced && (
          <div className="alt-metric" title={c.cost_rate_basis === "exact" ? `Long-run cost per unit time (${costBasis("exact", result)})` : "Simulated mean cost per unit time over the window"}>
            <span className="k">Running cost {basisTag(c.cost_rate_basis, result)}</span>
            <span className="v">{fmtMoney(c.cost_rate)}{per(unit)}</span>
          </div>
        )}
        <div className="alt-metric" title={totalTitle}>
          <span className="k">
            Total cost over {formatNumber(c.horizon, { sig: 5 })}{u}
            {disc && !noPv && <> <span className="rbd-basis">PV {disc}%/yr</span></>}
            {fromNew && <> <span className="rbd-basis">from new</span></>}
          </span>
          <span className="v">{fmtMoney(total)}</span>
        </div>
        {hasAcq && (
          <div className="alt-metric" title="Sum of the blocks' purchase prices">
            <span className="k">Purchase</span>
            <span className="v">{fmtMoney(c.acquisition_cost)}</span>
          </div>
        )}
        {sim && (
          <div className="alt-metric" title={`Cost of a ${formatNumber(sim.t_simulation, { sig: 5 })}${u} window from new: the mean (${costBasis(simMeanExact ? "exact" : "simulation", result, "window")}), and the simulated budget 9 windows in 10 stay under`}>
            <span className="k">Window cost {basisTag(simMeanExact ? "exact" : "simulation", result, "window")}</span>
            <span className="v">{fmtMoney(sim.mean)} <small className="text-muted xs">P90 {fmtMoney(sim.percentiles?.["90"])}</small></span>
          </div>
        )}
      </div>

      <HorizonTable table={c.by_horizon} unit={unit} disc={noPv ? null : disc} />

      {cats.length > 0 && (
        <div className="rbd-avail-nodes">
          {cats.map(([k, v]) => (
            <div className="rbd-avail-bar" key={k}>
              <span className="rbd-avail-bar-label">{CATEGORY_LABELS[k] || k}</span>
              <span className="rbd-avail-bar-track">
                <span className="rbd-avail-bar-fill cost" style={{ width: `${Math.round((v / (catTotal || 1)) * 100)}%` }} />
              </span>
              <span className="rbd-avail-bar-pct text-muted sm">{formatPercent(v / (catTotal || 1))}</span>
            </div>
          ))}
        </div>
      )}

      {blocks.length > 0 && (
        <ScrollCue className="rbd-avail-imp-scroll">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>Block</th>
                <th>Cost{per(unit)} <ColumnTip about="Cost">The block's own running cost: its repairs, parts, scheduled replacements, proof tests and own downtime (lost production is the system's)</ColumnTip></th>
                <th>Share of the blocks' cost <ColumnTip about="Share of the blocks' cost">Its share of what the blocks themselves cost to run. Lost production isn't in it: that is the system's, and follows the share of downtime.</ColumnTip></th>
                <th>Share of downtime <ColumnTip about="Share of downtime">Its share of the system's downtime (exact failure-oriented criticality where available, else simulated)</ColumnTip></th>
                {hasAcq && <th>Purchase</th>}
              </tr>
            </thead>
            <tbody>
              {blocks.map((b) => (
                <tr key={b.id}>
                  <td>{b.label}</td>
                  <td>{fmtMoney(b.rate)}</td>
                  <td>{b.cost_share == null ? "—" : formatChanceSig(b.cost_share, { sig: 2 })}</td>
                  <td>{b.downtime_share == null ? "—" : formatChanceSig(b.downtime_share, { sig: 2 })}</td>
                  {hasAcq && <td>{b.acquisition ? fmtMoney(b.acquisition) : "—"}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      )}

      <p className="text-muted m-0">
        {c.priced
          ? c.cost_rate_basis === "exact"
            ? `The running cost is RePyability's long-run rate (${costBasis("exact", result)})`
            : "The running cost is the simulated mean — this diagram has no exact long-run value (limited repair crews for wear-out lives, say)"
          : "Nothing is priced per failure or per hour"}
        {c.downtime_cost_rate > 0 && `; lost production is ${fmtMoney(c.downtime_cost_rate)}${per(unit)} of system downtime`}.{" "}
        The total cost of ownership is the purchase prices plus the running costs over {formatNumber(c.horizon, { sig: 5 })}{u}
        {c.horizon_basis === "window" ? " (the simulated window; set an ownership horizon under Costs on the Builder tab)" : ""}
        {fromNew ? ", from new" : ", at that rate"}
        {noPv
          ? <>, undiscounted. {c.present_value_note}</>
          : disc
          ? <>, as a present value at {disc}% a year: the purchases at the start and the running costs discounted ({fmtMoney(c.undiscounted_total_cost)} undiscounted at the long-run rate).{c.present_value_note ? ` ${c.present_value_note}` : ""}{sim ? " The window's cost isn't discounted." : ""}</>
          : ", undiscounted."}
        {sim && sim.lower != null && (simMeanExact
          ? ` A ${formatNumber(sim.t_simulation, { sig: 5 })}${u} window from new costs ${fmtMoney(sim.mean)} on average (exact; the simulation gives ${formatRange(sim.lower, sim.upper, fmtMoney)}, ${levelPct(sim.confidence || 0.95)} two-sided); 1 simulated window in 10 costs more than ${fmtMoney(sim.percentiles?.["90"])}.`
          : ` A simulated ${formatNumber(sim.t_simulation, { sig: 5 })}${u} window from new costs ${formatBound(sim.mean, { lower: sim.lower, upper: sim.upper }, { level: sim.confidence || 0.95, form: "sentence", fmt: fmtMoney })} on average; 1 window in 10 costs more than ${fmtMoney(sim.percentiles?.["90"])}.`)}
      </p>
    </div>
  );
}
