import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ModelFrame, { AnswerLine } from "./model/ModelFrame.jsx";
import RecurrentResultView from "./RecurrentResultView.jsx";
import { recurrentAnswer } from "../recurrentResults.js";

// A repairable fit before it is saved: its name, then the model page's own frame (the answer line over the tabs).
export default function RecurrentReview({ results, name, onName, back = "change the model or how the columns are read", onSaveToPlan }) {
  return (
    <div className="fit-step">
      <Field label="Model name">
        <TextInput autoFocus value={name} placeholder="e.g. Delivery trucks — engines" onChange={(e) => onName(e.target.value)} />
      </Field>
      <p className="text-muted m-0">
        Review the fit below. Go <b>Back</b> to {back} and fit again, or save it.
      </p>
      <ModelFrame embedded notice={<div className="mf-wizard-head"><AnswerLine parts={recurrentAnswer(results)} /></div>}>
        <RecurrentResultView results={results} name={name || null} onSaveToPlan={onSaveToPlan} />
      </ModelFrame>
    </div>
  );
}
