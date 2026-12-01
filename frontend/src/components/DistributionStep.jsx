import { useEffect, useState } from "react";
import Select from "./Select.jsx";
import RefLink from "./RefLink.jsx";
import { CRITERION_CHOICES, CRITERION_HELP, FRAILTY_FAMILIES, MORE_DESCRIPTIONS, familyApplies,
  pickerGroups } from "../moreModels.js";
import { Checkbox } from "./ui/Controls.jsx";
import { paramLabel } from "../paramLabels.js";
// Short blurbs shown under the dropdown for context (keyed by distribution id).
const DESCRIPTIONS = {
  best: "Fits every distribution and keeps the winner on the score you choose (AIC unless changed) — let the data decide.",
  best_discrete: "Fits every count model (Poisson, Geometric, Negative Binomial, Discrete Weibull, Beta-Geometric, the discretised ones) and keeps the winner on the score you choose.",
  weibull: "Two-parameter (scale η, shape β). The most common non-repairable model.",
  exponential: "Single rate parameter; constant hazard.",
  normal: "Gaussian location–scale model.",
  lognormal: "Normal on the log scale; right-skewed lifetimes.",
  gamma: "Flexible shape–scale lifetime model.",
  loglogistic: "Log-scale logistic; heavier tail than lognormal.",
  expo_weibull: "Three-parameter Weibull generalisation (extra shape μ).",
  gumbel: "Extreme-value (minimum) location–scale model.",
  gumbel_lev: "Largest-extreme-value location–scale model — for maxima.",
  logistic: "Location–scale model with slightly heavy tails.",
  rayleigh: "Single-scale model; linearly rising hazard (Weibull with β = 2).",
  discrete_weibull: "Whole-count analogue of the Weibull — cycles or shocks to failure.",
  geometric: "Discrete constant-hazard (memoryless) model — the discrete Exponential.",
  beta_geometric: "Geometric with unit-to-unit heterogeneity in the failure probability.",
  negative_binomial: "Discrete counts to failure; more dispersed than the Geometric.",
  poisson: "Counts of events in a fixed exposure — the classic count model.",
  weibull_ph: "Weibull baseline with proportional-hazards covariate effects.",
  exponential_ph: "Exponential baseline proportional-hazards model.",
  lognormal_ph: "Lognormal baseline proportional-hazards model.",
  normal_ph: "Normal baseline proportional-hazards model.",
  gamma_ph: "Gamma baseline proportional-hazards model.",
  logistic_ph: "Logistic baseline proportional-hazards model.",
  gumbel_ph: "Gumbel baseline proportional-hazards model.",
  loglogistic_ph: "Log-logistic baseline proportional-hazards model: hazard rises then falls.",
  cox_ph: "Semi-parametric Cox model — covariate effects, no baseline shape.",
  weibull_aft: "Weibull baseline; covariates scale time to failure (accelerated life).",
  exponential_aft: "Exponential baseline accelerated-failure-time model.",
  lognormal_aft: "Lognormal baseline accelerated-failure-time model.",
  normal_aft: "Normal baseline accelerated-failure-time model.",
  gamma_aft: "Gamma baseline accelerated-failure-time model.",
  logistic_aft: "Logistic baseline accelerated-failure-time model.",
  gumbel_aft: "Gumbel baseline accelerated-failure-time model.",
  loglogistic_aft: "Log-logistic baseline; covariates scale time to failure. Hazard rises then falls.",
  weibull_po: "Weibull baseline; covariates scale the odds of failure (proportional odds).",
  exponential_po: "Exponential baseline proportional-odds model.",
  lognormal_po: "Lognormal baseline proportional-odds model.",
  normal_po: "Normal baseline proportional-odds model.",
  gamma_po: "Gamma baseline proportional-odds model.",
  logistic_po: "Logistic baseline proportional-odds model.",
  gumbel_po: "Gumbel baseline proportional-odds model.",
  loglogistic_po: "Log-logistic baseline proportional-odds model (the same model as log-logistic AFT).",
  weibull_ah: "Weibull baseline; covariates add to the hazard (additive hazards, Aalen).",
  exponential_ah: "Exponential baseline additive-hazards model.",
  lognormal_ah: "Lognormal baseline additive-hazards model.",
  normal_ah: "Normal baseline additive-hazards model.",
  gamma_ah: "Gamma baseline additive-hazards model.",
  logistic_ah: "Logistic baseline additive-hazards model.",
  gumbel_ah: "Gumbel baseline additive-hazards model.",
  loglogistic_ah: "Log-logistic baseline additive-hazards model.",
  kaplan_meier: "Non-parametric survival estimate — no distribution assumed.",
  weibull_two_clock: "Wears by two measures of use (hours and starts, cycles or landings): learns what one unit of the second is worth on the first, then gives the life at any rate.",
  lognormal_two_clock: "A lognormal life on the first clock plus what the second clock is worth on it.",
  exponential_two_clock: "A constant failure rate on the first clock plus what the second clock is worth on it.",
  nelson_aalen: "Non-parametric survival via cumulative hazard.",
  fleming_harrington: "Non-parametric, tie-corrected cumulative hazard.",
  turnbull: "Non-parametric estimate that handles left/interval censoring.",
};

