import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getFieldRate } from "../api.js";
import { countsProblem, totalTime } from "../constantRate.js";
import { againstField } from "../predictions.js";
import { LEVEL_TEXT } from "../levels.js";
import Button from "./ui/Button.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { InlineError } from "./ui/Callout.jsx";

// Under a saved prediction: the failures seen in the field over the running time they were seen in, beside the
// predicted rate in the same units (per million hours, FIT, MTBF), with the field's exact interval. What was
// typed is kept in the address (?failures=11&hours=9100000), so a link or Back shows it again; nothing is saved.
export default function PredictionAgainstField({ results }) {
  const [params, setParams] = useSearchParams();
  const asked = { failures: params.get("failures") || "", time: params.get("hours") || "" };
  const [typed, setTyped] = useState(asked);
  const [field, setField] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const last = useRef(0);

  const work = useCallback(async (failures, hours) => {
    const n = ++last.current;
    setBusy(true);
    setError(null);
    try {
      const got = await getFieldRate(failures, hours);
      if (n === last.current) setField(got);
    } catch (e) {
      if (n === last.current) { setField(null); setError(e.message); }
    }
    if (n === last.current) setBusy(false);
  }, []);
  useEffect(() => {
    if (asked.failures && asked.time) work(asked.failures, asked.time);
  }, [asked.failures, asked.time, work]);

  const hours = totalTime(typed.time, "hours");
  const bad = countsProblem(typed.failures);
  const ready = String(typed.failures).trim() !== "" && !bad && hours > 0;
  const go = (e) => {
    e.preventDefault();
    if (!ready) return;
    const next = new URLSearchParams(params);
    next.set("failures", String(Number(typed.failures)));
    next.set("hours", String(hours));
    setParams(next, { replace: true });
  };
  const rows = againstField(results, field);
  return (
    <section className="pred-block stack gap-3" aria-label="Against the field" data-testid="prediction-field">
      <h3 className="m-0">Against the field</h3>
      <form className="cluster gap-3 pred-field-form" onSubmit={go}>
        <Field size="compact" label="Failures seen" error={bad}>
          <TextInput inputMode="numeric" value={typed.failures} onChange={(e) => setTyped((t) => ({ ...t, failures: e.target.value }))} />
        </Field>
        <Field size="compact" label="Total running time">
          <QuantityInput type="text" chars={11} suffix="hours" placeholder="e.g. 9.1 million" value={typed.time}
                         onChange={(v) => setTyped((t) => ({ ...t, time: v }))} />
        </Field>
        <Button type="submit" variant="secondary" size="sm" disabled={!ready || busy}>{busy ? "Comparing…" : "Compare"}</Button>
      </form>
      {error && <InlineError>{error}</InlineError>}
      {rows.length > 0 && (
        <>
          <div className="pred-scroll">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th>Failure rate</th><th>Per million hours</th><th>FIT<span className="th-unit">per billion hours</span></th>
                  <th>MTBF<span className="th-unit">hours</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.key}>
                    <td>{r.label}{r.sub && <span className="text-muted sm pred-field-sub">{r.sub}</span>}</td>
                    {[r.million, r.fit, r.mtbf].map((c, i) => (
                      <td key={i}>{c ? <>{c.value}{c.range && <span className="text-muted sm"> ({c.range})</span>}</> : ""}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-muted sm m-0">
            In brackets: exact {LEVEL_TEXT} two-sided intervals (chi-square), for a constant rate watched for a set time. The predicted rate has no interval.
            {" "}To use the field rate in a diagram or a forecast, <Link to="/models/new?mode=params">enter it as a model</Link>.
          </p>
        </>
      )}
    </section>
  );
}
