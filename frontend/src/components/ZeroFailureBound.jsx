import { useEffect, useState } from "react";
import { zeroFailureBound } from "../api.js";
import { formatCount, formatNumber, formatPercentDecimals, formatPlain } from "../format.js";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { unitInText } from "./unitText.js";
import { perUnit } from "../lifeResults.js";
import { levelPct } from "../levels.js";
import Callout, { InlineError } from "./ui/Callout.jsx";

// No failures in the data: nothing to fit, but a lower bound on life still
// follows once the shape of the life distribution is assumed (the zero-failure
// bound, backend/zero_failure.py). Shown on the fit form's model step when the
// reading counts no failures. The assumed shape is part of the answer and is
// stated with it.
export default function ZeroFailureBound({ file, datasetId, mapping, unit }) {
  const [shape, setShape] = useState("1");
  const [confidence, setConfidence] = useState("90");
  const [mission, setMission] = useState("");
  const [state, setState] = useState(null);
  const pcts = readPercents("zeroFailure", { level: confidence });
  const level = pcts.checks.level;
  const beta = Number(shape);
  const shapeOk = shape !== "" && Number.isFinite(beta) && beta > 0 && beta <= 20;
  const missionNum = mission === "" ? null : Number(mission);
  const missionOk = missionNum == null || (Number.isFinite(missionNum) && missionNum > 0);
  const ready = shapeOk && missionOk && level.state === "ok";
  const key = JSON.stringify([shape, level.percent, mission, datasetId, file?.name, mapping]);
  useEffect(() => {
    if (!ready) return undefined;
    let live = true;
    const t = setTimeout(() => {
      setState((s) => ({ ...s, busy: true }));
      zeroFailureBound(file, mapping, {
        datasetId, shape: beta, confidence: level.percent / 100, mission: missionNum, unit: unit ? unitInText(unit) : "",
      })
        .then((data) => live && setState({ data }))
        .catch((err) => live && setState({ error: err.message }));
    }, 300);
    return () => { live = false; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ready]);
  const d = state?.data;
  const u = unit ? ` ${unitInText(unit)}` : "";
  const download = () => {
    const blob = new Blob([d.python], { type: "text/x-python" });
    const href = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = href;
    a.download = "zero_failure_bound.py";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  };
  return (
    <section className="zero-failure" aria-labelledby="zf-title">
      <h3 id="zf-title" className="zero-failure-title">No failures in this data: what you can still claim</h3>
      <p className="muted-line">
        With every unit still running there's nothing to fit a distribution to, but a lower bound on life
        follows once you state the shape of the life distribution: 1 for a constant failure rate.
      </p>
      <div className="zero-failure-fields">
        <label className="calc-t">
          <span>Assumed shape β</span>
          <input type="text" inputMode="decimal" value={shape} aria-invalid={!shapeOk || undefined}
                 onChange={(e) => setShape(e.target.value)} />
          {!shapeOk && <InlineError as="span">Enter a shape above 0 (at most 20).</InlineError>}
        </label>
        <PercentField label="Confidence" value={confidence} onChange={setConfidence} check={level} />
        <label className="calc-t">
          <span>Mission time{u ? ` (${u.trim()})` : ""}</span>
          <input type="text" inputMode="decimal" value={mission} placeholder="the longest run"
                 aria-invalid={!missionOk || undefined} onChange={(e) => setMission(e.target.value)} />
          {!missionOk && <InlineError as="span">Enter a time above 0, or leave it blank.</InlineError>}
        </label>
      </div>
      {state?.error && <Callout tone="danger">{state.error}</Callout>}
      {d && (
        <>
          <p className="zero-failure-answer">{d.answer}</p>
          <table className="table table-compact table-numbers">
            <tbody>
              <tr><td>Reliability over {formatNumber(d.mission, { sig: 4 })}{u}</td><td>at least {formatPercentDecimals(d.reliability_lower, { decimals: 2 })}</td></tr>
              <tr><td>B10 life</td><td>at least {formatNumber(d.b10_lower, { sig: 4 })}{u}</td></tr>
              <tr><td>Mean life</td><td>at least {formatNumber(d.mean_life_lower, { sig: 4 })}{u}</td></tr>
              {d.failure_rate_upper != null && (
                <tr><td>Failure rate</td><td>at most {formatPlain(d.failure_rate_upper)}{unit ? ` ${perUnit(unit)}` : ""}</td></tr>
              )}
            </tbody>
          </table>
          <p className="muted-line">
            {formatCount(d.units)} units, {formatNumber(d.total_time)}{u} on test in all. Every bound is{" "}
            {levelPct(d.confidence)} one-sided. <b>{d.assumption}</b>
          </p>
          {d.success_run && <p className="muted-line">{d.success_run}</p>}
          <button type="button" className="secondary" onClick={download}>Download as Python</button>
        </>
      )}
    </section>
  );
}
