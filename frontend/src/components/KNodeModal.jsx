import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import Panel from "./Panel.jsx";
import "./LifeModelModal.css";
import { BlockNameField } from "./LifeModelModal.jsx";
import { moonText } from "./RbdNodes.jsx";
import { voteState } from "../rbdVotes.js";
import { unitNames } from "../rbdUnits.js";
import { formatCount } from "../format.js";
import { countError } from "./CountModal.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

// Set a voting node (MooN): the system through this node works if at least
// M of the N branches wired into it work. N is the wires coming in (counted, never
// typed), so only M is asked: stored as the node's n, with an optional name (#289).
// `initial.inputs`: the branches wired in now (none yet for a new node). M starts at 1
// (any one is enough: redundancy), and can't be set above what's wired in.
// `units`: every branch is one of the same identical units (rbdUnits.unitsInto: { ids, labels }), so how
// many there are is asked too: more adds copies of the first, wired the same way, fewer takes the
// last ones out. The answer then carries `units`, their new number.
export default function KNodeModal({ initial, units = null, onClose, onSubmit }) {
  const have = units?.ids.length ?? null;
  const [all, setAll] = useState(String(have ?? ""));
  const badAll = have ? countError(all) : null;
  const total = have && !badAll ? Number(all) : have;
  const inputs = have ? total : Number(initial?.inputs) || 0;
  const [name, setName] = useState(initial?.label ?? "");
  const [n, setN] = useState(initial?.n ?? 1);

  const nNum = Number(n);
  const whole = Number.isInteger(nNum) && nNum >= 1;
  const valid = whole && (!inputs || nNum <= inputs) && !badAll;
  const state = valid && inputs ? voteState(nNum, inputs) : null;

  const submit = () => {
    onSubmit({ n: nNum, ...(inputs ? { k: inputs } : {}), label: name.trim() || null, ...(have ? { units: total } : {}) });
  };

  let line;
  if (!whole) line = "Enter a whole number of 1 or more.";
  else if (badAll) line = badAll;
  else if (!valid && have) line = `There are ${formatCount(inputs)} units in all, so it can need at most ${formatCount(inputs)}.`;
  else if (!valid) line = `Only ${inputs} branch${inputs === 1 ? " is" : "es are"} wired in, so it can need at most ${inputs}. Wire in more first.`;
  else if (!inputs) line = `At least ${nNum} of the branches you wire into it must work.`;
  else if (state === "all_must_work") line = `${nNum} of ${inputs}: all must work, so these add no redundancy (it acts as series). Did you mean 1 of ${inputs}?`;
  else line = `${moonText(nNum, inputs)}: at least ${nNum} of the ${inputs} ${have ? "units" : "branches wired in"} must work.`;
  const more = have ? total - have : 0;
  const unitsHelp = !have ? null
    : more > 0 ? `Adds ${formatCount(more)} ${more === 1 ? "copy" : "copies"} of ${units.labels[0]}, wired the same way.`
    : more < 0 ? `Takes out ${unitNames(units.labels.slice(more))}.`
    : `${unitNames(units.labels)}. More adds copies, wired the same way; fewer takes the last ones out.`;
  const needed = have ? "units" : "working branches";

  return (
    <FormModal title="Voting node (MooN)" submitLabel={initial?.mode === "edit" ? "Update" : "Add node"} className="rbd-block-dlg"
               canSubmit={valid} missing={valid ? null : badAll ? "Set N, the units in all, to update the node." : `Set M, the ${needed} needed, to ${inputs > 1 ? `1–${inputs}` : inputs === 1 ? "1" : "1 or more"} to ${initial?.mode === "edit" ? "update" : "add"} the node.`} note={have ? "Each unit is a block of its own, identical and wired alike."
                 : "The branches are the wires into it. For one more, connect a block to it, or use Copy of it beside it on a branch's menu. 1 needed is a plain junction."}
               onClose={onClose} onSubmit={submit}>
      <BlockNameField value={name} onChange={setName} placeholder="e.g. Level transmitters vote" />
      <Panel.Section>
      {state === "all_must_work" || !valid
        ? <InlineError warning className="m-0">{line}</InlineError>
        : <p className="text-muted m-0" role="status">{line}</p>}
      {state === "all_must_work" && (
        <p className="m-0">
          <button type="button" className="secondary sm" onClick={() => setN(1)}>Make it 1 of {inputs}</button>
        </p>
      )}
      <div className="param-fields">
        <Field label={have ? "M — units needed" : `M — working branches needed${inputs ? ` (of ${inputs} wired in)` : ""}`} size="compact">
          <TextInput
            type="number" inputMode="decimal"
            min="1"
            max={inputs || undefined}
            value={n}
            onChange={(e) => setN(e.target.value)}
          />
        </Field>
        {have && (
          <Field label="N — units in all" size="compact" help={unitsHelp}>
            <TextInput type="number" inputMode="numeric" min="1" step="1" value={all} onChange={(e) => setAll(e.target.value)} />
          </Field>
        )}
      </div>
      </Panel.Section>
    </FormModal>
  );
}