const OPTION_HELP = {
  offset: "Adds a failure-free period γ: no failures can occur before it (3-parameter fit).",
  lfp: "Limited failure population: only a fraction p of units can ever fail (defective subpopulation).",
  zi: "Zero-inflated: a fraction f₀ is failed at t = 0 (dead on arrival).",
  mixture: "Fit two or more copies of this distribution at once — for data holding "
    + "several failure modes, which curves on the probability plot because no single "
    + "distribution can follow it.",
  include_mixtures: "Two-component Weibull and LogNormal mixtures join the ranking. The single "
    + "distributions keep their usual AIC ranking; BIC, which charges a mixture properly for its extra "
    + "parameters, decides only whether the best mixture beats the best single distribution.",
};

// Distribution picker plus advanced fit options (offset / LFP / zero
// inflation / fixed parameters). ``options`` come from the backend
// ([{ id, name, params, offsetable }]); ``fitOpts``/``onFitOpts`` hold
// { offset, zi, lfp, fixed } for plain distributions. A shared-frailty model
// (#179) asks for its Group by column: ``columns`` to choose from (less
// ``usedColumns``), ``group`` / ``onGroup``.
export default function DistributionStep({ options, value, onChange, fitOpts, onFitOpts,
                                          fitMethods = [], mppChoices = null, mapping = {}, columns = [], usedColumns = null,
                                          group = "", onGroup = null }) {
  const [open, setOpen] = useState(false);
  const selected = options.find((d) => d.id === value);
  // Advanced fit options (offset/LFP/ZI/fixed) apply to continuous parametric
  // distributions only — not to discrete, non-parametric or regression models.
  const isMixture = !!selected?.mixture;
  // For a mixture these aren't optional adjustments — they're the model's own
  // settings, so don't hide them behind a collapsed section.
  useEffect(() => {
    if (isMixture) setOpen(true);
  }, [isMixture]);
  // Advanced options carry the mixture's own settings, so the section is shown
  // for a mixture too — with the adjustments that can't apply disabled.
  const isPlain =
    selected && !selected.covariates && !selected.nonparametric && !selected.discrete && !selected.flexible;
  const blurb = DESCRIPTIONS[value] || MORE_DESCRIPTIONS[value];
  const opts = fitOpts || {};

  const how = opts.how || "MLE";
  const mixturesOn = value === "best" && Boolean(opts.include_mixtures);

  // Why a fit method is unavailable — distribution first, then the data, then
  // the other options. Every rule is SurPyval's; the server enforces them too,
  // this just stops you picking a combination that can only fail.
  const methodBlockers = {};
  const allowed = selected?.methods;
  for (const m of fitMethods) {
    if (allowed && !allowed.includes(m.id))
      methodBlockers[m.id] = `${selected.name} can't be fitted by ${m.id}.`;
  }
  if (mapping?.c) methodBlockers.MOM = "Method of moments doesn't support censored data.";
  if (mapping?.tl || mapping?.tr) {
    methodBlockers.MOM = "Method of moments doesn't support truncation.";
    methodBlockers.MSE = "Mean square error doesn't support truncation.";
  }
  if (opts.lfp || opts.zi) {
    const which = [opts.lfp && "limited failure population", opts.zi && "zero-inflation"]
      .filter(Boolean).join(" and ");
    for (const m of fitMethods)
      if (m.id !== "MLE") methodBlockers[m.id] = `A model with ${which} needs maximum likelihood.`;
  }
  if (mixturesOn)
    for (const m of fitMethods)
      if (m.id !== "MLE") methodBlockers[m.id] = "Two-mode mixtures are fitted by maximum likelihood.";
  if (Object.keys(opts.fixed || {}).length)
    methodBlockers.MPP = "Probability plotting can't hold parameters fixed.";

  // …and the mirror image: which adjustments the current method/distribution rule out.
  const zilfpBlocked = how !== "MLE"
    ? `Only maximum likelihood supports this — the fit method is set to ${how}.`
    : null;
  const ziBlocked = zilfpBlocked
    || (selected && selected.zi === false
        ? `${selected.name} has no mass at zero, so it can't be zero-inflated.`
        : null);
  const fixedBlocked = how === "MPP"
    ? "Probability plotting can't hold parameters fixed."
    : null;
  // Best fit's mixtures are plain maximum-likelihood fits (#236): they can't
  // compete with an offset, LFP, zero-inflation or another fit method.
  const mixturesBlocked = value !== "best" ? null
    : opts.offset || opts.lfp || opts.zi
      ? "Turn off the offset, LFP and zero-inflation adjustments to let mixtures compete."
      : how !== "MLE"
        ? `Mixtures are fitted by maximum likelihood — the fit method is set to ${how}.`
        : null;

  const setOpt = (key, val) => onFitOpts({ ...opts, [key]: val });
  const setFixed = (name, raw) => {
    const fixed = { ...(opts.fixed || {}) };
    if (raw === "" || raw === null) delete fixed[name];
    else fixed[name] = Number(raw);
    onFitOpts({ ...opts, fixed });
  };

  const activeCount =
    (opts.how && opts.how !== "MLE" ? 1 : 0) +
    (opts.offset ? 1 : 0) + (opts.zi ? 1 : 0) + (opts.lfp ? 1 : 0) +
    Object.keys(opts.fixed || {}).length;

  // Group the picker into sections when more than one group is present. The
  // covariate path lists regression models — split into proportional-hazards
  // and accelerated-failure-time; the no-covariate path splits into Continuous /
  // Discrete / Non-parametric.
  const asOpt = (d) => ({ value: d.id, label: d.name });
  const isCovariateList = options.some((d) => d.covariates);
  // Rare and advanced models sit last, under "More models" (#179).
  const groups = pickerGroups(options, isCovariateList);
  const selectOptions =
    groups.length > 1
      ? groups.flatMap(([heading, list]) => [{ heading }, ...list.map(asOpt)])
      : options.map(asOpt);

  return (
    <div className="dist-picker">
      <div className="dist-field">
        <span className="dist-label">Model</span>
        <Select value={value} onChange={onChange} options={selectOptions} />
      </div>
      {isMixture && (
        <p className="dist-blurb">
          Several copies of one distribution fitted at once, for data holding more
          than one failure mode — the case that curves on probability paper. Pick
          the distribution and how many components under Advanced fit options.
        </p>
      )}
      {!isMixture && blurb && (
        <p className="dist-blurb">
          {value === "best" && opts.include_mixtures
            ? "Fits every distribution and two-mode Weibull and LogNormal mixtures. The best mixture wins only if its BIC beats the best single distribution’s."
            : blurb}
          <RefLink entryId={value} />
        </p>
      )}
      {selected?.frailty && onGroup && (
        <div className="dist-field">
          <span className="dist-label">Group by (site or batch)</span>
          <Select
            value={group || ""}
            onChange={onGroup}
            placeholder="Choose a column"
            options={columns.filter((c) => !usedColumns?.has(c) || c === group).map((c) => ({ value: c, label: c }))}
          />
          <span className="muted-line">
            Units in one group share a hidden risk; the fit says how much the groups differ.
          </span>
        </div>
      )}
      {familyApplies(selected) && (
        <div className="dist-field">
          <span className="dist-label">Frailty distribution</span>
          <Select
            value={opts.frailty_family || "gamma"}
            onChange={(v) => setOpt("frailty_family", v === "gamma" ? "" : v)}
            options={FRAILTY_FAMILIES}
          />
          <span className="muted-line">
            How the hidden group risk varies. Log-normal lets a few very frail groups stand out without
            dragging the rest.
          </span>
        </div>
      )}
      {(value === "best" || value === "best_discrete") && (
        <div className="dist-field">
          <span className="dist-label">Rank by</span>
          <Select
            value={opts.criterion || "aic"}
            onChange={(v) => setOpt("criterion", v === "aic" ? "" : v)}
            options={CRITERION_CHOICES}
          />
          <span className="muted-line">{CRITERION_HELP[opts.criterion || "aic"]}</span>
        </div>
      )}
      {value === "best" && (
        <Checkbox
          className="fitopts-row fitopts-mixtures"
          title={mixturesBlocked || OPTION_HELP.include_mixtures}
          checked={!!opts.include_mixtures}
          disabled={!!mixturesBlocked && !opts.include_mixtures}
          onChange={(e) => setOpt("include_mixtures", e.target.checked)}
          label={<span>
            <b>Consider two-mode mixtures</b> — for data holding two failure modes
            (an S-bend on the probability plot). Slower. A mixture wins only if it
            beats the best single distribution on BIC, so it has to earn its extra
            parameters; the single distributions keep their usual ranking.
            {mixturesBlocked && <span className="muted-line"> {mixturesBlocked}</span>}
          </span>}
        />
      )}

      {isPlain && (
        <div className="fitopts">
          <button type="button" className="fitopts-toggle" onClick={() => setOpen((o) => !o)}>
            {open ? "▾" : "▸"} Advanced fit options{activeCount > 0 ? ` (${activeCount} active)` : ""}
          </button>
          {open && (
            <div className="fitopts-body">
              {isMixture && (
                <div className="fitopts-mixture">
                  <div className="dist-field" style={{ width: 220 }}>
                    <span className="dist-label">Distribution to mix</span>
                    <Select
                      value={opts.mixture_distribution || "weibull"}
                      onChange={(v) => setOpt("mixture_distribution", v)}
                      options={(selected.mixture_distributions || []).map((d) => ({
                        value: d.id, label: d.name,
                      }))}
                    />
                  </div>
                  <div className="dist-field" style={{ width: 150 }}>
                    <span className="dist-label">Components</span>
                    <Select
                      value={String(opts.mixture || 2)}
                      onChange={(v) => setOpt("mixture", Number(v))}
                      options={[2, 3, 4].map((m) => ({ value: String(m), label: String(m) }))}
                    />
                  </div>
                  <p className="muted-line" style={{ margin: "0.4rem 0 0", width: "100%" }}>
                    More components always fit better, so compare the AIC against a
                    single fit and keep the simplest that clearly wins. A mixture's
                    parameters carry no intervals.
                  </p>
                </div>
              )}
              {!isMixture && fitMethods.length > 0 && (
                <div className="fitopts-method">
                  <div className="dist-field" style={{ width: 280 }}>
                    <span className="dist-label">Fit method</span>
                    <Select
                      value={how}
                      onChange={(v) => setOpt("how", v === "MLE" ? "" : v)}
                      options={fitMethods.map((m) => ({
                        value: m.id,
                        label: m.name,
                        disabled: !!methodBlockers[m.id],
                        hint: methodBlockers[m.id] || m.hint,
                      }))}
                    />
                  </div>
                  <p className="muted-line" style={{ margin: "0.3rem 0 0" }}>
                    {methodBlockers[how]
                      || fitMethods.find((m) => m.id === how)?.hint}
                  </p>
                  {/* A probability-plot fit: which plotting positions, and which way the line is regressed. */}
                  {how === "MPP" && value !== "best" && mppChoices?.positions?.length > 0 && (
                    <div className="fitopts-mpp">
                      <div className="dist-field" style={{ width: 280 }}>
                        <span className="dist-label">Plotting position</span>
                        <Select
                          ariaLabel="Plotting position"
                          value={opts.heuristic || mppChoices.positions[0].id}
                          onChange={(v) => setOpt("heuristic", v === mppChoices.positions[0].id ? "" : v)}
                          options={mppChoices.positions.map((m) => ({ value: m.id, label: m.name, hint: m.hint }))}
                        />
                      </div>
                      <div className="dist-field" style={{ width: 280 }}>
                        <span className="dist-label">Regression</span>
                        <Select
                          ariaLabel="Regression direction"
                          value={opts.rr || mppChoices.directions[0].id}
                          onChange={(v) => setOpt("rr", v === mppChoices.directions[0].id ? "" : v)}
                          options={mppChoices.directions.map((m) => ({ value: m.id, label: m.name, hint: m.hint }))}
                        />
                      </div>
                      <p className="muted-line" style={{ margin: "0.3rem 0 0", width: "100%" }}>
                        {mppChoices.directions.find((m) => m.id === (opts.rr || mppChoices.directions[0].id))?.hint}
                      </p>
                    </div>
                  )}
                </div>
              )}
              <span className="dist-label">Model adjustments (optional)</span>
              {(selected.offsetable || isMixture) && (
                <Checkbox
                  className="fitopts-row"
                  title={OPTION_HELP.offset}
                  checked={!!opts.offset}
                  disabled={isMixture || mixturesOn}
                  onChange={(e) => setOpt("offset", e.target.checked)}
                  label={<span><b>Offset (3-parameter)</b> — failure-free period γ</span>}
                />
              )}
              <Checkbox
                className="fitopts-row"
                title={zilfpBlocked || OPTION_HELP.lfp}
                checked={!!opts.lfp}
                disabled={isMixture || mixturesOn || Boolean(zilfpBlocked)}
                onChange={(e) => setOpt("lfp", e.target.checked)}
                label={<span><b>Limited failure population</b> — a fraction p never fails</span>}
              />
              <Checkbox
                className="fitopts-row"
                title={ziBlocked || OPTION_HELP.zi}
                checked={!!opts.zi}
                disabled={isMixture || mixturesOn || Boolean(ziBlocked)}
                onChange={(e) => setOpt("zi", e.target.checked)}
                label={<span><b>Zero-inflated</b> — a fraction f₀ failed at t = 0</span>}
              />

              {!isMixture && (selected.params || []).length > 0 && (
                <div className="fitopts-fixed">
                  <span className="dist-label" title={fixedBlocked || undefined}>
                    Fix parameters (optional)
                  </span>
                  <div className="fitopts-fixed-row">
                    {selected.params.map((p) => (
                      <label key={p} className="login-field" style={{ width: 120 }}>
                        <span>{paramLabel(selected.id, p)}</span>
                        <input
                          type="number"
                          step="any"
                          placeholder="free"
                          value={opts.fixed?.[p] ?? ""}
                          disabled={!!fixedBlocked}
                          title={fixedBlocked || undefined}
                          onChange={(e) => setFixed(p, e.target.value)}
                        />
                      </label>
                    ))}
                  </div>
                  <p className="muted-line" style={{ margin: "0.3rem 0 0" }}>
                    A fixed parameter is held at the given value while the rest
                    are estimated — e.g. fix β = 2 for a known wear-out slope.
                  </p>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
