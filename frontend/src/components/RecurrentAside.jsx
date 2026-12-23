import { Meanings, MeaningsButton, useMeanings } from "./FigureMeanings.jsx";
import { repairableMeanings } from "../figureMeanings.js";
import { formatDecimals, formatNumber, formatWithUnit } from "../format.js";
import { unitInText } from "./unitText.js";
import { growthModels, shareOf } from "../otherGrowth.js";
import { boundWords } from "../lifeResults.js";
import { COLORWAY } from "../plotTheme.js";
import { ciLevelOf, ciPct } from "../levels.js";
import Panel from "./Panel.jsx";
import { boundText } from "./panel.js";
import "./RecurrentAside.css";
import Swatch from "./ui/Swatch.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { pText } from "../modelChecks.js";
import { apart, systemNoun } from "../systemNames.js";
import { AIC_NOTE, trialsRange, trialsReliability, trialsShare,
  endNumber, constantRateCheck,
  ciText, clippedPct, dataText, faultsReading, familyOf, growthReading, hasSpreadBand, lastStep, pct, ratioText, restoresRange,
  rateWords, scaledParam,
} from "../recurrentResults.js";

const sig = (v, n = 3) => formatNumber(v, { sig: n });

// A two-sided interval as a Panel bound: "1.53–2.78 · 90% two-sided".
// A two-sided interval in the row form; one with no upper end (a likelihood-ratio
// interval the data leave open: Jelinski-Moranda's faults left) shows its lower end.
const twoSided = (ci, r, n = 3) => (ciText(ci, n)
  ? boundText({ lo: sig(ci[0], n), hi: sig(ci[1], n), level: ciLevelOf(r) })
  : ci && Number.isFinite(ci[0]) && ci[1] == null
    ? `${boundText({ lo: sig(ci[0], n), level: ciLevelOf(r), side: "lower" }).replace("one-sided", "two-sided")}, no upper limit`
    : null);

// The panel beside a repairable model's mean cumulative function (the
// Failures over time tab), like a non-repairable model's: the failure rate and
// MTBF now (for imperfect repair, how much a repair restores and the systems
// due soonest), the model in words, and a card with the model, its data and
// links to its fit statistics (Diagnostics) and every parameter (Data).
//
// ``share``: on a software growth model, the share of the faults the testing is asked for (GrowthModels' choice).
export default function RecurrentAside({ r, onStats = null, onData = null, onNext = null, share = 0.95 }) {
  const fam = familyOf(r);
  const meanings = useMeanings();
  const unit = String(r.unit || "").trim().toLowerCase();
  const aic = (r.gof || []).find((g) => g.id === "aic");
  const data = dataText(r);
  const steady = constantRateCheck(r);
  const rest = r.restoration;
  const b = r.growth_basis;
  const shape = b && (r.params || []).find((p) => p.name === b.parameter);

  // Labelled figures only: a repair's restored share is in its card, a renewal's method is said,
  // and the server's sentences reading the result aren't shown.
  let reading = null;
  if (fam === "renewal") {
    reading = null;
  } else if (r.renewal) {
    reading = r.renewal.method ? { title: "Method", text: r.renewal.method } : null;
  } else if (r.faults && !r.trials) {
    reading = faultsReading(r);
  } else {
    reading = growthReading(r);
  }

  // Several systems are lined up at their own starts: the trend is inside each one's record (within a month, where
  // each system is a month), not from one to the next.
  const trendOver = r.n_systems > 1 ? `Trend within each ${systemNoun(r)}` : `Trend over the ${unit || "record"}`;

  return (
    <>
      {r.faults?.finite && !r.trials && <FaultsCard r={r} unit={unit} share={share} />}
      {fam !== "renewal" && r.mtbf != null && <NowCard r={r} unit={unit} />}
      {fam === "renewal" && rest && <RepairCard rest={rest} level={ciPct(r)} />}
      {fam === "renewal" && r.next_failure?.units?.length > 0 && <NextCard nf={r.next_failure} unit={unit} onNext={onNext} />}

      {reading && (
        <div className="life-reading">
          <div className="life-reading-title">{reading.title}</div>
          <div>{reading.text}</div>
        </div>
      )}

      <Panel mode="inline" compact title="Model"
             aside={<MeaningsButton state={meanings} />}
             facts={[
               { key: "model", label: "Model", value: fam === "regression" && r.baseline ? `${r.baseline.name} baseline` : r.model?.name || "—" },
               shape && fam !== "renewal" && (() => {
                 const d = scaledParam(r, shape);
                 return { key: "shape", label: d.label, value: sig(d.value), bound: twoSided(d.ci, r) };
               })(),
               data && { key: "data", label: "Data", value: data },
               r.faults && r.gof_test?.p_value != null && {
                 key: "gof", label: "Fit test", value: pText(r.gof_test.p_value), bound: "Cramér-von Mises",
                 title: "The chance of failures at least this far from the model's curve, if the model were right." },
               onStats && steady && { key: "trend", label: trendOver, value: steady, bound: "Laplace test", onClick: onStats,
                            ariaLabel: `${trendOver}, Laplace test: ${steady}. Null hypothesis: a constant failure rate. Open Diagnostics` },
               onStats && { key: "stats", label: "Fit statistics", value: aic ? `AIC ${formatNumber(aic.value, { sig: 5 })}` : "Checks",
                            onClick: onStats, ariaLabel: `Fit statistics: ${aic ? `AIC ${formatNumber(aic.value, { sig: 5 })}` : "checks"}. Open Diagnostics` },
               onData && { key: "params", label: "Every parameter", value: String((r.params || []).length + (r.coefficients || []).length),
                           onClick: onData, ariaLabel: "Every parameter. Open Data" },
             ]}>
        {meanings.open && (
          <Meanings state={meanings} guide="recurrent-events" anchor="reading-the-result"
                    terms={repairableMeanings({ powerLaw: fam === "nhpp" && shape?.name === "beta", intervals: !r.from_params })} />
        )}
      </Panel>
    </>
  );
}

