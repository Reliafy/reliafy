import { useEffect, useState } from "react";
import { fitMaintenanceItem, removeMaintenanceItem, replaceMaintenanceItem, updateMaintenancePosition } from "../api.js";
import PositionClassInput, { classesChanged } from "./PositionClassInput.jsx";
import { costsClassKey } from "../classCosts.js";
import Field from "./ui/Field.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Button from "./ui/Button.jsx";
import Section from "./ui/Section.jsx";
import { FailureModePicker, fmtDate } from "./MaintenanceParts.jsx";
import { failureModeBody, failureModeReady, modeFromReports } from "../maintenanceModes.js";
import { saveErrorText } from "../confirm.js";
import { fitInsideNote } from "../fittingRequest.js";
import { positionPath } from "../reportHandover.js";
import { TreeCapNotice, useCapReached } from "./StorageCap.jsx";

// What's fitted at a position, changed from the Explorer's Summary (#989): Replace (a renewal: the
// old item out with how it ended, the new one in the same day), Remove, or Fit an item. Shown in the
// panel itself, under Facts, never a dialog. The fitments are history: each is recorded as the
// position's page and work orders record it (with work management on, Replace is a work order
// closed at once with a replace action), never edited directly.
//
//   kind       "replace" | "remove" | "fit"
//   position   {id, name, fitted: {item}, failure_modes, class_failure_modes} (getMaintenancePosition)
//   today      the workspace's today (YYYY-MM-DD)
//   onDone(text), onCancel()

const WHY = [
  { value: "failure", label: "It failed", title: "A failure: name how, so it's life data" },
  { value: "planned", label: "Still working", title: "Taken out working: planned, or before it failed" },
  { value: "other", label: "Other" },
];
const TITLES = { replace: "Replace", remove: "Remove", fit: "Fit an item" };

export function fittedActions(position) {
  if (!position) return [];
  if (position.fitted?.item) return [{ kind: "replace", label: "Replace…" }, { kind: "remove", label: "Remove…" }];
  return [{ kind: "fit", label: "Fit an item…" }];
}

