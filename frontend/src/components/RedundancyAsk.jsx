import ChoiceChips from "./ui/ChoiceChips.jsx";
import Field from "./ui/Field.jsx";
import Select from "./Select.jsx";
import { HOW, needsK, onlyKText, setKey, setNames } from "../redundancyAsk.js";
import "./RedundancyAsk.css";

// Asked before an RBD is built from a structure: for each set of positions inside that look like
// units of one job and aren't marked as a redundancy set, how they work together. Nothing is
// assumed: the build waits for an answer to each, and for "Fewer will do" or "Duty and standby"
// among three or more, how many (never a default of 1, the most generous answer). Every answer is saved on the
// tree as a redundancy set (shown there, and used by every rebuild; "Every one needed" as a set where all are
// needed), so the tree and later builds agree and nobody is asked again.
//   sets [{position_ids, names}]   answers {[key]: {how, k}}   onChange(answers)   tried: show what's missing
export default function RedundancyAsk({ sets, answers, onChange, disabled = false, tried = false }) {
  if (!sets?.length) return null;
  const set = (s, patch) => onChange({ ...answers, [setKey(s)]: { ...(answers[setKey(s)] || {}), ...patch } });
  return (
    <div className="rask" role="group" aria-label="How look-alike positions work together">
      <p className="rask-lede text-muted sm">These look like units of one job. Say how they work together, so the diagram
        isn't wired as if every one were needed.</p>
      {sets.map((s) => {
        const a = answers[setKey(s)] || {};
        const n = s.position_ids.length;
        return (
          <div className="rask-set cluster items-end gap-3" key={setKey(s)}>
            <Field label={setNames(s)} error={tried && !a.how ? "Choose one." : null}>
              <ChoiceChips label={setNames(s)} options={HOW} value={a.how || ""} disabled={disabled}
                           onChange={(how) => set(s, { how })} />
            </Field>
            {needsK(s, a) && (
              <Field label={a.how === "standby" ? "How many run at once" : "How many are needed"}
                     error={tried && !a.k ? "Choose how many." : null}>
                <Select value={a.k ? String(a.k) : ""} disabled={disabled} placeholder="Choose how many…"
                        options={Array.from({ length: n - 1 }, (_, i) => n - 1 - i).map((k) => ({ value: String(k), label: `${k} of ${n}` }))}
                        onChange={(v) => set(s, { k: Number(v) })} />
              </Field>
            )}
            {onlyKText(s, a) && <p className="rask-k text-muted sm" role="status">{onlyKText(s, a)}</p>}
          </div>
        );
      })}
    </div>
  );
}
