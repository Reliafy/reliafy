import { useEffect, useRef, useState } from "react";
import Panel from "./Panel.jsx";
import ModelPicker from "./ModelPicker.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Button from "./ui/Button.jsx";
import { downloadStressStrengthPython, stressStrength } from "../api.js";
import { latestOnly } from "../modelNext.js";
import { answerFacts, answerSentence, checkLoads, requestBody } from "../stressStrength.js";
import { unitInText } from "./unitText.js";
import { InlineError } from "./ui/Callout.jsx";
import Loading from "./ui/Loading.jsx";

// The Calculator's Stress-strength (a non-repairable model's side rail): the open model is the
// strength (or the stress), the user picks the other side as a saved model (or types it), and the
// card says the chance the strength beats the stress over that many loads, with its 90% one-sided
// bound. Exact or numerical, so Free. A compact inline Panel like the rail's other cards: inputs
// first, the figures as Panel.Facts under them (docs/design-system/components/panel.md).
export default function StressStrength({ modelId, unit = "" }) {
  const [role, setRole] = useState("strength");
  const [other, setOther] = useState(null);
  const [loads, setLoads] = useState("1");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(null);
  if (!seq.current) seq.current = latestOnly();

  const otherRole = role === "strength" ? "stress" : "strength";
  const loadsCheck = checkLoads(loads);
  const body = requestBody({ role, other, loads });
  const key = body ? JSON.stringify(body) : "";

  useEffect(() => {
    const current = seq.current();
    if (!key) {
      setResult(null);
      setError(null);
      setBusy(false);
      return undefined;
    }
    setBusy(true);
    // A short pause so typing a number of loads doesn't send a request per key.
    const timer = setTimeout(() => {
      stressStrength(modelId, JSON.parse(key))
        .then((r) => { if (current()) { setResult(r); setError(null); } })
        .catch((e) => { if (current()) { setResult(null); setError(e.message); } })
        .finally(() => { if (current()) setBusy(false); });
    }, 300);
    return () => clearTimeout(timer);
  }, [modelId, key]);

  const u = unit ? unitInText(unit) : "";
  const download = () => {
    if (body) downloadStressStrengthPython(modelId, body).catch((e) => setError(e.message));
  };

  return (
    <Panel mode="inline" compact className="calc-rail-panel ss-panel" title="Stress-strength">
      <div className="calc-eval-body">
        <p className="calc-note text-muted xs">
          The chance a part's strength beats the stress it sees. Both models must be in the same
          unit{u ? `: this one is in ${u}` : ""}.
        </p>
        <SegmentedControl
          label="This model is the"
          size="sm"
          fill
          value={role}
          onChange={(v) => { setRole(v); setResult(null); }}
          options={[
            { value: "strength", label: "Strength", title: "This model is how strong the part is" },
            { value: "stress", label: "Stress", title: "This model is the load the part sees" },
          ]}
        />
        <ModelPicker
          label={otherRole === "stress" ? "Stress model" : "Strength model"}
          value={other}
          onChange={setOther}
          preferSaved
          autoPick={false}
          unit={unit}
        />
        <Field label="Loads in a row" error={loadsCheck.ok ? null : loadsCheck.message}
               help="1 for a single load. The strength stays the same; each load is drawn afresh.">
          <TextInput inputMode="numeric" autoComplete="off" value={loads} onChange={(e) => setLoads(e.target.value)} />
        </Field>
        {busy && !result && <Loading inline as="p" label="Working…" />}
        {error && <InlineError>{error}</InlineError>}
        {result && !error && <p className="ss-answer" data-testid="ss-answer">{answerSentence(result)}</p>}
      </div>
      {result && !error && (
        <>
          <Panel.Facts label="Stress-strength figures" facts={answerFacts(result)} />
          <div className="calc-eval-body">
            {result.bound_note && <p className="calc-note text-muted xs">{result.bound_note}</p>}
            {result.unit_note && <p className="calc-note text-muted xs">{result.unit_note}</p>}
            <Button variant="secondary" size="sm" onClick={download}>Download as Python</Button>
          </div>
        </>
      )}
    </Panel>
  );
}
