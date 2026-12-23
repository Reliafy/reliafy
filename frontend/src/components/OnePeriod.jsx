// A life fit's Model step: rows that hold one period only (a year's removals and what's in service at its end).
// Units that failed before it started aren't in them, so counted from new the survivors make the life too long.
// Asked only of data with units still running and no age each was first watched at (onePeriod.js); the total of the
// rows against what was run in the period shows it. No number changes: PeriodNote says it beside the life.
import Field from "./ui/Field.jsx";
import InputGroup, { Addon } from "./ui/InputGroup.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import Callout from "./ui/Callout.jsx";
import Button from "./ui/Button.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { PERIOD_QUESTION, onePeriodNote, onePeriodWords } from "../onePeriod.js";
import "./RecurrentAside.css";

//   value     { said: "" | "no" | "yes", run }; onValue takes the new one
//   open      at least half the units still running: the question stands open; otherwise it's a line to open
//   total     what the rows add up to, or null
//   onChange  opens the reading, to give the age each unit was first watched at
export default function OnePeriod({ value, onValue, open = false, total = null, unit, onChange = null }) {
  const u = unit ? String(unit).trim().toLowerCase() : "";
  const words = value.said === "yes" ? onePeriodWords(total, value.run, u) || onePeriodNote("yes") : null;
  const fields = (
    <div className="stack gap-3 one-period">
      <div>
        <SegmentedControl size="sm" label={PERIOD_QUESTION} value={value.said} onChange={(said) => onValue({ ...value, said })}
                          options={[{ value: "no", label: "No, every unit since new" }, { value: "yes", label: "Yes, one period" }]} />
      </div>
      {value.said === "yes" && total != null && (
        <Field label={`${u ? `${u.charAt(0).toUpperCase()}${u.slice(1)} run` : "Run"} in that period, all units together`} optional
               help="From the period’s start to its end, added over every unit.">
          <InputGroup label="Run in the period, and its unit">
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={value.run} onChange={(e) => onValue({ ...value, run: e.target.value })}
                       aria-label="Run in the period, all units together" />
            {u && <Addon>{u}</Addon>}
          </InputGroup>
        </Field>
      )}
      {words && (words.over === false
        ? <p className="text-muted m-0" role="status">{words.text}</p>
        : <Callout tone="warning" title={words.title}
                   actions={onChange && <Button variant="secondary" size="sm" onClick={onChange}>Change the reading</Button>}>{words.text}</Callout>)}
    </div>
  );
  if (!open) return <ResultDetails summary={PERIOD_QUESTION} defaultOpen={!!value.said}>{fields}</ResultDetails>;
  return <Field label={PERIOD_QUESTION} as="fieldset" className="one-period-ask">{fields}</Field>;
}

// Beside the life, on the fit and on the saved model: the question wasn't answered, or the rows are one period's and
// every unit still counts from new. ``onAnswer`` goes back to the question (a fit not saved yet).
export function PeriodNote({ state, onAnswer = null }) {
  const note = onePeriodNote(state);
  if (!note) return null;
  return (
    <Callout tone={note.tone} title={note.title}
             actions={onAnswer && <Button variant="secondary" size="sm" onClick={onAnswer}>{note.action}</Button>}>{note.text}</Callout>
  );
}
