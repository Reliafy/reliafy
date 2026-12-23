import { useMemo, useState } from "react";
import { linkPositionModel, unlinkPositionModel } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { attachedText, nameMatcher } from "../useOnSeveral.js";

// Picking positions by name and attaching one saved model to them, then taking the lot back: the state behind
// UseOnPositions.jsx (the Explorer's table area) and PutOnPositionsModal.jsx (a model's own page).
//
//   model   its name   link {model_id, model_type}   places [{id, name, path, has}]
//   onDone(text), onDirty(bool), onSaving(bool)
export function useAttachToPositions({ model, link, places, onDone, onDirty, onSaving }) {
  const [pattern, setPattern] = useState("");
  const [picked, setPicked] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [made, setMade] = useState(null); // {links, names}
  const match = useMemo(() => nameMatcher(pattern), [pattern]);
  const shown = places.filter((p) => match(p.name));
  const shownOpen = shown.filter((p) => !p.has);
  const chosen = places.filter((p) => !p.has && picked.has(p.id));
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
  const working = (on) => { setBusy(on); onSaving?.(on); };
  // Why it stopped, or null once every one is on.
  const attach = async () => {
    if (!chosen.length || busy) return null;
    working(true);
    setError(null);
    const links = [];
    try {
      for (const p of chosen) links.push(await linkPositionModel(p.id, { model_id: link.model_id, model_type: link.model_type }));
      setMade({ links, names: chosen.map((p) => p.name) });
      onDirty?.(false);
      return null;
    } catch (e) {
      // What went on stays on (each is an ordinary attach); say how far it got.
      const why = `${links.length ? `Attached to ${links.length} of ${chosen.length}, then: ` : ""}${saveErrorText(e, { offline: navigator.onLine === false })}`;
      setError(why);
      if (links.length) setMade({ links, names: chosen.slice(0, links.length).map((p) => p.name) });
      return why;
    } finally {
      working(false);
    }
  };
  const undo = async () => {
    working(true);
    setError(null);
    try {
      for (const l of made.links) if (l?.id) await unlinkPositionModel(l.id);
      onDone(`Took ${model} off the ${made.links.length === 1 ? "position" : `${made.links.length} positions`} again.`);
    } catch (e) {
      setError(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      working(false);
    }
  };
  return { model, pattern, setPattern, picked, busy, error, made, shown, shownOpen, chosen, toggle, tickShown, attach, undo,
    allShown: shownOpen.length > 0 && shownOpen.every((p) => picked.has(p.id)),
    said: made ? attachedText(made.names, model) : "" };
}
