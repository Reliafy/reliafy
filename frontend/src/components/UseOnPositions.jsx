import Field from "./ui/Field.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { attachLabel } from "../useOnSeveral.js";
import { useAttachToPositions } from "./useAttachToPositions.js";
import "./UseOnPositions.css";

// A saved life model attached to the positions picked, or to every position whose name matches ("Motor *").
// One model, kept once: change its numbers and every position takes them. Each is an ordinary attach (the
// row's own Unlink… takes one back); Undo takes the whole lot back while this is open. In the Explorer's
// table area from a model's row (UseOnSeveralPane), and in a dialog from the model's own page
// (PutOnPositionsModal, which draws the two parts in its own frame).
//
//   at     useAttachToPositions's state
//   intro  the sentence that starts it
export function PositionsToPick({ at, intro }) {
  const { pattern, shown, shownOpen, busy } = at;
  return (
    <>
      <p className="rw-fhelp text-muted xs">
        {intro} One model, kept once, so its numbers are entered once and change everywhere together. Pick the
        positions, or match their names.
      </p>
      <Field label="Names like" help="A * is any text: Motor * picks Motor 1 to Motor 8. Plain words: any name with them in it.">
        <TextInput value={pattern} onChange={(e) => at.setPattern(e.target.value)} disabled={busy} />
      </Field>
      {shownOpen.length > 0 && (
        <Checkbox className="uos-all" checked={at.allShown} disabled={busy} onChange={(e) => at.tickShown(e.target.checked)}
                  label={pattern.trim() ? `Every position matching (${shownOpen.length})` : `Every position here (${shownOpen.length})`} />
      )}
      <ul className="uos-list" aria-label="Positions">
        {shown.map((p) => (
          <li key={p.id}>
            <Checkbox checked={p.has || at.picked.has(p.id)} disabled={p.has || busy} onChange={() => at.toggle(p.id)}
                      label={<><span className="uos-nm">{p.name}</span>
                        {p.path && <span className="uos-path text-muted xs">{p.path}</span>}
                        {p.has && <span className="uos-path text-muted xs">uses it already</span>}</>} />
          </li>
        ))}
        {!shown.length && <li className="uos-path text-muted xs">No position here has a name like that.</li>}
      </ul>
    </>
  );
}

export const KEPT_ONCE = "It's the one model, kept once: change its numbers and every position takes them.";

export default function UseOnPositions({ model, link, places, intro, onClose, onDone, onDirty, onSaving }) {
  const at = useAttachToPositions({ model, link, places, onDone, onDirty, onSaving });
  const { busy, chosen } = at;
  const why = at.error && <p className="field-error" role="alert">{at.error}</p>;
  return (
    <div className="uos">
      {at.made ? (
        <div className="uos-done stack gap-3" role="status">
          <p>{at.said} {KEPT_ONCE}</p>
          {why}
          <div className="actions items-stretch">
            <button type="button" onClick={() => onDone(at.said)} disabled={busy}>Done</button>
            <button type="button" className="secondary" onClick={at.undo} disabled={busy}>{busy ? "Undoing…" : "Undo"}</button>
          </div>
        </div>
      ) : (
        <>
          <PositionsToPick at={at} intro={intro} />
          {why}
          <div className="actions items-stretch">
            <button type="button" onClick={at.attach} disabled={!chosen.length || busy} aria-busy={busy || undefined}>
              {busy ? "Attaching…" : attachLabel(chosen)}
            </button>
            <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
          </div>
        </>
      )}
    </div>
  );
}
