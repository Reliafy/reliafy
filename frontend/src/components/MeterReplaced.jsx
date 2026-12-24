import { useState } from "react";
import { correctMeterReplaced, recordMeterReplaced, undoMeterReplaced } from "../api.js";
import { today } from "./MaintenanceParts.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import Panel from "./Panel.jsx";
import FormModal from "./ui/FormModal.jsx";
import Field from "./ui/Field.jsx";
import Button from "./ui/Button.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import {
  correctForm, earlierUse, lifeSentence, meterBody, meterForm, meterProblem, replacedWords, lifeBefore,
} from "../restarts.js";

// "Meter replaced": the old meter's last reading and the new one's first, so the use counted goes on
// where the old meter stopped and never goes back. With `replacement` (one recorded already) it puts
// that one's numbers right, with a reason.
//
//   point          the counter as read
//   onDone(point)  the point as it is now
export default function MeterReplacedDialog({ point, replacement = null, onClose, onDone }) {
  const correcting = !!replacement;
  const [f, setF] = useState(() => (correcting ? correctForm(replacement) : meterForm(point, today())));
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const unit = point.unit || "";
  const problem = meterProblem(f, { correcting });
  const sum = lifeSentence(f, unit, correcting ? lifeBefore(replacement) : earlierUse(point));
  const box = (label, key, help, autoFocus = false) => (
    <Field label={label} help={help}>
      <QuantityInput label={label} type="text" chars={8} suffix={unit || null} value={f[key]} autoFocus={autoFocus} onChange={(v) => set({ [key]: v })} />
    </Field>
  );
  return (
    <FormModal title={`${correcting ? "Correct a replacement" : "Meter replaced"}: ${point.name}`} submitLabel={correcting ? "Save the correction" : "Save"}
               onClose={onClose} canSubmit={!problem} missing={problem}
               onSubmit={async () => onDone(correcting
                 ? await correctMeterReplaced(point.id, { replacement_id: replacement.id, ...meterBody(f, { correcting }) })
                 : await recordMeterReplaced(point.id, meterBody(f)))}>
      {!correcting && (
        <Field label="Replaced on"><DateInput value={f.on} max={today()} onChange={(e) => set({ on: e.target.value })} /></Field>
      )}
      {box("The old meter's last reading", "last", "If nobody read it as it came off, the last reading you have.", true)}
      {box("The new meter's first reading", "first", "0 if it was new. From now on, enter readings as this meter shows them.")}
      <Checkbox checked={f.used} onChange={(e) => set({ used: e.target.checked })} label="The new one had already run when it was fitted" />
      {f.used && box("What it read when it was fitted", "started", "Use before that isn't this machine's, so it isn't counted.")}
      {correcting ? (
        <Field label="Why it's corrected"><TextInput value={f.reason} onChange={(e) => set({ reason: e.target.value })} /></Field>
      ) : (
        <Field label="Notes" optional><TextInput value={f.note} onChange={(e) => set({ note: e.target.value })} /></Field>
      )}
      {sum && <p className="m-0" role="status"><strong>{sum}</strong> Due dates by use go on from there.</p>}
    </FormModal>
  );
}

function UndoDialog({ point, onClose, onDone }) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title={`Undo the replacement: ${point.name}`} submitLabel="Undo it" pendingLabel="Undoing…" onClose={onClose}
               canSubmit={!!reason.trim()} missing={reason.trim() ? null : "Say why it's undone."}
               onSubmit={async () => onDone(await undoMeterReplaced(point.id, reason.trim()))}>
      <p className="m-0">For a replacement recorded by mistake. It can be undone until the new meter is read again.</p>
      <Field label="Why"><TextInput autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </FormModal>
  );
}

// The meters this counter has had, on its own page: when each was replaced and the readings either
// side, the newest first. Nothing when it's still on its first.
export function MeterHistory({ point, onChanged }) {
  const [open, setOpen] = useState(null); // {correct: row} | {undo: true}
  const viewOnly = useViewOnly();
  const rows = point.meter?.replaced || [];
  if (!rows.length) return null;
  const done = (p) => { setOpen(null); onChanged(p); };
  return (
    <Panel.Section className="mv-section" title="Meters replaced" count={rows.length}>
      <p className="text-muted mp-intro">Readings are as each meter showed them. The use counted goes on from one meter to the next.</p>
      <ul className="maint-list">
        {rows.map((r, i) => (
          <li key={r.id}>
            {replacedWords(r, point.unit)}{r.note ? ` ${r.note}` : ""}
            {!viewOnly && !point.retired && (
              <span className="cluster inline-flex gap-3">
                {" "}<Button variant="link" size="sm" onClick={() => setOpen({ correct: r })}>Correct…</Button>
                {i === 0 && <Button variant="link" size="sm" onClick={() => setOpen({ undo: true })}>Undo…</Button>}
              </span>
            )}
          </li>
        ))}
      </ul>
      {open?.correct && <MeterReplacedDialog point={point} replacement={open.correct} onClose={() => setOpen(null)} onDone={done} />}
      {open?.undo && <UndoDialog point={point} onClose={() => setOpen(null)} onDone={done} />}
    </Panel.Section>
  );
}
