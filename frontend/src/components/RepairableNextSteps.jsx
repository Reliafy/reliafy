import { useState } from "react";
import UseModelDialog from "./UseModelDialog.jsx";
import { PLAN_STEPS, planViews } from "../recurrentResults.js";

// A repairable model's "Use this model", the main button of its page as on a non-repairable model's: what the
// model can answer next, each opening its view of the Plan ahead tab on the same page (``onOpen(view)``).
export default function RepairableNextSteps({ results, modelId, paramsOnly = false, onOpen }) {
  const [open, setOpen] = useState(false);
  const steps = planViews(results, { modelId, paramsOnly })
    .map(({ value }) => ({ id: value, label: PLAN_STEPS[value][0], what: PLAN_STEPS[value][1] }));
  if (!steps.length) return null;
  return (
    <>
      <button type="button" className="use-model-primary" onClick={() => setOpen(true)} aria-haspopup="dialog">
        Use this model
      </button>
      {open && (
        <UseModelDialog steps={steps} intro="Each opens on this page, under Plan ahead." onClose={() => setOpen(false)}
                        onPick={(view) => { setOpen(false); onOpen(view); }} />
      )}
    </>
  );
}
