import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ModelFrame, { AnswerLine } from "./model/ModelFrame.jsx";
import RecurrentResultView from "./RecurrentResultView.jsx";
import { recurrentAnswer } from "../recurrentResults.js";

// A repairable fit before it is saved: its name, then the model page's own frame (the answer line over the tabs).
// ``afterFirst``: the times count from the first failure, so the line counts those after it, as the saved page does.
// ``onSameIds``: fits again with ids typed two ways read as one system, or as two again.
export default function RecurrentReview({ results, name, onName, back = "change the model or how the columns are read", onSaveToPlan, afterFirst = false, onSameIds = null }) {
  return (
    <div className="fit-step">
      <Field label="Model name">
        <TextInput autoFocus value={name} placeholder="e.g. Delivery trucks — engines" onChange={(e) => onName(e.target.value)} />
      </Field>
      <p className="text-muted m-0">
        Review the fit below. Go <b>Back</b> to {back} and fit again, or save it.
      </p>
      <ModelFrame embedded notice={<div className="mf-wizard-head"><AnswerLine parts={recurrentAnswer(results, { afterFirst })} /></div>}>
        <RecurrentResultView results={results} name={name || null} onSaveToPlan={onSaveToPlan} onSameIds={onSameIds} />
      </ModelFrame>
    </div>
  );
}
