import { useState } from "react";
import Select from "./Select.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatBound, formatCount, formatNumber, formatPercentDecimals, roundSig } from "../format.js";
import { levelPct } from "../levels.js";
import { BAND_FILL } from "../plotTheme.js";
import { lifeBoundText, reliabilityBoundText, reliabilityIntervalText } from "../rbdCalcText.js";
import ScrollCue from "./ui/ScrollCue.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import Callout from "./ui/Callout.jsx";

// Confidence band on a non-repairable RBD's reliability (#103): the spread of
// the system reliability, MTTF and B-lives over draws of the fitted blocks'
// parameters (RePyability 0.9's parameter uncertainty). The backend returns
// `result.band` = { level, n_draws, sf_lower, sf_upper, mttf, blife,
// uncertain, fixed } when asked with { band: { level } }.

const LEVELS = [0.8, 0.9, 0.95, 0.99];
const pct = levelPct;

// What the band is, as RePyability says (band.kind): a confidence band from fits'
// covariances, a credible band from Bayesian updates' posteriors, or both at once.
export const bandWord = (band) =>
  band?.kind === "credible" ? "credible" : band?.kind === "mixed" ? "confidence and credible" : "confidence";

// Interval ends at four figures, to tell close values apart.
const four = (n) => formatNumber(n, { sig: 4 });

// Toggle + level, shown with the calculator's other inputs.
export function BandControls({ value, onChange }) {
  return (
    <Field as="fieldset" label="Confidence band" className="rbd-band-controls">
      <div className="rbd-band-row cluster flex-nowrap">
        <Checkbox
          className="rbd-band-toggle"
          title="Carry the uncertainty in blocks' fitted models through to the system"
          checked={value.on}
          onChange={(e) => onChange({ ...value, on: e.target.checked })}
          label={<span>{value.on ? "On" : "Off"}</span>}
        />
        <Select
          className="rbd-band-level"
          value={value.level}
          disabled={!value.on}
          onChange={(level) => onChange({ ...value, level: Number(level) })}
          options={LEVELS.map((l) => ({ value: l, label: pct(l) }))}
          title="Confidence level"
          ariaLabel="Confidence level"
        />
      </div>
    </Field>
  );
}

// Whether a result carries a drawable band.
export const hasBand = (band) => !!band && Array.isArray(band.sf_lower) && Array.isArray(band.sf_upper);

// Shaded band traces for the system curve; put them before the system trace.
export function bandTraces(band, x, active) {
  if (!hasBand(band)) return [];
  const flip = (a) => a.map((v) => (v == null ? null : 1 - v));
  const lower = active === "sf" ? band.sf_lower : flip(band.sf_upper);
  const upper = active === "sf" ? band.sf_upper : flip(band.sf_lower);
  return [
    { x, y: lower, mode: "lines", type: "scatter", line: { width: 0 }, hoverinfo: "skip", showlegend: false },
    {
      x, y: upper, mode: "lines", type: "scatter", line: { width: 0 },
      fill: "tonexty", fillcolor: BAND_FILL,
      // The band drawn is two-sided (the stated answers carry their one-sided bound), and says so.
      name: `${pct(band.level)} ${bandWord(band)} band (two-sided)`, hoverinfo: "skip",
    },
  ];
}

// The bound under a headline figure, in the design system's row form: a life
// (``life``: the MTTF, a B-life) its one-sided lower bound, "≥ 1,880 hours ·
// 90% one-sided" (the app's rule); anything else its two-sided interval,
// "0.8763–0.9521 · 90% two-sided".
export function BandInterval({ band, interval, life = false, unit = "" }) {
  if (!band || !interval || (interval.lower == null && interval.upper == null)) return null;
  if (life) {
    const text = lifeBoundText(interval, band.level, unit);
    return text ? (
      <div className="rbd-band-iv text-muted xs" title="One-sided lower bound from the fitted models' uncertainty: at least this long, at this confidence">
        {text}
      </div>
    ) : null;
  }
  // An interval with an end beyond the axis isn't shown (its level would be wrong).
  const text = formatBound(null, { lower: interval.lower, upper: interval.upper }, { level: band.level, fmt: four });
  return text ? (
    <div className="rbd-band-iv text-muted xs" title={`${pct(band.level)} two-sided interval from the fitted models' uncertainty`}>
      {text}
    </div>
  ) : null;
}

