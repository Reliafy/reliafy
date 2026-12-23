import { useMemo, useRef, useState } from "react";
import { fitRecurrent, saveRecurrentModel } from "../api.js";
import { ErrorNotice, usePlaces } from "./StorageCap.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { useLeaveGuard } from "../useLeaveGuard.js";
import { FIT_LEAVE_CONFIRM } from "../fitLeave.js";
import { capReason } from "../plan.js";
import { formatPercentDecimals } from "../format.js";
import { TRIALS_MAPPING, blankTrials, readTrialsTable, seenReliability, trialsBlocks, trialsCsv, trialsProblem } from "../trialsTable.js";
import RecurrentReview from "./RecurrentReview.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Button from "./ui/Button.jsx";
import Card from "./ui/Card.jsx";
import Field from "./ui/Field.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import "./RecurrentTrialsPanel.css";

// The growth models that fit counts, and Fit best, which ranks them by AIC.
const MODELS = [
  { value: "crow_amsaa", label: "Crow-AMSAA" },
  { value: "goel_okumoto", label: "Goel-Okumoto" },
  { value: "musa_okumoto", label: "Musa-Okumoto" },
  { value: "yamada_delayed_s", label: "Yamada delayed S-shaped" },
  { value: "inflection_s", label: "Inflection S-shaped" },
  { value: "hpp", label: "Constant failure rate (HPP)" },
  { value: "best", label: "Fit best (lowest AIC)" },
];