// The failure rate and MTBF at the end of the data (for a covariate model,
// the fleet's average system), with the demonstrated MTBF's lower bound.
function NowCard({ r, unit }) {
  const at = r.end_of_observation ?? r.horizon;
  const dm = r.demonstrated_mtbf;
  const rate = Number.isFinite(r.rocof) ? rateWords(r.rocof, unit, 3) : null;
  const level = Math.round((dm?.confidence || 0.9) * 100);
  const fmtT = (v) => `${formatNumber(v)}${unit ? ` ${unit}` : ""}`;
  const mtbfTitle = [
    `MTBF now: 1 ÷ the failure rate at the end of the data${r.model?.id === "crow_amsaa" ? ", with the shape β as fitted" : ""}`,
    dm?.lower != null ? boundWords(level, "lower", dm.lower, null, fmtT) : null,
    ciText(r.mtbf_ci) ? `${ciPct(r)} interval ${ciText(r.mtbf_ci)}` : null,
  ].filter(Boolean).join(". ");
  const trial = trialsReliability(unit, r.rocof, 1, r.rocof_ci);
  const sub = at != null
    ? `at ${endNumber(at)}${unit ? ` ${unit}` : ""}${r.rates_at ? ", at the fleet's average covariates" : ""}` : null;
  return (
    <Panel mode="inline" compact className="life-card" title={r.from_params ? "At the horizon" : apart(r) ? "Now, all together" : "Now"} sub={sub}
           facts={[
             ...(trial ? [{ key: "trial", label: "Reliability, each trial", value: trialsShare(trial),
                            bound: trial.ci ? `${trialsRange(trial)} · ${ciPct(r)} two-sided` : null }] : []),
             ...(r.rates_by_group || []).filter((g) => g.mtbf != null).map((g) => ({
               key: `g-${g.label}`, label: `MTBF, ${g.label}`, value: sig(g.mtbf),
               bound: g.mtbf_lower != null ? boundText({ lo: sig(g.mtbf_lower), level: 0.9, side: "lower" }) : null,
             })),
             {
               // A tried design has trials between failures, not a time.
               key: "mtbf", label: trial ? "Trials between failures" : `MTBF${unit ? ` (${unit})` : ""}`, value: sig(r.mtbf), title: `${mtbfTitle}.`,
               bound: dm?.lower != null ? boundText({ lo: sig(dm.lower), level, side: "lower" }) : twoSided(r.mtbf_ci, r),
             },
             {
               // Per 1,000 (or more) where it's small, as the Calculator shows it: never 3.4e-5.
               key: "rate", label: "Failure rate", value: rate ? `${rate.value}${rate.per ? ` ${rate.per}` : ""}` : sig(r.rocof),
               bound: twoSided(rate ? r.rocof_ci?.map((c) => (c == null ? c : c * rate.k)) : r.rocof_ci, r),
             },
           ]} />
  );
}

