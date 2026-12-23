// Test planning › Reliability growth: how long a test, analyse and fix programme takes to reach an MTBF, from its
// first phase and its growth rate (MIL-HDBK-189's planning curve, growthPlan.js), worked out as it is typed. Saved,
// it is a repairable model from parameters, so the test's own failures go beside it on Plan ahead.
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { createRecurrentFromParams } from "../api.js";
import { growthPlanCurve, growthPlanMissing, growthPlanParams, mtbfAt } from "../growthPlan.js";
import { TARGET_ASKS, targetStats } from "../mtbfTarget.js";
import { formatNumber, formatWithUnit, roundSig } from "../format.js";
import { unitInText } from "./unitText.js";
import { Field } from "./TestPlanShared.jsx";
import MtbfPlot from "./MtbfPlot.jsx";
import ResultSummary from "./ui/ResultSummary.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { ErrorNotice } from "./StorageCap.jsx";

const above0 = (v) => String(v).trim() !== "" && Number(v) > 0;

export default function GrowthTestPlan() {
  const navigate = useNavigate();
  const [hours, setHours] = useState("200");
  const [mtbf, setMtbf] = useState("120");
  const [rate, setRate] = useState("0.35");
  const [target, setTarget] = useState("500");
  const [total, setTotal] = useState("");
  const [unit, setUnit] = useState("hours");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const plan = growthPlanParams({ hours, mtbf, rate });
  const missing = [...growthPlanMissing({ hours, mtbf, rate }), !above0(target) && "a target MTBF"].filter(Boolean);
  const res = growthPlanCurve(plan, { target, total });
  const ut = unitInText(unit.trim());
  const at = res?.reach?.at;
  const [reaches, ended] = targetStats(res, unit);
  const stats = res && at != null && [
    { ...reaches, hint: "test time in all, from the start" },
    { label: "After the first phase", value: formatWithUnit(Math.max(0, at - Number(hours)), ut), hint: `the first phase is ${formatWithUnit(Number(hours), ut)}` },
    { label: "MTBF at the end of the first phase", value: formatWithUnit(mtbfAt(plan, Number(hours)), ut),
      hint: `${formatWithUnit(Number(mtbf), ut)} on average over it` },
    res.end != null && ended,
  ];

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const horizon = res.end ?? roundSig(at, 3);
      const model = await createRecurrentFromParams(name.trim(), "crow_amsaa", { ...plan, horizon, unit: unit.trim() });
      navigate(`/models/recurrent/${model.id}?tab=reach&${TARGET_ASKS.target}=${encodeURIComponent(target)}`);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };

  return (
    <div className="strategy-tool">
      <p className="tp-explain text-muted">
        In a growth test each failure is found and fixed, so the MTBF rises as the test goes on. Give the first phase's
        test time, the average MTBF you expect over it and the growth rate: the slope of the MTBF
        so far against the test time, both on log scales (0 is no growth). For firings, launches or starts that work or don't,{" "}
        <Link to="/models/recurrent/new?start=trials">fit each version's trials</Link> instead.
      </p>
      <div className="strategy-form">
        <div className="strategy-costs">
          <Field label="First phase, test time" value={hours} onChange={setHours} min="0" />
          <Field label="Average MTBF in it" value={mtbf} onChange={setMtbf} min="0" />
          <Field label="Growth rate" value={rate} onChange={setRate} min="0" max="1" />
          <Field label="Target MTBF" value={target} onChange={setTarget} min="0" />
          <Field label="Planned test time (optional)" value={total} onChange={setTotal} min="0" />
          <Field label="Unit" type="text" value={unit} onChange={setUnit} placeholder="e.g. hours" />
        </div>
        {missing.length > 0 && <InlineError as="p" warning>Needs {missing.join(", ")}.</InlineError>}
      </div>
      {stats && (
        <div className="stack gap-4 mt-4" data-testid="plan-answer">
          <ResultSummary stats={stats} />
          <MtbfPlot res={res} unit={unit} name="Growth plan" height={360} />
          <div className="row">
            <Field label="Name to save it under" type="text" value={name} onChange={setName} placeholder="e.g. Radar growth plan" />
            <button type="button" onClick={save} disabled={busy || !name.trim()}>{busy ? "Saving…" : "Save as a model"}</button>
          </div>
          <ErrorNotice error={error} />
          <p className="text-muted sm mt-0 mb-0">
            Crow-AMSAA, shape β {formatNumber(plan.beta, { sig: 4 })}, scale α {formatNumber(plan.alpha, { sig: 4 })}. Once the test
            has run, <Link to="/models/recurrent/new">fit its failures</Link> (or its <Link to="/models/recurrent/new?start=trials">success or
            failure trials</Link>) and set them beside the saved plan under Plan ahead.
          </p>
        </div>
      )}
    </div>
  );
}
