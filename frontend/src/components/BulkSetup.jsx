import { useState } from "react";
import { markFresh } from "../freshRows.js";
import { addSeveralPositions, fitEveryEmpty, undoAddSeveral, undoFitEveryEmpty } from "../api.js";
import Field from "./ui/Field.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Section from "./ui/Section.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import PartsList from "./PartsList.jsx";
import PositionClassInput from "./PositionClassInput.jsx";
import { fmtDate } from "./MaintenanceParts.jsx";
import { saveErrorText } from "../confirm.js";
import { useBringIntoView } from "../useBringIntoView.js";
import {
  fitAllDoneText, fitAllMissing, namesLine, severalDoneText, severalMissing, severalNames, undoneText,
} from "../bulkSetup.js";
import { formatCount } from "../format.js";

// Many parts at once (#1007), in the Explorer's Summary panel under "Directly inside", never a
// dialog: Add several… (a list of parts, each with its life if it has one: PartsList; or positions from a
// name pattern and a count) and Fit every empty position…
// (a new item in each, all in on one date: the fit action once per position, so the fitments are
// history as any fit is). Each is checked first (Check lists what it will do and writes nothing),
// then run, then offers Undo while nothing has changed.
//
//   AddSeveral    parent {id, name}
//   FitEveryEmpty root {id, name}, today, since (what's fitted at the root: {from, from_precision};
//                 its exact day is the date to start with, so a built item's parts go in on its build day)
//   onChanged()   after a run or an undo (the page reads the tree again)
//   onClose()

const errText = (e) => saveErrorText(e, { offline: navigator.onLine === false });