// Which blocks carried uncertainty, and which were treated as fixed (and why).
export function BandNote({ band }) {
  if (!band) return null;
  const uncertain = band.uncertain || [];
  const fixed = band.fixed || [];
  // Group the uncertain blocks by the saved model(s) they draw from.
  const byModel = new Map();
  for (const b of uncertain) {
    const key = (b.models || []).join(" + ") || "saved model";
    byModel.set(key, [...(byModel.get(key) || []), b.label]);
  }
  return (
    <Callout tone="info" role="status" className="rbd-band-note">
      {uncertain.length === 0 ? (
        <p>
          <b>No confidence band:</b> no block uses a saved model fitted by maximum likelihood,
          so there is no parameter uncertainty to carry through. Pick saved fitted models for
          the blocks to see one.
        </p>
      ) : (
        <p>
          <b>Shaded: {pct(band.level)} two-sided {bandWord(band)} band</b> from {formatCount(band.n_draws)} draws of
          the fitted models' parameters ({band.kind === "credible" ? "from each Bayesian update's posterior"
            : band.kind === "mixed" ? "from each fit's covariance, and each Bayesian update's posterior"
            : "from each fit's covariance"}). Blocks using the same saved
          model share each draw. The stated reliability and lives take the band's cautious side instead: a one-sided
          lower bound at {pct(band.level)} (at least this likely to survive, at least this long). The values shown are exact; each bound is read off the draws, each draw worked
          out exactly (a constant rate from its model page's own exact bounds), so it can move a little from run to run with a different seed. Carrying uncertainty:{" "}
          {[...byModel].map(([model, labels]) => `${labels.join(", ")} (${model})`).join(" · ")}.
        </p>
      )}
      {uncertain.some((b) => b.from_source) && (
        <p>
          Library models ({uncertain.filter((b) => b.from_source).map((b) => b.label).join(", ")}) have no fit: each
          draw takes their failure rate from the source's spread across plants (the record's gamma), not from a
          fit's confidence.
        </p>
      )}
      {uncertain.some((b) => b.from_counts) && (
        <p>
          One-shot blocks ({uncertain.filter((b) => b.from_counts).map((b) => b.label).join(", ")}) draw their chance per
          demand from their test counts: each alone gets exactly its fit's one-sided (Clopper-Pearson) bound.
        </p>
      )}
      {fixed.length > 0 && (
        <p>
          Treated as fixed: {fixed.map((b) => `${b.label} — ${b.reason}`).join(" · ")}.
        </p>
      )}
    </Callout>
  );
}

// Intervals at several targets from the same draws (#325): B-lives (B1, B10,
// B50 by default) and the reliability at chosen times, each with its point
// value; editable when ``onChange`` is given ({b_lives, times}).
const listText = (xs) => (xs || []).map((v) => roundSig(v, 6)).join(", ");
const parseList = (text) => text.split(/[\s,;]+/).filter(Boolean).map(Number);

export function BandTargets({ band, unit, onChange }) {
  const targets = band?.targets;
  const [bText, setBText] = useState(() => listText((targets?.b_lives || []).map((r) => r.fraction * 100)) || "1, 10, 50");
  const [tText, setTText] = useState(() => listText((targets?.reliability || []).map((r) => r.t)));
  if (!band || !(band.uncertain || []).length) return null;
  const b = parseList(bText);
  const ts = parseList(tText);
  const ok = b.length <= 8 && ts.length <= 8 && b.every((v) => v > 0 && v < 100) && ts.every((v) => v > 0);
  const u = unit ? ` ${unit.toLowerCase()}` : "";
  const rows = [
    ...(targets?.b_lives || []).map((r) => ({
      key: `b${r.fraction}`, label: `B${formatNumber(r.fraction * 100)} life`,
      value: r.value == null ? "—" : `${formatNumber(r.value)}${u}`,
      // A life: its one-sided lower bound (the app's rule), not a two-sided interval.
      iv: lifeBoundText(r, band.level, unit) || "—",
    })),
    ...(targets?.reliability || []).map((r) => ({
      key: `t${r.t}`, label: `R(${formatNumber(r.t)}${u})`,
      value: r.value == null ? "—" : formatPercentDecimals(r.value, { decimals: 2 }),
      // A reliability: its one-sided lower bound by the rule; a result from before it, its two-sided interval.
      iv: reliabilityBoundText(r.bound, band.level) || reliabilityIntervalText(r.lower, r.upper, band.level) || "—",
    })),
  ];
  return (
    <ResultDetails summary="B-lives and reliability with intervals">
      {rows.length > 0 && (
        <ScrollCue className="rbd-avail-imp-scroll">
          <table className="table table-numbers">
            <thead><tr><th>Target</th><th>Best estimate</th><th>{pct(band.level)} lower bound <ColumnTip about={pct(band.level)}>B-lives: at least this long. Reliability: at least this likely to survive. Both one-sided.</ColumnTip></th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}><td>{r.label}</td><td>{r.value}</td><td>{r.iv}</td></tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      )}
      {onChange && (
        <div className="param-fields rbd-band-target-inputs">
          <Field label="B-lives (% failed)" size="compact">
            <TextInput type="text" value={bText} onChange={(e) => setBText(e.target.value)} placeholder="1, 10, 50" />
          </Field>
          <Field label="Reliability at times" help={`${unit || "time"} · up to 8`} size="compact">
            <TextInput type="text" value={tText} onChange={(e) => setTText(e.target.value)} placeholder="e.g. 500, 1000" />
          </Field>
          <button type="button" className="secondary" disabled={!ok} style={{ alignSelf: "flex-start", marginTop: 22 }}
                  onClick={() => onChange({ b_lives: b, times: ts })}>
            Update
          </button>
        </div>
      )}
      <p className="text-muted m-0">
        Every bound and interval comes from the same {formatCount(band.n_draws)} draws of the fitted models, in
        one run. B-lives and reliabilities get a {pct(band.level)} one-sided lower bound.
      </p>
    </ResultDetails>
  );
}