// A new repairable model from success or failure trials: one row a block (a version of the design), typed, pasted
// from a spreadsheet or read from a CSV file, then the fit. The table is kept as the model's dataset on saving.
export default function RecurrentTrialsPanel({ onCreated, onBack }) {
  const [rows, setRows] = useState(() => [blankTrials(), blankTrials(), blankTrials()]);
  const [counted, setCounted] = useState("failures");
  const [model, setModel] = useState("crow_amsaa");
  const [name, setName] = useState("");
  const [result, setResult] = useState(null);
  const [step, setStep] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const fileRef = useRef(null);
  const room = usePlaces("models");
  const successes = counted === "successes";
  const what = successes ? "Successes" : "Failures";

  const blocks = useMemo(() => trialsBlocks(rows, counted), [rows, counted]);
  const problem = trialsProblem(rows, counted);
  const typed = rows.some((r) => r.name || r.trials || r.count);
  // Said once there's something to say it about: an empty table has no mistake in it yet.
  const said = typed ? problem : "Type or paste at least two blocks of trials.";

  const setRow = (i, key, value) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [key]: value } : r)));
  // A table from a spreadsheet or a file fills the rows from this one on.
  const take = (text, from = 0) => {
    const table = readTrialsTable(text);
    if (!table) return false;
    if (table.counted) setCounted(table.counted);
    setRows((rs) => [...rs.slice(0, from), ...table.rows, ...rs.slice(from + table.rows.length).filter((r) => r.name || r.trials || r.count)]);
    setError(null);
    return true;
  };
  const onPaste = (i) => (e) => { if (take(e.clipboardData?.getData("text"), i)) e.preventDefault(); };
  const onFile = async (file) => {
    if (file && !take(await file.text())) {
      setError("That file has no table of trials: it needs a row for each block, with its trials and its failures or successes.");
    }
  };

  const request = () => [new File([trialsCsv(blocks)], `${name.trim() || "Success or failure trials"}.csv`, { type: "text/csv" }),
    { mapping: TRIALS_MAPPING, model, unit: "Trials" }];

  const saved = useRef(false);
  const confirmLeave = useConfirm();
  useLeaveGuard(() => typed && !saved.current, () => confirmLeave(FIT_LEAVE_CONFIRM));

  const onFit = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await fitRecurrent(...request());
      setResult(res.results);
      setName((was) => was || `${res.results?.model?.name || "Growth model"} — trials`);
      setStep(2);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  const onSave = async (view = null) => {
    if (busy || !name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const made = await saveRecurrentModel(name.trim(), ...request());
      saved.current = true;
      onCreated(made, typeof view === "string" ? view : null);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  if (step === 2) {
    return (
      <Card className="fit-flow">
        <RecurrentReview results={result} name={name} onName={setName} back="change the trials or the model" onSaveToPlan={onSave} />
        <ErrorNotice error={error} />
        <div className="fit-flow-foot">
          <div className="row m-0">
            <Button variant="secondary" onClick={() => setStep(1)} disabled={busy}>Back</Button>
            {room.last && <span className="text-muted sm">{room.last}</span>}
            <Button onClick={() => onSave()} disabled={!!room.hit || !name.trim() || busy} reason={capReason("models", room.hit) || null}>
              {busy ? "Saving…" : "Save model"}
            </Button>
          </div>
        </div>
      </Card>
    );
  }

  return (
    <Card className="stack gap-4">
      <p className="text-muted m-0">
        One row for each block of trials: a version of the design, with how many times it was tried and how many{" "}
        {successes ? "worked" : "failed"}. In the order they were run.
      </p>
      <SegmentedControl label="What you counted" showLabel value={counted} onChange={setCounted}
                        options={[{ value: "failures", label: "Failures" }, { value: "successes", label: "Successes" }]} />
      <div className="stack gap-2 trials-entry">
        <div className="trials-row trials-head text-muted" aria-hidden="true">
          <span>Block</span><span>Trials</span><span>{what}</span><span>Reliability</span><span />
        </div>
        {rows.map((r, i) => {
          const seen = seenReliability(r, counted);
          const which = r.name.trim() || `Block ${i + 1}`;
          return (
            <div className="trials-row" key={i} onPaste={onPaste(i)}>
              <TextInput aria-label={`Block ${i + 1} name`} placeholder={i === 0 ? "e.g. Mk 1" : `Block ${i + 1}`} value={r.name}
                         onChange={(e) => setRow(i, "name", e.target.value)} />
              <TextInput type="number" inputMode="numeric" min="1" step="1" aria-label={`${which}: trials`} placeholder={i === 0 ? "e.g. 25" : ""}
                         value={r.trials} onChange={(e) => setRow(i, "trials", e.target.value)} />
              <TextInput type="number" inputMode="numeric" min="0" step="1" aria-label={`${which}: ${what.toLowerCase()}`} placeholder={i === 0 ? "e.g. 9" : ""}
                         value={r.count} onChange={(e) => setRow(i, "count", e.target.value)} />
              <output aria-label={`${which}: reliability`}>{seen == null ? "—" : formatPercentDecimals(seen, { decimals: 1 })}</output>
              <button type="button" className="secondary pd-remove" aria-label={`Remove ${which}`} disabled={rows.length < 2}
                      onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>×</button>
            </div>
          );
        })}
        <div className="cluster gap-2">
          <Button variant="secondary" size="sm" onClick={() => setRows((rs) => [...rs, blankTrials()])}>+ Add a block</Button>
          <Button variant="secondary" size="sm" onClick={() => fileRef.current?.click()}>Open a CSV file</Button>
          <input ref={fileRef} type="file" accept=".csv,text/csv,.txt" hidden aria-label="A CSV file of trials"
                 onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
        <p className="text-muted sm m-0">Columns copied from a spreadsheet paste into the rows, headings and all.</p>
      </div>
      <div className="trials-model">
        <Field label="Growth model" help="The result sets it beside the others on the same trials, so it can be changed after.">
          <Select value={model} onChange={(e) => setModel(e.target.value)} options={MODELS} />
        </Field>
      </div>
      <ErrorNotice error={error} />
      <div className="fit-flow-foot">
        {said ? <InlineError as="span" warning className="ds-next-why">{said}</InlineError> : <span />}
        <div className="row m-0">
          <Button variant="secondary" onClick={onBack} disabled={busy}>Back</Button>
          <Button onClick={onFit} disabled={!!problem || busy}>{busy ? "Fitting…" : "Fit the growth model"}</Button>
        </div>
      </div>
    </Card>
  );
}