function Done({ text, onUndo, onClose }) {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState(null);
  const [error, setError] = useState(null);
  const undo = async () => {
    setBusy(true);
    setError(null);
    try {
      setSaid(await onUndo());
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="td-fit-form stack gap-3" role="status">
      <p>{said || text}</p>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="actions items-stretch">
        {!said && <button type="button" className="secondary sm" onClick={undo} disabled={busy}>{busy ? "Undoing…" : "Undo"}</button>}
        <button type="button" className="sm" onClick={onClose} disabled={busy}>Done</button>
      </div>
    </div>
  );
}

export function AddSeveral({ parent, onChanged, onClose }) {
  const [how, setHow] = useState("list"); // "list": different parts; "numbered": like ones
  const [pattern, setPattern] = useState("");
  const [count, setCount] = useState("");
  const [start, setStart] = useState("1");
  const [tags, setTags] = useState("");
  const [cls, setCls] = useState("");
  const [preview, setPreview] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const missing = severalMissing(pattern, Number(count));
  const body = () => ({ parent_id: parent.id, pattern: pattern.trim(), count: Number(count), start: Number(start || 1),
    tag_pattern: tags.trim(), position_class: cls.trim() });
  const edit = (set) => (e) => { set(e.target.value); setPreview(null); };
  const submit = async (e) => {
    e.preventDefault();
    if (missing || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (!preview) setPreview(await addSeveralPositions({ ...body(), dry_run: true }));
      else {
        const out = await addSeveralPositions({ ...body(), dry_run: false });
        // Marked in the tree, which asks whether the look-alikes back each other up (treeAsk.js).
        markFresh(out.position_ids);
        setDone(out);
        onChanged?.();
      }
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  };
  const names = severalNames(pattern, Number(count), start);
  const shown = useBringIntoView();
  return (
    <div ref={shown}>
    <Section title={`Add several inside ${parent.name}`}>
      {!done && (
        <SegmentedControl label="What to add" size="sm" value={how} onChange={setHow} disabled={busy}
                          options={[{ value: "list", label: "A list of parts" }, { value: "numbered", label: "Like parts, numbered" }]} />
      )}
      {done ? (
        <Done text={done.text || severalDoneText(done.position_ids.length, parent.name)} onClose={onClose}
              onUndo={async () => {
                if (done.undo) return undoneText(await done.undo(), "position");
                const out = await undoAddSeveral(done.position_ids);
                onChanged?.();
                return undoneText(out.undone, "position");
              }} />
      ) : how === "list" ? (
        <PartsList parent={parent} onDone={setDone} onChanged={onChanged} onClose={onClose} />
      ) : (
        <form className="td-fit-form stack gap-3" onSubmit={submit} aria-label={`Add several positions inside ${parent.name}`}>
          <p className="text-muted sm m-0">Like positions at once, numbered: eight motors, four landing legs.</p>
          <Field label="Names" help={names.length ? `Makes ${namesLine(names)}` : "{n} is the number: Motor {n} makes Motor 1, Motor 2 …"}>
            <TextInput value={pattern} maxLength={200} onChange={edit(setPattern)} disabled={busy} />
          </Field>
          <Field label="How many">
            <TextInput type="number" min={1} max={100} step={1} inputMode="numeric" value={count}
                       onChange={edit(setCount)} disabled={busy} />
          </Field>
          <Field label="First number">
            <TextInput type="number" min={0} step={1} inputMode="numeric" value={start} onChange={edit(setStart)} disabled={busy} />
          </Field>
          <Field label="Tags" optional help="{n} the number, e.g. M{n}">
            <TextInput value={tags} maxLength={120} onChange={edit(setTags)} disabled={busy} />
          </Field>
          <Field label="Class" optional help="Like positions to compare and pool, e.g. Motor">
            <PositionClassInput value={cls} onChange={(v) => { setCls(v); setPreview(null); }} disabled={busy} placeholder="" />
          </Field>
          {preview && (
            <div className="td-bulk-preview stack">
              <p>
                {preview.count ? `Adds ${formatCount(preview.count)} ${preview.count === 1 ? "position" : "positions"}: ${namesLine(preview.names)}.`
                  : "Nothing to add: every name is there already."}
              </p>
              {preview.skipped.length > 0 && <p className="text-muted sm m-0">Already there, skipped: {namesLine(preview.skipped)}.</p>}
            </div>
          )}
          {error && <p className="field-error" role="alert">{error}</p>}
          <div className="actions items-stretch">
            <button type="submit" className="sm" disabled={!!missing || busy || (preview && !preview.count)}>
              {busy ? "Checking…" : preview ? `Add ${formatCount(preview.count)}` : "Check"}
            </button>
            <button type="button" className="secondary sm" onClick={onClose} disabled={busy}>Cancel</button>
          </div>
          {missing && <p className="text-muted sm m-0">{missing}</p>}
        </form>
      )}
    </Section>
    </div>
  );
}

export function FitEveryEmpty({ root, today = "", since = null, onChanged, onClose }) {
  const [on, setOn] = useState(since?.from && (!since.from_precision || since.from_precision === "exact") ? since.from : "");
  const [leaves, setLeaves] = useState(false);
  const [preview, setPreview] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const missing = fitAllMissing(on);
  const body = () => ({ root_id: root.id, on, leaves_only: leaves });
  const submit = async (e) => {
    e.preventDefault();
    if (missing || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (!preview) setPreview(await fitEveryEmpty({ ...body(), dry_run: true }));
      else {
        const out = await fitEveryEmpty({ ...body(), dry_run: false });
        setDone(out);
        onChanged?.();
      }
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  };
  const shown = useBringIntoView();
  return (
    <div ref={shown}>
    <Section title={`Fit every empty position in ${root.name}`}>
      {done ? (
        <Done text={fitAllDoneText(done.fitments.length, fmtDate(done.on))} onClose={onClose}
              onUndo={async () => {
                const out = await undoFitEveryEmpty(done.fitments);
                onChanged?.();
                return undoneText(out.undone, "fitted item");
              }} />
      ) : (
        <form className="td-fit-form stack gap-3" onSubmit={submit} aria-label={`Fit every empty position inside ${root.name}`}>
          <p className="text-muted sm m-0">
            A new item in each empty position inside {root.name}, named after its position, all in on one date:
            a first fit, so each position's tasks count from then. Fit any part that went in on another date
            (a replacement) on its own afterwards.
          </p>
          <Field label="Fitted on">
            <TextInput type="date" value={on} max={today || undefined}
                       onChange={(e) => { setOn(e.target.value); setPreview(null); }} disabled={busy} />
          </Field>
          <Checkbox label="Leave assemblies empty (positions with positions inside)" checked={leaves}
                    onChange={(e) => { setLeaves(e.target.checked); setPreview(null); }} disabled={busy} />
          {preview && (
            <div className="td-bulk-preview stack">
              <p>
                {preview.count ? `Fits ${formatCount(preview.count)} new ${preview.count === 1 ? "item" : "items"} on ${fmtDate(preview.on)}:`
                  : "Nothing to fit: every position here has an item."}
              </p>
              {preview.count > 0 && (
                <ul className="td-bulk-list">
                  {preview.positions.map((p) => <li key={p.position_id}>{p.path}</li>)}
                  {preview.count > preview.positions.length && <li className="text-muted sm">and {formatCount(preview.count - preview.positions.length)} more</li>}
                </ul>
              )}
              {preview.left_empty.length > 0 && (
                <p className="text-muted sm m-0">Left empty: {namesLine(preview.left_empty.map((p) => p.name))}.</p>
              )}
            </div>
          )}
          {error && <p className="field-error" role="alert">{error}</p>}
          <div className="actions items-stretch">
            <button type="submit" className="sm" disabled={!!missing || busy || (preview && !preview.count)}>
              {busy ? "Checking…" : preview ? `Fit ${formatCount(preview.count)}` : "Check"}
            </button>
            <button type="button" className="secondary sm" onClick={onClose} disabled={busy}>Cancel</button>
          </div>
          {missing && <p className="text-muted sm m-0">{missing}</p>}
        </form>
      )}
    </Section>
    </div>
  );
}
