// Test planning › Accelerated test: which stresses to test at, how many units
// at each, and how many failures to expect, to estimate the B-life at the use
// stress as precisely as the test allows. ``modelId`` (from an ALT model's
// "Plan the next test") starts it from that model's fit.
import { RunButton } from "./ToolPage.jsx";
import { useEffect, useState } from "react";
import Plot from "./Plot.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { Assumptions, Choice, Field, PlanAnswer, PlanAnswerFor, SimulationCheck, usePlan } from "./TestPlanShared.jsx";
import { getAltModel } from "../api.js";
import { formatNumber, formatPercent, formatWithUnit, roundSig } from "../format.js";
import { ACCENT, COLORWAY } from "../plotTheme.js";
import { PLAN_DISTRIBUTIONS, PLAN_LIFE_MODELS, activationEnergy, altPrefill, arrheniusA, num } from "../testPlanning.js";
import { samePlan } from "../savedPlans.js";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { unitInText } from "./unitText.js";
import { levelPct } from "../levels.js";
import Callout from "./ui/Callout.jsx";

const MODEL_OPTIONS = Object.fromEntries(Object.entries(PLAN_LIFE_MODELS).map(([k, v]) => [k, v.label]));
const MODEL_HINT = {
  arrhenius: "Life = b·exp(a / T) with a = Ea / k (k = 8.617×10⁻⁵ eV/K), T in kelvin (type temperatures in °C if you prefer: they're converted).",
  eyring: "A thermal model from reaction-rate theory, an alternative to Arrhenius. T in kelvin (or type °C).",
  inverse_power: "Life = 1 / (a·Vⁿ).",
};
// The thermal models read kelvin; their temperatures can be typed in K or °C.
const THERMAL = new Set(["arrhenius", "eyring"]);
const TEMP_UNITS = { K: "K", "°C": "°C" };
const isCelsius = (u) => ["°c", "c", "degc", "celsius"].includes(String(u || "").trim().toLowerCase());
// A temperature moved between K and °C, as the field shows it.
const moveTemp = (v, toC) => {
  const t = Number(v);
  if (String(v).trim() === "" || !Number.isFinite(t)) return v;
  return String(roundSig(toC ? t - 273.15 : t + 273.15, 8));
};
// "40 °C is 313.15 K, as the model reads it", for a use stress typed in °C.
export function kelvinNote(useStress, stressUnit) {
  const t = Number(useStress);
  if (!isCelsius(stressUnit) || String(useStress).trim() === "" || !Number.isFinite(t)) return null;
  return `${t} °C is ${formatNumber(t + 273.15, { sig: 8 })} K, as the model reads it.`;
}
// A worked example: a part lasting about 6,500 hours (B10) at 50 °C, tested
// up to 120 °C.
const EXAMPLE = {
  distribution: "weibull",
  lifeModel: "arrhenius",
  params: { a: "6694", b: "0.00002" },
  shape: "2",
  useStress: "323",
  highStress: "393",
  unit: "hours",
  stressUnit: "K",
};

// A carried use stress as the field shows it: 313.15, not 313.15000000000003.
const planningUse = (v) => String(roundSig(Number(v), 8));

const list = (s) => String(s || "").split(/[,\s]+/).filter(Boolean).map(Number);

function AllocationChart({ result }) {
  const rows = result.rows;
  const su = result.stress_unit ? ` ${result.stress_unit}` : "";
  const x = rows.map((r) => `${formatNumber(r.stress, { sig: 4 })}${su}`);
  return (
    <Plot
      data={[
        { type: "bar", name: "Units", x, y: rows.map((r) => Math.round(r.units)), marker: { color: ACCENT },
          hovertemplate: "%{x}: %{y} units<extra></extra>" },
        { type: "bar", name: "Expected failures", x, y: rows.map((r) => r.expected_failures),
          marker: { color: COLORWAY[1] }, hovertemplate: "%{x}: %{y:.1f} failures expected<extra></extra>" },
      ]}
      layout={{ height: 320, barmode: "group", showlegend: true, xaxis: { title: { text: "Test stress" }, type: "category" },
        yaxis: { title: { text: "Count" }, rangemode: "tozero" } }}
      download="Accelerated test plan"
    />
  );
}

