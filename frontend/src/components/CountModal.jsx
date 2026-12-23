import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import Panel from "./Panel.jsx";
import "./LifeModelModal.css";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

// How many identical units a Series or Parallel block stands for: asked when the block is added
// (``initial.mode === "add"``) and from the block's Set count (n)… The same field is in the
// block's own dialog (LifeModelModal, CountField).
// With a capacity on each unit, the ones working add up, and "any one is enough" is only true of its being up.
export const countWords = (kind, capacity = false) => (kind === "series"
  ? "All of them must work: the block fails at the first unit to fail."
  : capacity ? "The units working add up what they deliver, by the capacity below; the block is down once the last unit fails."
  : "Any one of them working is enough: the block fails when the last unit fails.");

// What a parallel block being added puts on the canvas: one block for 1 of n, separate ones for a vote.
const ONE_BLOCK = (n) => `They go in as one block, marked ${n} ×. Right-click it to split it into ${n} blocks of their own.`;

// A Parallel block's units fail on their own: it takes no common-cause group. Said where n is set.
export const PARALLEL_CCF_NOTE = "Its units fail independently: a block of n can't join a common-cause group (β). "
  + "For a shared cause, use the block's right-click › Split into n blocks, then Common-cause group.";

export function countError(value) {
  const num = Number(value);
  return Number.isInteger(num) && num >= 1 && num <= 1000 ? null : "Enter a whole number of units, 1 or more.";
}

// "How many must work" beside the count of a parallel block being added (2 of 3).
export function needError(value, n) {
  const need = Number(value);
  if (!Number.isInteger(need) || need < 1) return "Enter a whole number, 1 or more.";
  if (need > n) return `There are only ${n}.`;
  if (need === n && n > 1) return "All of them must work: that's Series (n identical).";
  return null;
}

// The "Identical units (n)" field, shared by this dialog and the block's.
export function CountField({ kind, value, onChange, autoFocus = false, help = null, capacity = false }) {
  const error = String(value).trim() === "" ? null : countError(value);
  return (
    <Field label="Identical units (n)" size="compact" error={error}
           help={help ?? (kind === "parallel" ? `${countWords(kind, capacity)} ${PARALLEL_CCF_NOTE}` : countWords(kind))}>
      <TextInput type="number" inputMode="numeric" min="1" step="1" value={value} autoFocus={autoFocus}
                 onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

export default function CountModal({ initial, onClose, onSubmit }) {
  const [n, setN] = useState(String(initial?.n ?? 2));
  const [need, setNeed] = useState("1");
  const adding = initial?.mode === "add";
  const voting = adding && initial?.kind === "parallel";
  const badNeed = voting && !countError(n) && need.trim() ? needError(need, Number(n)) : null;
  const problem = countError(n) || (voting && (!need.trim() ? "need" : badNeed));
  const split = voting && !problem && Number(need) > 1;
  const kindName = initial?.kind === "series" ? "Series" : "Parallel";
  // What the block's own dialog asks next: units that are each enough share the output, so each has its own capacity.
  const next = !adding ? "Change it later in the block's dialog."
    : voting && !split ? "Next: each unit's life, and its share of the output (Capacity)."
    : "Next: their life, typed once for all of them.";

  return (
    <FormModal title={adding ? `Add a ${kindName.toLowerCase()} block (n identical units)` : `${initial?.label || kindName} — count`}
               submitLabel={adding ? "Add block" : "Set count"} className="rbd-block-dlg" submitOnEnter
               canSubmit={!problem} missing={problem ? (countError(n) ? `${n.trim() ? "Fix" : "Enter"} the number of identical units to ${adding ? "add the block" : "set the count"}.`
                 : `${need.trim() ? "Fix" : "Enter"} how many must work to add the block.`) : null}
               note={next}
               onClose={onClose} onSubmit={() => { onSubmit({ n: Number(n), ...(voting ? { need: Number(need) } : {}) }); }}>
      <Panel.Section>
        <CountField kind={initial?.kind} value={n} onChange={setN} autoFocus help={voting ? "" : null} />
        {voting && (
          <Field label="How many must work" size="compact" error={badNeed}
                 help={split ? `${need} of ${n}: they go in as ${n} blocks side by side, joined at a vote.` : `${countWords("parallel")} ${ONE_BLOCK(countError(n) ? "n" : n)} Each unit fails on its own: split it to couple them by a shared cause.`}>
            <TextInput type="number" inputMode="numeric" min="1" step="1" value={need} onChange={(e) => setNeed(e.target.value)} />
          </Field>
        )}
      </Panel.Section>
    </FormModal>
  );
}
