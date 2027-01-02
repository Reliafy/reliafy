import { Link } from "react-router-dom";
import { packagePath } from "../maintenanceOrders.js";
import { COUNTS_CHOICES, COUNTS_HEADING, COUNTS_WORDS, COUNT_FROM_DONE } from "../countsFrom.js";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Field from "./ui/Field.jsx";

// "The next one counts from": the same setting, in the same words, on a task, a package and an RCM
// decision's task (docs/design-system/components/CountsFrom.md). countsFrom.js has the words and the
// example under it.
//
//   value, onChange   done or plan
//   example           one line of help with its own dates (countsExample)
//   follows           a task in a package: {id, name}, the package whose setting it takes, said and linked
//   why               any other task with no choice to make: the reason, in a sentence
export default function CountsFrom({ value, onChange, example = "", follows = null, why = "", disabled = false }) {
  if (follows || why) {
    return (
      <Field label={COUNTS_HEADING}>
        <p className="m-0">
          {follows ? <>{COUNTS_WORDS[value]}, as set on its package: <Link className="link" to={packagePath(follows.id)}>{follows.name}</Link>.</> : why}
        </p>
      </Field>
    );
  }
  return (
    <Field label={COUNTS_HEADING} as="fieldset" help={example}>
      <ChoiceChips label={COUNTS_HEADING} options={COUNTS_CHOICES} value={value} disabled={disabled} onChange={(v) => v && onChange(v)} />
    </Field>
  );
}

// A task required by law on the plan's dates, when its next one is more than an interval after it was
// done: it says so and offers the other choice. It never blocks.
//   later      {text, name?, package?} from the server (plan_dates.py)
//   named      say which task it is (a work order with several)
//   chosen     the other choice is made: `after` says what happens, with the way back
export function LaterNote({ later, named = false, chosen = false, after = "", onChoose, disabled = false }) {
  if (!later) return null;
  const pkg = later.package;
  return (
    <Callout tone="info" role="note" title={named ? later.name : undefined}
             actions={pkg ? null : (
               <Button variant="link" disabled={disabled} onClick={() => onChoose(!chosen)}>
                 {chosen ? "Keep the plan's dates" : COUNT_FROM_DONE}
               </Button>
             )}>
      {chosen ? after : <>{later.text} It&apos;s required by law, a regulation or a standard, and it counts from the plan&apos;s dates.</>}
      {pkg && <> Its dates are its package&apos;s: change what the next one counts from on <Link to={packagePath(pkg.id)}>{pkg.name}</Link>.</>}
    </Callout>
  );
}
