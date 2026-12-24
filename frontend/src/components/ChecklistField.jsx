import { useEffect, useState } from "react";
import { getChecklistPoints } from "../api.js";
import { ANSWER_KINDS, askedSummary, retyped, rowProblem, withRow } from "../checklistAnswers.js";
import { Field } from "./MaintenanceParts.jsx";
import { Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Fold from "./ui/Fold.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { Stack } from "./ui/Layout.jsx";

// A task's checklist in its form: one step a line, and, for those who want it, what each line asks for when
// the job is done: a tick, pass or fail, a number with its unit and limits, or one of a few choices
// (checklistAnswers.js). `value`: checklistForm(task). `points`: what names the measurements a number can be a
// reading of ({task_id} or {position_id | item_id | location_id}), fetched once a line takes a number.
// `folded` false: inside a fold already (the Explorer's task panel), so what each line asks for is just listed.
export default function ChecklistField({ value, onChange, points, placeholder, rows = 3, folded = true }) {
  const [near, setNear] = useState(null);
  const numbers = value.rows.some((r) => r.kind === "number");
  const about = JSON.stringify(points || {});
  useEffect(() => {
    if (!numbers) return undefined;
    let live = true;
    getChecklistPoints(JSON.parse(about)).then((d) => live && setNear(d.points), () => live && setNear([]));
    return () => { live = false; };
  }, [numbers, about]);
  const set = (i, patch) => onChange(withRow(value, i, patch));
  const lines = (
    <Stack gap={3}>
      {value.rows.map((r, i) => <LineAsk key={i} row={r} near={near} onChange={(patch) => set(i, patch)} />)}
    </Stack>
  );
  return (
    <>
      <Field label="Checklist, one step per line (optional)">
        <TextArea rows={rows} value={value.text} placeholder={placeholder} onChange={(e) => onChange(retyped(value, e.target.value))} />
      </Field>
      {value.rows.length > 0 && (folded ? <Fold title="Ask for more than a tick" summary={askedSummary(value)}>{lines}</Fold> : lines)}
    </>
  );
}

function LineAsk({ row, near, onChange }) {
  const problem = rowProblem(row);
  // The reading a line already names stays listed, whatever's near it now.
  const listed = near || [];
  const missing = row.point_id && !listed.some((p) => p.id === row.point_id);
  const pick = (e) => {
    const point = listed.find((p) => p.id === e.target.value);
    onChange({ point_id: e.target.value, ...(point ? { unit: point.unit || "" } : {}) });
  };
  return (
    <div className="ck-ask stack" role="group" aria-label={row.text}>
      <Field label={row.text}>
        <Select value={row.kind} onChange={(e) => onChange({ kind: e.target.value })}>
          {ANSWER_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
        </Select>
      </Field>
      {row.kind === "number" && (
        <div className="ck-ask-more cluster items-start gap-3">
          <Field label="Unit" size="compact" optional>
            <TextInput value={row.unit} disabled={!!row.point_id} placeholder="e.g. mm/s" onChange={(e) => onChange({ unit: e.target.value })} />
          </Field>
          <Field label="Lowest" size="compact" optional>
            <TextInput type="number" inputMode="decimal" step="any" value={row.lowest} onChange={(e) => onChange({ lowest: e.target.value })} />
          </Field>
          <Field label="Highest" size="compact" optional>
            <TextInput type="number" inputMode="decimal" step="any" value={row.highest} onChange={(e) => onChange({ highest: e.target.value })} />
          </Field>
          {(listed.length > 0 || row.point_id) && (
            <Field label="Also a reading of" size="compact" optional>
              <Select value={row.point_id} onChange={pick}>
                <option value="">Nothing else</option>
                {missing && <option value={row.point_id}>The measurement set before</option>}
                {listed.map((p) => <option key={p.id} value={p.id}>{p.name}{p.unit ? ` (${p.unit})` : ""} on {p.on.name}</option>)}
              </Select>
            </Field>
          )}
        </div>
      )}
      {row.kind === "choice" && (
        <Field label="The choices, one per line" size="compact">
          <TextArea rows={3} value={row.choices} placeholder={"Good\nWorn\nNeeds replacing"} onChange={(e) => onChange({ choices: e.target.value })} />
        </Field>
      )}
      {problem && <InlineError>{problem}</InlineError>}
    </div>
  );
}
