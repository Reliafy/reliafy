import { useId, useRef, useState } from "react";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { FUNCTION_MAX, FUNCTION_NUDGE, functionCount } from "../rcmWorksheet.js";
import { formatCount } from "../format.js";

// Add function… on a position (the RCM and FME(C)A tabs): what it must do and, as far as it's known
// already, the standard it must meet, how it fails to and what causes that, typed in one go. Only the
// function is needed; the rest can come later from its details. `loose`: the position's failure modes
// under no functional failure, offered to the one typed here. `onAdd(values, made)` writes them and
// resolves once the RCM is read again; `made` keeps what was written, so trying again after a refusal
// writes nothing twice. Enter sends it.
export default function AddFunctionModal({ position, loose = [], onAdd, onClose }) {
  const [v, setV] = useState({ text: "", standard: "", failure: "", mode: "", take: true });
  const made = useRef({});
  const id = useId();
  const put = (k) => (e) => setV((x) => ({ ...x, [k]: e.target.value }));
  const count = functionCount(v.text);
  const t = Object.fromEntries(["text", "standard", "failure", "mode"].map((k) => [k, v[k].trim()]));
  const missing = !t.text ? "Say what it must do." : t.mode && !t.failure ? "Say how it fails too, or leave out what causes it." : null;
  return (
    <FormModal title="Add a function" submitLabel="Add function" pendingLabel="Adding…" onClose={onClose} submitOnEnter
               canSubmit={!missing} missing={missing}
               onSubmit={() => onAdd({ ...t, take: t.failure && v.take ? loose.map((m) => m.id) : [] }, made.current)}>
      {({ busy }) => (
        <>
          <Field label="What must this position do?" help={<span id={`${id}-nudge`}>{FUNCTION_NUDGE}</span>}
                 count={count && <span className={"char-count" + (count.tone ? ` ${count.tone}` : "")} aria-label={`${count.n} of ${count.max} characters`}>{count.text}</span>}>
            <TextInput value={v.text} maxLength={FUNCTION_MAX} autoComplete="off" readOnly={busy} autoFocus onChange={put("text")}
                       placeholder={`What ${position.name || "it"} is there for`} />
          </Field>
          <Field label="Performance standard" optional>
            <TextInput value={v.standard} autoComplete="off" readOnly={busy} onChange={put("standard")} placeholder="One parameter and one limit, e.g. pH 7.2-7.8" />
          </Field>
          <Field label="How does it fail to do it?" optional>
            <TextInput value={v.failure} autoComplete="off" readOnly={busy} onChange={put("failure")} placeholder="A functional failure, e.g. Delivers less than 10 L/s" />
          </Field>
          {loose.length > 0 && t.failure && (
            <Checkbox checked={v.take} disabled={busy} onChange={(e) => setV((x) => ({ ...x, take: e.target.checked }))}
                      label={loose.length === 1 ? `Put its failure mode “${loose[0].text.slice(0, 60)}” under it`
                        : `Put its ${formatCount(loose.length)} failure modes not under one yet under it`} />
          )}
          <Field label="What causes that?" optional>
            <TextInput value={v.mode} autoComplete="off" readOnly={busy} onChange={put("mode")} placeholder="A failure mode here, e.g. Bearing seizes" />
          </Field>
        </>
      )}
    </FormModal>
  );
}
