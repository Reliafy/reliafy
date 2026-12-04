import { useMemo, useState } from "react";
import { linkPositionModel, unlinkPositionModel } from "../api.js";
import TablePane from "./TablePane.jsx";
import Field from "./ui/Field.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { saveErrorText } from "../confirm.js";
import { attachLabel, attachedText, nameMatcher } from "../useOnSeveral.js";
import "./UseOnSeveralPane.css";

// Use on several positions… (#1011) on a life model's row of the Explorer's Modelling tab, in the
// table area (the tree kept beside it): the same saved model attached to the positions picked, or
// to every position whose name matches ("Motor *"). One model, kept once: change its numbers and
// every position takes them. Each is an ordinary attach (the row's own Unlink… takes one back);
// Undo takes the whole lot back while the pane is open.
//
//   position {id, name}  where the row is   link  the model row (model_id, model_type, its name)
//   places [{id, name, path, has}]: useOnSeveral.placesFor
//   onDone(null, text), onDirty, onSaving, phone, headingRef, onClose: TablePane's (paneProps)
export default function UseOnSeveralPane({ position, link, places, phone = false, headingRef = null, onClose, onDone, onDirty, onSaving }) {
  const model = link.model?.name || link.name || "this model";
  const [pattern, setPattern] = useState("");
  const [picked, setPicked] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [made, setMade] = useState(null); // {links, names}
  const match = useMemo(() => nameMatcher(pattern), [pattern]);
  const open = places.filter((p) => !p.has);
  const shown = places.filter((p) => match(p.name));
  const shownOpen = shown.filter((p) => !p.has);
  const chosen = open.filter((p) => picked.has(p.id));
  const allShown = shownOpen.length > 0 && shownOpen.every((p) => picked.has(p.id));
  const set = (next) => { setPicked(next); onDirty?.(next.size > 0); };
  const toggle = (id) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id); else next.add(id);
    set(next);
  };
  const tickShown = (on) => {
    const next = new Set(picked);
    for (const p of shownOpen) if (on) next.add(p.id); else next.delete(p.id);
    set(next);
  };
  const attach = async () => {
    if (!chosen.length || busy) return;
    setBusy(true);
    onSaving?.(true);
    setError(null);
    const links = [];
    try {
      for (const p of chosen) {
        links.push(await linkPositionModel(p.id, { model_id: link.model_id, model_type: link.model_type }));
      }
      setMade({ links, names: chosen.map((p) => p.name) });
      onDirty?.(false);
    } catch (e) {
      // What went on stays on (each is an ordinary attach); say how far it got.
      setError(`${links.length ? `Attached to ${links.length} of ${chosen.length}, then: ` : ""}${saveErrorText(e, { offline: navigator.onLine === false })}`);
      if (links.length) setMade({ links, names: chosen.slice(0, links.length).map((p) => p.name) });
    } finally {
      setBusy(false);
      onSaving?.(false);
    }
  };
  const undo = async () => {
    setBusy(true);
    setError(null);
    try {
      for (const l of made.links) if (l?.id) await unlinkPositionModel(l.id);
      onDone(null, `Took ${model} off the ${made.links.length === 1 ? "position" : `${made.links.length} positions`} again.`);
    } catch (e) {
      setError(saveErrorText(e, { offline: navigator.onLine === false }));
      setBusy(false);
    }
  };
  return (
    <TablePane title="Use on several positions" subject={model} phone={phone} headingRef={headingRef} onClose={onClose} busy={busy}>
      <div className="uos">
        {made ? (
          <div className="uos-done stack gap-3" role="status">
            <p>{attachedText(made.names, model)} It&apos;s the one model, kept once: change its numbers and every position takes them.</p>
            {error && <p className="field-error" role="alert">{error}</p>}
            <div className="actions items-stretch">
              <button type="button" onClick={() => onDone(null, attachedText(made.names, model))} disabled={busy}>Done</button>
              <button type="button" className="secondary" onClick={undo} disabled={busy}>{busy ? "Undoing…" : "Undo"}</button>
            </div>
          </div>
        ) : (
          <>
            <p className="rw-fhelp text-muted xs">
              {model} on other positions as well as {position.name}: one model, kept once, so its numbers are entered once and
              change everywhere together. Pick the positions, or match their names.
            </p>
            <Field label="Names like" help="A * is any text: Motor * picks Motor 1 to Motor 8. Plain words: any name with them in it.">
              <TextInput value={pattern} onChange={(e) => setPattern(e.target.value)} disabled={busy} />
            </Field>
            {shownOpen.length > 0 && (
              <Checkbox className="uos-all" checked={allShown} disabled={busy} onChange={(e) => tickShown(e.target.checked)}
                        label={pattern.trim() ? `Every position matching (${shownOpen.length})` : `Every position here (${shownOpen.length})`} />
            )}
            <ul className="uos-list" aria-label="Positions">
              {shown.map((p) => (
                <li key={p.id}>
                  <Checkbox checked={p.has || picked.has(p.id)} disabled={p.has || busy} onChange={() => toggle(p.id)}
                            label={<><span className="uos-nm">{p.name}</span>
                              {p.path && <span className="uos-path text-muted xs">{p.path}</span>}
                              {p.has && <span className="uos-path text-muted xs">uses it already</span>}</>} />
                </li>
              ))}
              {!shown.length && <li className="uos-path text-muted xs">No position here has a name like that.</li>}
            </ul>
            {error && <p className="field-error" role="alert">{error}</p>}
            <div className="actions items-stretch">
              <button type="button" onClick={attach} disabled={!chosen.length || busy} aria-busy={busy || undefined}>
                {busy ? "Attaching…" : attachLabel(chosen)}
              </button>
              <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
            </div>
          </>
        )}
      </div>
    </TablePane>
  );
}