// The growth models fitted to the same data, side by side under the chart: two of them an AIC point apart can
// leave very different numbers of faults. The share of the faults to find is chosen here, for the chart and the
// Faults card too.
export function GrowthModels({ r, share = 0.95, onShare = null }) {
  const shares = r.faults?.shares || [];
  const rows = growthModels(r, share);
  if (!rows.length) return null;
  const u = r.unit ? ` (${unitInText(String(r.unit).toLowerCase())})` : "";
  return (
    <Panel mode="inline" compact className="mf-flex-none" title="Growth models on this data"
           sub={r.gof_test?.p_value != null && `Fit test of this model: ${pText(r.gof_test.p_value)} (Cramér-von Mises)`}
           aside={onShare && shares.length > 1 && (
             <SegmentedControl size="sm" label="Share of the faults to find" value={share} onChange={onShare}
                               options={shares.map((s) => ({ value: s.share, label: `${pct(s.share)} found` }))} />
           )}>
      <ScrollCue>
        <table className="table table-numbers table-compact">
          <thead>
            <tr>
              <th>Model</th>
              <th>AIC</th>
              <th>Faults left</th><th>{pct(share)} found by{u}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.id} className={m.own ? "is-selected" : undefined}>
                <td>{m.name}{m.own && <span className="text-muted xs"> · this model</span>}</td>
                <td>{m.aic == null ? "—" : formatDecimals(m.aic, { min: 1, max: 1 })}</td>
                <td>{m.reason ? <span className="text-muted xs">{m.reason}</span> : m.left == null ? "no total" : sig(m.left)}</td>
                <td>{m.foundBy == null ? "—" : sig(m.foundBy)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      <p className="text-muted xs mf-pad">{AIC_NOTE}</p>
    </Panel>
  );
}

// A software growth model's faults: how many are left and expected in all
// (each with its 90% two-sided interval), how many were found, and the
// testing that would find 95% of them.
function FaultsCard({ r, unit, share: asked }) {
  const f = r.faults;
  const to = shareOf(f, asked) || {};
  const each = f.per_system ? ", per system" : "";
  const share = pct(to.share ?? f.share);
  return (
    <Panel mode="inline" compact className="life-card" title="Faults"
           sub={`after ${endNumber(f.at)}${unit ? ` ${unit}` : ""} of testing${each}`}
           facts={[
             { key: "left", label: "Left", value: sig(f.remaining), bound: twoSided(f.remaining_ci, r),
               title: "The faults expected to be left: the expected total less those expected by the end of the test." },
             { key: "total", label: "Expected in all", value: sig(f.total), bound: twoSided(f.total_ci, r),
               title: f.total_floor != null ? "The range starts no lower than the faults already found." : undefined },
             { key: "found", label: "Found", value: formatNumber(f.found, { sig: f.per_system ? 3 : 6 }),
               bound: f.share_found != null ? `${pct(f.share_found)} of the expected total` : null },
             to.at != null && {
               key: "to", label: `${share} found by${unit ? ` (${unit})` : ""}`, value: sig(to.at),
               bound: twoSided(to.ci, r) || (to.reached ? "inside the test" : null),
               title: to.reached ? `${share} of all faults were expected to be found within the test.` : "Testing time from the start.",
             },
             to.at != null && to.more != null && {
               key: "more", label: `More testing for ${share}${unit ? ` (${unit})` : ""}`, value: sig(to.more),
               bound: twoSided(to.more_ci, r),
             },
           ]}>
      {f.total_ci && f.remaining_ci && (
        <p className="text-muted xs mf-pad">Each range is worked out on its own: left and found don’t add up to the range in all.
          With little of the levelling off seen yet, their upper ends are too low.</p>
      )}
    </Panel>
  );
}

// A repair's effectiveness as shown: kept inside 0%–100%, a clipped value
// labelled with its unclipped one ("0% (clipped; unclipped −0.5%)"), unless its
// whole interval is below 0%, as the words say.
const shownEffectiveness = (rest) => {
  const e = rest.effectiveness;
  const ci = rest.effectiveness_ci;
  return e < 0 && ci && ci[1] < 0 ? pct(e) : clippedPct(e);
};

