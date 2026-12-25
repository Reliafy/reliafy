import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { answerWorkItem, checkWorkItem, raiseFollowUp, getWorkOrder } from "../api.js";
import { answerText, limitsText, lineRepair, typedProblem, wrongText } from "../checklistAnswers.js";
import { workOrderPath } from "../maintenanceOrders.js";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Button from "./ui/Button.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { LineBy } from "./JobRecord.jsx";

const PASS_FAIL = [{ value: "pass", label: "Pass" }, { value: "fail", label: "Fail" }];
const CHIPS = 4; // more choices than this are a list

// One line of a job's checklist, saved as it's answered: a tick, or what the line asks for (pass or fail, a
// number, a choice). One that failed, or a number outside its limits, says so, takes a note and offers a repair
// job. `label`: what a tick's label shows, when it's more than the words.
export default function ChecklistLine({ wo, index, open, onChanged, label = null, className = "" }) {
  const line = wo.checklist[index];
  if (!line) return null;
  if (!line.ask) {
    return (
      <div className={`maint-row${className ? ` ${className}` : ""}`}>
        <Checkbox checked={!!line.done} disabled={!open}
                  onChange={async (e) => onChanged(await checkWorkItem(wo.id, index, e.target.checked))} label={label || line.text} />
        <LineBy line={line} />
      </div>
    );
  }
  return <Asked wo={wo} index={index} line={line} open={open} onChanged={onChanged} />;
}

function Asked({ wo, index, line, open, onChanged }) {
  const { ask, answer } = line;
  const held = answer ? String(answer.value) : "";
  const [typed, setTyped] = useState(held);
  const [note, setNote] = useState(answer?.note || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { setTyped(held); }, [held]);
  useEffect(() => { setNote(answer?.note || ""); }, [answer?.note]);
  const wrong = wrongText(line);
  const limits = ask.kind === "number" ? limitsText(ask) : "";
  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      onChanged(await fn());
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const save = (value) => run(() => answerWorkItem(wo.id, index, value === "" ? { done: false } : { value }));
  const leave = () => {
    const t = typed.trim();
    if (t === held || (t !== "" && typedProblem(t))) return;
    save(t === "" ? "" : Number(t));
  };
  const leaveNote = () => { if (note.trim() !== (answer?.note || "")) run(() => answerWorkItem(wo.id, index, { note: note.trim() })); };
  const enter = (e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } };
  const repair = wrong || line.work_order ? lineRepair(wo, line) : null;
  const raise = () => run(async () => {
    await raiseFollowUp(wo.id, repair.key);
    return getWorkOrder(wo.id);
  });
  const badNumber = ask.kind === "number" ? typedProblem(typed) : "";
  return (
    <div className="ck-line stack items-start gap-1-5" role="group" aria-label={line.text}>
      <div className="ck-line-ask cluster justify-between">
        <span className="ck-line-text">{line.text}{limits && <span className="text-muted sm"> · should be {limits}</span>}</span>
        {!open ? <strong className={wrong ? "ck-wrong" : undefined}>{answerText(line) || "Not answered"}</strong>
          : ask.kind === "number" ? (
            <QuantityInput label={line.text} suffix={ask.unit || null} chars={8} value={typed} disabled={busy} onChange={setTyped}
                           invalid={badNumber || wrong ? true : undefined} onBlur={leave} onKeyDown={enter} />
          ) : ask.kind === "pass_fail" || ask.choices.length <= CHIPS ? (
            <ChoiceChips label={line.text} value={held} disabled={busy} onChange={save} clearable moveOnly
                         options={ask.kind === "pass_fail" ? PASS_FAIL : ask.choices.map((c) => ({ value: c, label: c }))} />
          ) : (
            <Select aria-label={line.text} value={held} disabled={busy} onChange={(e) => save(e.target.value)}>
              <option value="">Choose…</option>
              {ask.choices.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          )}
      </div>
      {badNumber && <InlineError>{badNumber}</InlineError>}
      {wrong && (open || limits) && <p className="ck-wrong m-0" role="status">{wrong}</p>}
      {(wrong || answer?.note) && (open ? (
        <TextInput aria-label={`${line.text}: what was wrong`} placeholder="What was wrong?" value={note} disabled={busy}
                   onChange={(e) => setNote(e.target.value)} onBlur={leaveNote} onKeyDown={enter} />
      ) : answer.note && <p className="text-muted m-0 wrap-anywhere">{answer.note}</p>)}
      <LineBy line={line} />
      {repair?.job ? (
        <p className="m-0" role="status">Repair job: <Link to={workOrderPath(repair.job.id)}>#{repair.job.number} {repair.job.title}</Link></p>
      ) : repair && open && (
        <Button variant="secondary" size="sm" disabled={busy} onClick={raise}>Raise a repair job</Button>
      )}
      {error && <InlineError>{error}</InlineError>}
    </div>
  );
}
