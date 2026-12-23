import { useEffect, useMemo, useState } from "react";
import { ErrorNotice } from "./StorageCap.jsx";
import Select from "./Select.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Units from "./Units.jsx";
import { unitSettled } from "../lifeData.js";
import { whyCantCreate, enterableDistributions } from "../newModelWhy.js";
import { getDistributions, createModelFromParams } from "../api.js";
import ExponentialLifeField from "./ExponentialLifeField.jsx";
import { exponentialRate } from "../explorerModels.js";
import { NO_COUNTS, countsRate, totalTime } from "../constantRate.js";
import { unitFromWords } from "../modelPickerSource.js";
import { paramLabel } from "../paramLabels.js";
import { positiveAsk } from "../urlAsks.js";
import { InlineError } from "./ui/Callout.jsx";

import Card from "./ui/Card.jsx";
// Build a model from known parameters — no data. For handbook values, a figure
// from a report, or a fit done elsewhere. Produces reliability functions and
// life metrics (no probability plot). Rendered as a page panel; calls
// ``onCreated`` with the saved model and ``onCancel`` to back out. ``asRate``: opens on a constant failure rate;
// ``asCounts``: on one from the failures seen in a total running time, in hours.
export default function ParamsPanel({ onCreated, onCancel, onPerDemand, onFit, initialName = "", asRate = false, asCounts = false }) {
  const [dists, setDists] = useState([]);
  // Failures in a running time from a prediction's field comparison (?failures=11&hours=9100000): filled in, as a
  // constant rate.
  const [seen] = useState(() => (positiveAsk("failures") && positiveAsk("hours")
    ? { failures: positiveAsk("failures"), time: positiveAsk("hours"), stopped: false } : null));
  const [distribution, setDistribution] = useState(seen || asRate || asCounts ? "exponential" : "weibull");
  const [values, setValues] = useState({}); // { paramName: string }
  // An exponential's figure (#1010): an MTBF first (what a data sheet gives), or a failure rate.
  const [expAs, setExpAs] = useState(seen || asCounts ? "counts" : asRate ? "rate" : "mtbf");
  // ...or the failures seen in a total running time, which bound the rate exactly.
  const [counts, setCounts] = useState(seen || NO_COUNTS);
  const [extras, setExtras] = useState({}); // { gamma|p|f0: string }
  const [advanced, setAdvanced] = useState(false);
  const [name, setName] = useState(initialName);
  const [unit, setUnit] = useState(seen || asCounts ? "Hours" : "");
  // The unit a rate's own words gave ("25 per million hours"), while the unit box was empty: it follows the words
  // until a unit is picked by hand.
  const [wordsUnit, setWordsUnit] = useState("");
  const takeUnit = (text, as) => {
    if (unit && unit !== wordsUnit) return;
    const said = unitFromWords(text, as === "rate" ? "rate" : "mean") || "";
    if (said !== unit) setUnit(said);
    setWordsUnit(said);
  };
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    getDistributions()
      .then((d) => setDists(enterableDistributions(d.distributions)))
      .catch(() => setError("Couldn't load distributions."));
  }, []);

  const selected = dists.find((d) => d.id === distribution);
  const paramNames = useMemo(() => selected?.params || [], [selected]);

  // Reset entered values when the distribution changes.
  useEffect(() => { setValues({}); setExtras({}); }, [distribution]);

  const exp = distribution === "exponential" && paramNames.length === 1 && paramNames[0] === "failure_rate";
  const num = (v) => v !== "" && v !== undefined && !Number.isNaN(Number(v));
  // The parameters as saved: an exponential's MTBF as its failure rate.
  const saveValue = (p) => (!exp ? Number(values[p])
    : expAs === "counts" ? countsRate(counts, unit) : exponentialRate(expAs, values[p], unit));
  const paramsReady = paramNames.length > 0 && (exp ? Number.isFinite(saveValue("failure_rate")) : paramNames.every((p) => num(values[p])));
  // The unit is one required choice: a unit, or "No unit" ticked.
  const canSave = name.trim() && paramsReady && unitSettled(unit) && !busy;
  // Said beside Create model while it's unavailable (the unit box can sit below the fold).
  const why = busy || !paramNames.length ? null
    : whyCantCreate({
      name, unit,
      missing: exp
        // Something typed and no unit to read it in: the unit is what's missing, not the figure.
        ? (Number.isFinite(saveValue("failure_rate")) || (values.failure_rate && !unitSettled(unit)) ? [] : [{ rate: "the failure rate", counts: "the failures and the total running time" }[expAs] || "the MTBF"])
        : paramNames.filter((p) => !num(values[p])).map((p) => paramLabel(distribution, p)),
    });

  const onSave = async () => {
    setBusy(true);
    setError(null);
    try {
      const params = paramNames.map((p) => ({ name: p, value: saveValue(p) }));
      const ex = {};
      for (const k of ["gamma", "p", "f0"]) if (num(extras[k])) ex[k] = Number(extras[k]);
      const model = await createModelFromParams(name.trim(), distribution, params, {
        unit,
        extras: Object.keys(ex).length ? ex : null,
        evidence: exp && expAs === "counts"
          ? { failures: Number(counts.failures), total_time: totalTime(counts.time, unit), terminated: counts.stopped ? "failure" : "time" } : null,
      });
      onCreated(model);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <Card>
      <p className="text-muted mt-0">
        {asCounts ? <>
          The failure rate is the failures over the total time, taken as constant: 3 failures in 2,000,000 hours is
          1,500 FIT. For equipment found failed at a proof test, count the whole time between its tests. With a row for each unit,{" "}
          <button type="button" className="link" onClick={onFit}>fit to data</button> instead: it can check whether the rate is constant, and weigh the data with a rate you already have (a prior).
        </> : <>
          For known parameters: a handbook value, a figure from a report, a fit
          done elsewhere, or failures counted over a total running time. You get the reliability functions and life metrics;
          fit to data instead if you want a probability plot.
        </>}
      </p>

      <Field label="Model name">
        <TextInput autoFocus value={name} placeholder={asCounts ? "e.g. Door sensors, inspections this year" : "e.g. Bearing — MIL-HDBK value"}
                   onChange={(e) => setName(e.target.value)} />
      </Field>

      <div className="mt-3" style={{ maxWidth: 320 }}>
        <Field label="Distribution">
          <Select
            ariaLabel="Distribution"
            value={distribution}
            onChange={(v) => (v === "__perdemand" ? onPerDemand?.() : setDistribution(v))}
            options={[
              ...(onPerDemand ? [{ value: "__perdemand", label: "Per check or demand (Binomial)" }] : []),
              ...dists.map((d) => ({ value: d.id, label: d.name })),
            ]}
          />
        </Field>
      </div>

      {/* The unit before the numbers: their labels say it ("MTBF (mean flight hours between failures)"). */}
      <div className="mt-3">
        <Units value={unit} onChange={setUnit} listId="params-units" />
      </div>

      {exp ? (
        <div className="mt-3">
          <ExponentialLifeField value={values.failure_rate ?? ""} as={expAs} unit={unit} counts={counts}
                                onChange={({ value, as, counts: seen }) => {
                                  setExpAs(as); setValues({ failure_rate: value }); if (as !== "counts") takeUnit(value, as); if (seen) { setCounts(seen); setExtras({}); }
                                }} />
        </div>
      ) : (
        <div className="row" style={{ gap: "0.6rem", flexWrap: "wrap", marginTop: "0.8rem" }}>
          {paramNames.map((p) => (
            <div key={p} style={{ minWidth: 130 }}>
              <Field label={paramLabel(distribution, p, unit)}>
                <TextInput type="number" step="any" value={values[p] ?? ""}
                           onChange={(e) => setValues((v) => ({ ...v, [p]: e.target.value }))} />
              </Field>
            </div>
          ))}
        </div>
      )}

      {!(exp && expAs === "counts") && <div className="fitopts mt-3">
        <button type="button" className="plain fitopts-toggle" onClick={() => setAdvanced((a) => !a)}>
          {advanced ? "▾" : "▸"} More: a share that can fail, an offset
        </button>
        {advanced && (
          <Card size="inner" pad="sm" className="fitopts-body stack">
            <div className="row" style={{ gap: "0.6rem", flexWrap: "wrap" }}>
              {selected?.offsetable && (
                <div style={{ width: 220 }}>
                  <Field label="Offset (γ)" help="No failures before this time.">
                    <TextInput type="number" step="any" placeholder="0" value={extras.gamma ?? ""}
                               onChange={(e) => setExtras((x) => ({ ...x, gamma: e.target.value }))} />
                  </Field>
                </div>
              )}
              <div style={{ width: 220 }}>
                <Field label="Share that can ever fail (p)" help="0.2 when one unit in five has the fault; the rest never fail from it.">
                  <TextInput type="number" step="any" min="0" max="1" placeholder="1" value={extras.p ?? ""}
                             onChange={(e) => setExtras((x) => ({ ...x, p: e.target.value }))} />
                </Field>
              </div>
              <div style={{ width: 220 }}>
                <Field label="Share failed at the start (f₀)" help="0.01 when 1% are dead on arrival.">
                  <TextInput type="number" step="any" placeholder="0" value={extras.f0 ?? ""}
                             onChange={(e) => setExtras((x) => ({ ...x, f0: e.target.value }))} />
                </Field>
              </div>
            </div>
          </Card>
        )}
      </div>}

      <ErrorNotice error={error} />

      <div className="fit-flow-foot">
        {why ? <InlineError as="span" warning className="ds-next-why">{why}</InlineError> : <span />}
        <div className="row m-0">
          <button className="secondary" onClick={onCancel} disabled={busy}>Back</button>
          <button onClick={onSave} disabled={!canSave}>{busy ? "Creating…" : "Create model"}</button>
        </div>
      </div>
    </Card>
  );
}