// Imperfect repair: how much of the age a repair takes away (or, for G1, the
// gap ratio), with its interval.
function RepairCard({ rest, level }) {
  const range = restoresRange(rest);
  const ratioCi = rest.ratio != null && rest.ratio_ci ? ciText(rest.ratio_ci, 3) : null;
  const shown = rest.ratio != null ? ratioCi : range?.text;
  return (
    <Panel mode="inline" compact className="life-card" title="Each repair"
           facts={[{
             key: "restores",
             label: rest.ratio != null ? "Gap ratio" : rest.parameter === "q"
               ? <>Restores <span className="text-muted xs">1 − q, q = {formatNumber(rest.value, { sig: 3 })}</span></> : "Restores",
             value: rest.ratio != null ? ratioText(rest.ratio) : shownEffectiveness(rest),
             bound: shown ? `${shown} · ${level} two-sided` : null,
             title: rest.scale || undefined,
           }]}>
      {rest.ratio == null && (rest.parameter === "q" || range?.reach) && (
        <p className="text-muted sm mf-pad">
          {rest.parameter === "q" ? "q is the share of the age a repair leaves; it restores the rest. " : ""}
          {range?.reach ? `The ${level} range is ${range.reach}.` : ""}
        </p>
      )}
    </Panel>
  );
}

// Imperfect repair: the two systems due soonest (every one under Plan ahead),
// by the median time to their next failure from where their history leaves them.
function NextCard({ nf, unit, onNext }) {
  const rows = nf.units.slice(0, 2);
  return (
    <Panel mode="inline" compact className="life-card" title="Next failure"
           sub={unit ? `${unit} from now` : "from now"}
           facts={[
             ...rows.map((u) => ({
               key: u.system, label: u.system, value: u.median != null ? `half by ${sig(u.median)}` : "—",
               bound: u.b10 != null ? `1 in 10 by ${sig(u.b10)}` : null,
               title: `${u.system}: ${u.failures} failures, ${formatNumber(u.since_failure)}${unit ? ` ${unit}` : ""} since the last. Half the chance of a failure within ${formatNumber(u.median)}; a 10% chance within ${formatNumber(u.b10)}.`,
             })),
             onNext && nf.units.length > 2 && {
               key: "every", label: "Every system", value: String(nf.units.length), onClick: onNext,
               ariaLabel: `Every system: ${nf.units.length}. Open Plan ahead`,
             },
           ]} />
  );
}

// "last at 2,870 hours": when a cause was last seen, on its system's clock (the last step of its MCF).
function lastSeen(cause, unit) {
  const at = lastStep(cause.mcf);
  return at == null ? null : `last at ${formatWithUnit(at, unitInText(unit || ""), { sig: 4 })}`;
}

// The By cause view's panel: each cause (choose one to see its band), its
// failures and growth shape, and the chosen cause's reading.
export function CausesSide({ r, chosen, onChoose }) {
  const bc = r.by_cause || {};
  const causes = bc.causes || [];
  const current = causes.find((c) => c.label === chosen) || causes[0];
  // Each cause's interval is at the level its fit was worked out at: its own
  // ci_level, else the model's (a fit saved before either carries none: 95%).
  const reading = current?.fit
    ? growthReading({ ...current.fit, ci_level: current.fit.ci_level ?? bc.ci_level ?? r.ci_level })
    : null;
  return (
    <>
      {/* Choosing a cause picks its band, so its rows are toggle buttons (not the Panel's
          way-deeper rows), laid out as the Panel's ruled rows. */}
      <Panel mode="inline" compact title="Causes" sub="failures · shape β · last seen">
        <div className="rec-causes" role="group" aria-label="Choose a cause">
          {causes.map((c, k) => (
            <button type="button" key={c.label}
                    className={"plain rec-cause-row" + (c === current ? " on" : "")}
                    aria-pressed={c === current} onClick={() => onChoose(c.label)}>
              <Swatch color={COLORWAY[k % COLORWAY.length]} className="rec-cause-k">{c.label}</Swatch>
              <span className="pnl-v">{c.failures} <span className="text-muted xs">({pct(c.share)})</span></span>
              <span className="rec-cause-more text-muted xs">
                {[c.fit && `β ${formatNumber(c.fit.beta, { sig: 3 })}`, lastSeen(c, r.unit)].filter(Boolean).join(" · ")}
              </span>
            </button>
          ))}
        </div>
      </Panel>
      {current && reading && (
        <div className="life-reading">
          <div className="life-reading-title">{current.label}: {reading.title.toLowerCase()}</div>
          <div>{reading.text}</div>
        </div>
      )}
      <p className="life-method text-muted xs">
        {bc.model || "Crow-AMSAA per cause"}{bc.aic != null ? ` · AIC ${formatNumber(bc.aic, { sig: 5 })} (not comparable with the all-failures AIC)` : ""}.
        {bc.note ? ` ${bc.note}` : ""}{causes.some((c) => hasSpreadBand(r, c.mcf)) ? ` Choose a cause to see its ${ciPct(r)} band.` : ""}
      </p>
    </>
  );
}