// ``useStress``: the use stress entered on the model's page (its units), carried over.
export default function AcceleratedTestPlan({ modelId = null, useStress: carriedUse = null }) {
  const [mode, setMode] = useState("plan");
  const [distribution, setDistribution] = useState(EXAMPLE.distribution);
  const [lifeModel, setLifeModel] = useState(EXAMPLE.lifeModel);
  const [params, setParams] = useState(EXAMPLE.params);
  // Arrhenius's activation energy as typed; a (= Ea / k) is what's sent. Follows a when a is set from elsewhere
  // (the example, or an ALT model's fit).
  const [eaText, setEaText] = useState(() => activationEnergy(EXAMPLE.params.a));
  useEffect(() => {
    if (activationEnergy(arrheniusA(eaText)) !== activationEnergy(params.a)) setEaText(activationEnergy(params.a));
  }, [params.a]); // eslint-disable-line react-hooks/exhaustive-deps
  const [shape, setShape] = useState(EXAMPLE.shape);
  const [useStress, setUseStress] = useState(EXAMPLE.useStress);
  const [highStress, setHighStress] = useState(EXAMPLE.highStress);
  const [units, setUnits] = useState("40");
  const [censorTime, setCensorTime] = useState("1000");
  const [levels, setLevels] = useState("2");
  const [stresses, setStresses] = useState("353, 373, 393");
  const [unitsAt, setUnitsAt] = useState("20, 10, 10");
  const [bLife, setBLife] = useState("10");
  const [confidence, setConfidence] = useState("90");
  const [unit, setUnit] = useState(EXAMPLE.unit);
  const [stressUnit, setStressUnit] = useState(EXAMPLE.stressUnit);
  const [from, setFrom] = useState(null);
  const [fromError, setFromError] = useState(null);
  const { result, inputs, error, loading, run } = usePlan("accelerated");

  // Start from a saved ALT model's fit.
  useEffect(() => {
    if (!modelId) return undefined;
    let live = true;
    getAltModel(modelId)
      .then((m) => {
        if (!live) return;
        const p = altPrefill(m.results);
        if (!p) {
          setFromError(`“${m.name}” can't be planned from here: plans take one stress, a Weibull or lognormal, and the Arrhenius, Eyring or inverse power law model.`);
          return;
        }
        setDistribution(p.distribution);
        setLifeModel(p.lifeModel);
        setParams(p.params);
        setShape(p.shape);
        if (p.highStress) setHighStress(p.highStress);
        setUseStress(carriedUse != null && Number.isFinite(Number(carriedUse)) ? planningUse(carriedUse) : "");
        if (p.stresses) setStresses(p.stresses);
        if (p.unitsAt) setUnitsAt(p.unitsAt);
        setUnit(p.unit);
        setStressUnit(p.stressUnit);
        setFrom(m.name);
      })
      .catch((e) => live && setFromError(e.message));
    return () => { live = false; };
  }, [modelId]); // eslint-disable-line react-hooks/exhaustive-deps

  const names = PLAN_LIFE_MODELS[lifeModel].params;
  const thermal = THERMAL.has(lifeModel);
  // K ↔ °C: the temperatures already typed move with the unit, so they keep meaning the same.
  const pickTempUnit = (next) => {
    const toC = isCelsius(next);
    if (toC !== isCelsius(stressUnit)) {
      setUseStress((v) => moveTemp(v, toC));
      setHighStress((v) => moveTemp(v, toC));
      setStresses((v) => String(v).split(/,\s*/).map((x) => moveTemp(x, toC)).join(", "));
    }
    setStressUnit(next);
  };
  const pcts = readPercents("acceleratedTest", { confidence, bLife });
  const request = () => {
    const body = {
      mode,
      distribution,
      life_model: lifeModel,
      life_params: names.map((name) => ({ name, value: num(params[name]) })),
      shape: num(shape),
      use_stress: num(useStress),
      censor_time: num(censorTime),
      b_life: num(bLife),
      confidence: pcts.fractions.confidence,
      unit: unit.trim() || null,
      stress_unit: thermal ? (isCelsius(stressUnit) ? "°C" : "K") : (stressUnit.trim() || null),
    };
    if (mode === "plan") Object.assign(body, { high_stress: num(highStress), units: num(units), levels: num(levels) });
    else Object.assign(body, { stresses: list(stresses), units_at: list(unitsAt) });
    return body;
  };

  const u = result?.unit ? unitInText(result.unit) : "";
  const su = result?.stress_unit ? ` ${result.stress_unit}` : "";
  const stats = result && [
    { label: "Lowest stress", value: `${formatNumber(result.rows[0].stress, { sig: 4 })}${su}` },
    { label: "Units", value: formatNumber(Math.round(result.rows.reduce((t, r) => t + r.units, 0)), { sig: 7 }) },
    { label: "Expected failures", value: formatNumber(result.total_expected_failures) },
    { label: `Within a factor of (${levelPct(result.confidence)} two-sided)`, value: formatNumber(result.precision) },
  ];
  const alt = result?.alternatives?.[0];
  // The answer on screen came from the other mode's form.
  const otherMode = !!(result && inputs && inputs.mode !== mode);
  const stale = !!result && !samePlan(request(), inputs);

  return (
    <div className="strategy-tool">
      <p className="tp-explain text-muted">
        An accelerated test runs units hotter (or at a higher voltage or load) so they fail sooner, then reads the
        life at normal use off the life-stress model. Testing at the highest safe stress gives failures quickly, but
        the further it is from use, the further the answer is extrapolated. The plan picks the lowest stress and
        splits the units to estimate the B-life at use as precisely as the test allows.
      </p>
      {from && <p className="text-muted">Starting from the fit of <b>{from}</b>: give the use stress.</p>}
      {fromError && <Callout tone="warning">{fromError}</Callout>}
      <div className="strategy-form">
        <div className="demo-toggles stack gap-4">
          <SegmentedControl
            label="Plan"
            showLabel
            value={mode}
            onChange={setMode}
            options={[
              { value: "plan", label: "Find the best test" },
              { value: "check", label: "Check a test of my own" },
            ]}
          />
        </div>
        <div className="strategy-costs">
          <Choice label="Life-stress model" value={lifeModel} onChange={setLifeModel} options={MODEL_OPTIONS} />
          {/* Arrhenius takes the activation energy in eV, as engineers quote it; a = Ea / k is worked from it. */}
          {lifeModel === "arrhenius" && (
            <Field
              label="Activation energy Ea (eV)"
              value={eaText}
              onChange={(v) => { setEaText(v); setParams((prev) => ({ ...prev, a: arrheniusA(v) || v })); }}
              min="0"
            />
          )}
          {names.filter((name) => !(lifeModel === "arrhenius" && name === "a")).map((name) => (
            <Field
              key={name}
              label={`Planning value of ${name}`}
              value={params[name] ?? ""}
              onChange={(v) => setParams((prev) => ({ ...prev, [name]: v }))}
            />
          ))}
          <Choice label="Life distribution" value={distribution} onChange={setDistribution} options={PLAN_DISTRIBUTIONS} />
          <Field label={distribution === "weibull" ? "Shape β" : "σ (log-scale spread)"} value={shape} onChange={setShape} min="0" />
        </div>
        <p className="text-muted">{MODEL_HINT[lifeModel]} Planning values are your best guess before the test: a similar part&apos;s accelerated life fit gives them.</p>
        {thermal && kelvinNote(useStress, stressUnit) && <p className="text-muted">{kelvinNote(useStress, stressUnit)}</p>}
        <div className="strategy-costs">
          <Field label="Use stress" value={useStress} onChange={setUseStress} />
          {mode === "plan" ? (
            <>
              <Field label="Highest test stress" value={highStress} onChange={setHighStress} />
              <Field label="Units" value={units} onChange={setUnits} min="2" step="1" />
              <Choice label="Stress levels" value={levels} onChange={setLevels}
                options={{ 2: "2 (most precise)", 3: "3 (compromise)", 4: "4 (compromise)" }} />
            </>
          ) : (
            <>
              <Field label="Test stresses (comma-separated)" type="text" value={stresses} onChange={setStresses} />
              <Field label="Units at each" type="text" value={unitsAt} onChange={setUnitsAt} />
            </>
          )}
          <Field label="Test length" value={censorTime} onChange={setCensorTime} min="0" />
          {thermal ? (
            <Choice label="Temperature in" value={isCelsius(stressUnit) ? "°C" : "K"} onChange={pickTempUnit} options={TEMP_UNITS} />
          ) : (
            <Field label="Stress unit" type="text" value={stressUnit} onChange={setStressUnit} placeholder="e.g. kV" />
          )}
          <Field label="Time unit" type="text" value={unit} onChange={setUnit} placeholder="e.g. hours" />
          <PercentField label="B-life (% failed)" value={bLife} onChange={setBLife} check={pcts.checks.bLife} />
          <PercentField label="Confidence" value={confidence} onChange={setConfidence} check={pcts.checks.confidence}
                        hint="Two-sided: of the interval around the estimate" />
        </div>
        <RunButton onClick={() => run(request())} busy={loading} stale={stale} disabled={!pcts.ready} />
      </div>

      {error && <Callout tone="danger">{error}</Callout>}
      {/* The answer belongs to the form it was worked out from: after a switch
          between finding a test and checking one, Calculate again. */}
      {result && otherMode && (
        <p className="text-muted" role="status">
          The last answer was for {inputs?.mode === "check" ? "checking your own test" : "the best test"}:
          press Calculate to {mode === "check" ? "check this test" : "find the best test"}.
        </p>
      )}
      {result && !otherMode && (
        <PlanAnswerFor stale={stale}>
          <PlanAnswer kind="accelerated" inputs={inputs}
            result={result}
            stats={stats}
            tone={result.warnings?.length ? "caveat" : "neutral"}
            note={result.warnings?.join(" ") || (alt && `With ${alt.levels} stress levels instead, the estimate would be within a factor of ${formatNumber(alt.precision)}${alt.levels > 2 ? ", and the middle level can show whether the model holds" : ""}.`)}
          />
          <AllocationChart result={result} />
          <div className="demo-table-wrap mt-4">
            <table className="table table-numbers">
              <thead>
                <tr><th>Stress</th><th>Units</th><th>Share</th><th>Expected failures</th><th>Acceleration factor (vs use)</th></tr>
              </thead>
              <tbody>
                {result.rows.map((r) => (
                  <tr key={r.stress}>
                    <td>{formatNumber(r.stress, { sig: 4 })}{su}</td>
                    <td>{formatNumber(Math.round(r.units), { sig: 7 })}</td>
                    <td>{formatPercent(r.share)}</td>
                    <td>{formatNumber(r.expected_failures)}</td>
                    <td>{r.acceleration_factor == null ? "—" : `${formatNumber(r.acceleration_factor, { sig: 4 })}×`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <SimulationCheck kind="accelerated" inputs={inputs} />
          <Assumptions
            items={result.assumptions}
            rows={[
              { label: `Planned ${result.label} at use`, value: formatWithUnit(result.estimate, u) },
              { label: "Interval", value: `${formatWithUnit(result.interval[0], u)} to ${formatWithUnit(result.interval[1], u)}` },
            ]}
          />
        </PlanAnswerFor>
      )}
    </div>
  );
}
