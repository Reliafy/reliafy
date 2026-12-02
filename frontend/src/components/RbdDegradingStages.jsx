import { useEffect, useState } from "react";
import ModelPicker from "./ModelPicker.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import { InlineError } from "./ui/Callout.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { MAX_STAGES, degradingFrom, stageRows } from "../rbdDegrading.js";

// A degrading block's stages, in the block dialog (one Panel.Section per stage): each its capacity
// (its output while in that stage) and how long the part stays there, picked with the same life
// picker as any block. ``onChange`` gets the block's model, or null while a stage is incomplete.
export default function RbdDegradingStages({ initial, unit, capacityUnit = "", onChange }) {
  const [rows, setRows] = useState(() => stageRows(initial));
  const check = degradingFrom(rows);

  useEffect(() => {
    onChange(check.value);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows]);

  const set = (i, patch) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const remove = (i) => setRows((rs) => rs.filter((_, j) => j !== i));
  const add = () => setRows((rs) => [...rs, {
    capacity: String(Math.max(1, Math.round(Number(rs[rs.length - 1]?.capacity || 100) / 2))), model: null }]);

  return (
    <>
      {rows.map((r, i) => (
        <Panel.Section key={i} title={`Stage ${i + 1}${i === 0 ? " — new" : i === rows.length - 1 ? " — then it fails" : ""}`}
                       fold={false}
                       action={rows.length > 1 ? (
                         <button type="button" className="link" onClick={() => remove(i)} aria-label={`Remove stage ${i + 1}`}>
                           Remove
                         </button>
                       ) : null}>
          <Field label="Capacity in this stage"
                 help={i === 0 ? "Its output while new: 100 for full, or its rated output." : "Its output once it has worn to this stage."}>
            <QuantityInput label={`Stage ${i + 1} capacity`} chars={6} min="0" value={r.capacity}
                           suffix={capacityUnit || undefined} onChange={(v) => set(i, { capacity: v })} />
          </Field>
          <ModelPicker key={`stage-${i}-${rows.length}`} label="How long it stays in this stage" value={r.model}
                       onChange={(m) => set(i, { model: m })} rbdBlock unit={unit} meanEntry="Mean time in this stage" />
        </Panel.Section>
      ))}
      <div className="row m-0">
        <button type="button" className="secondary sm" onClick={add} disabled={rows.length >= MAX_STAGES}>
          Add a stage
        </button>
        {check.error && <InlineError as="span">{check.error}</InlineError>}
      </div>
      <p className="text-muted">
        The block fails when its last stage ends. Its reliability is the chance it is in any stage; the production
        availability counts each stage at its own capacity. Each stage's time is its own, so a part repaired goes
        back to stage 1.
      </p>
    </>
  );
}