export default function FittedChange({ kind, position, today = "", onDone, onCancel }) {
  const old = position?.fitted?.item || null;
  const [on, setOn] = useState(kind === "fit" ? "" : today);
  const [unknown, setUnknown] = useState(false);
  const [why, setWhy] = useState(kind === "replace" ? "failure" : "planned");
  // Its failure report has already said how it failed: the form starts from it.
  const said = modeFromReports(position);
  const [mode, setMode] = useState(said?.value ?? null);
  const [name, setName] = useState("");
  const [serial, setSerial] = useState("");
  // A position with no class can be given one here (#1011): what kind of part goes in, so its
  // costs (kept per class) can be set next.
  const classless = kind !== "remove" && !!position?.id && !costsClassKey(position);
  const [cls, setCls] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { setError(null); }, [kind]);

  // A new item is a line of the tree: a full Free tree says so before the form is filled in.
  const hit = useCapReached("tree_lines");
  const full = kind !== "remove" ? hit : null;
  const ending = kind !== "fit";
  const dated = unknown || !!on;
  const ready = dated && (!ending || why !== "failure" || failureModeReady(mode)) && (kind !== "fit" || !!name.trim());
  const ends = why === "failure" ? failureModeBody(mode) : {};
  const submit = async (e) => {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      const item = { name: name.trim(), serial: serial.trim() };
      if (kind === "replace") {
        await replaceMaintenanceItem(position.id, { on, reason: why, ...ends, new_item: item });
        if (classless && cls.trim()) { await updateMaintenancePosition(position.id, { position_class: cls.trim() }); classesChanged(); }
        onDone?.(`Replaced ${old?.name || "the item"} at ${positionPath(position)}${item.serial ? ` with serial ${item.serial}` : ""}: its tasks count from ${fmtDate(on)}.`);
      } else if (kind === "remove") {
        await removeMaintenanceItem(position.id, { on, reason: why, ...ends });
        onDone?.(`Removed ${old?.name || "the item"} from ${positionPath(position)}.`);
      } else {
        await fitMaintenanceItem(position.id, { new_item: item, ...(unknown ? { date_unknown: true } : { on }) });
      }
      const classed = kind === "fit" && classless && cls.trim();
      if (classed) {
        await updateMaintenancePosition(position.id, { position_class: classed });
        classesChanged();
      }
      if (kind === "fit") onDone?.(`Fitted ${item.name} at ${positionPath(position)}${classed ? `, a ${classed}` : ""}.`);
    } catch (err) {
      setError(saveErrorText(err, { offline: navigator.onLine === false }));
    } finally {
      setBusy(false);
    }
  };

  // The names above it too: a "Mechanical seal" is one of four.
  const place = positionPath(position) || "this position";
  const title = `${TITLES[kind]}${old && kind !== "fit" ? ` ${old.name}` : ""} ${kind === "remove" ? "from" : kind === "fit" ? "in" : "at"} ${place}`;
  // Full: said on its own. The fields could be filled in and never saved.
  if (full) {
    return (
      <Section title={title}>
        <TreeCapNotice hit={full} />
        <div className="actions"><Button variant="secondary" size="sm" onClick={onCancel}>Close</Button></div>
      </Section>
    );
  }
  return (
    <Section title={title}>
      <form className="td-fit-form stack gap-3" onSubmit={submit} aria-label={`${TITLES[kind]} at ${position?.name || "this position"}`}>
        <p className="text-muted sm m-0">
          {kind === "replace" ? "A renewal: the old item comes out with how it ended and the new one goes in the same day, so this position's tasks and its life data start again from then."
            : kind === "remove" ? "Taken out and nothing put in its place (a correction, or an item moved elsewhere). To put a new one in at once, use Replace."
              : "The item doing this job, with the date it went in: a new item counts as a renewal."}
          {kind === "fit" && fitInsideNote(position) ? ` ${fitInsideNote(position)}` : ""}
        </p>
        {!unknown && (
          <Field label={kind === "fit" ? "Fitted on" : kind === "replace" ? "Replaced on" : "Removed on"}>
            <TextInput type="date" value={on} max={today || undefined} onChange={(e) => setOn(e.target.value)} disabled={busy} />
          </Field>
        )}
        {kind === "fit" && <Checkbox label="Date unknown" checked={unknown} onChange={(e) => setUnknown(e.target.checked)} disabled={busy} />}
        {ending && (
          <Field label={`Why ${old?.name || "the old item"} came out`} as="fieldset">
            <ChoiceChips options={WHY} value={why} onChange={(v) => setWhy(v || why)} label="Why it came out" disabled={busy} />
          </Field>
        )}
        {ending && why === "failure" && (
          <Field label="How it failed" help={said && mode === said.value ? `From ${said.report}.` : "Named failures are the life data its models are fitted to."}>
            <FailureModePicker modes={position?.failure_modes || []} classModes={position?.class_failure_modes || []} value={mode} onChange={setMode} />
          </Field>
        )}
        {kind !== "remove" && (
          <>
            <Field label={kind === "replace" ? "New item's name" : "Item name"} optional={kind === "replace"}
                   help={kind === "replace" ? `What it is (its make and model or part name); its serial goes below. Blank: named after what it replaces (${old?.name || "the old item"}).`
                     : "What it is: its make and model or part name. Its serial goes below."}>
              <TextInput value={name} maxLength={200} placeholder={kind === "replace" ? old?.name || "" : "e.g. Brake unit"}
                         onChange={(e) => setName(e.target.value)} disabled={busy} />
            </Field>
            <Field label="Serial number" optional help="The number on this one unit, such as ENG-1123.">
              <TextInput value={serial} maxLength={120} placeholder="e.g. ENG-1123" onChange={(e) => setSerial(e.target.value)} disabled={busy} />
            </Field>
            {classless && (
              <Field label="Class" optional
                     help={`What kind of part goes in ${position.name}: pick one or type a new one. Like positions share its costs and a class life model.`}>
                <PositionClassInput value={cls} onChange={setCls} disabled={busy} />
              </Field>
            )}
          </>
        )}
        {error && <p className="field-error" role="alert">{error}</p>}
        <div className="actions items-stretch">
          <button type="submit" className="sm" disabled={!ready || busy}>{busy ? "Saving…" : TITLES[kind]}</button>
          <button type="button" className="secondary sm" onClick={onCancel} disabled={busy}>Cancel</button>
        </div>
      </form>
    </Section>
  );
}
