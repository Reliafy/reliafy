import { useEffect, useState } from "react";
import { getMaintenancePosition, getPositionClass, setClassCosts, updateMaintenancePosition } from "../api.js";
import PositionClassInput, { classesChanged } from "./PositionClassInput.jsx";
import Fold from "./ui/Fold.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { costsBody, costsClassKey, costsProblem, costsSummary } from "../classCosts.js";
import { saveErrorText } from "../confirm.js";
import { workspaceCurrency } from "../money.js";
import Loading from "./ui/Loading.jsx";

// What a failure and a planned replacement cost at a position, kept on its class (so every
// position of the class shares them; a failure mode's own figures on the RCM tab win). A fold
// beside the position's facts on its Summary and on a life model's details, so they're found
// where people look (persona runs, Dec 2026: the class page was the only way in).
//
//   position     the position's read (getMaintenancePosition), or
//   positionId   to read it here (a model's details)
//   designRowId  a product's design row: its class is itself
//   name         the position's name, for the words when it has no class

const EMPTY = { planned_cost: "", failure_cost: "", downtime_hours: "", downtime_rate: "" };
const formOf = (c) => Object.fromEntries(Object.keys(EMPTY).map((k) => [k, c?.[k] ?? ""]));

export default function ClassCosts({ position = null, positionId = null, designRowId = null, name = "" }) {
  const viewOnly = useViewOnly();
  const [read, setRead] = useState(position);
  const [cls, setCls] = useState(null); // the class's read, or {error}
  const [form, setForm] = useState(EMPTY);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState(null);
  const [newClass, setNewClass] = useState("");
  useEffect(() => { setRead(position); }, [position]);
  useEffect(() => {
    if (position || !positionId) return undefined;
    let live = true;
    getMaintenancePosition(positionId).then((d) => live && setRead(d), () => live && setRead({ id: positionId }));
    return () => { live = false; };
  }, [position, positionId]);
  const key = costsClassKey(read, { designRowId });
  useEffect(() => {
    let live = true;
    setCls(null);
    setSaid(null);
    if (!key) return undefined;
    getPositionClass(key).then((d) => { if (!live) return; setCls(d); setForm(formOf(d.costs)); },
      (e) => live && setCls({ error: e }));
    return () => { live = false; };
  }, [key]);
  if (!read && !designRowId) return null;
  // No class yet (#1011): pick or make one here, then the costs.
  const giveClass = async (e) => {
    e.preventDefault();
    const name = newClass.trim();
    if (!name || busy || !read?.id) return;
    setBusy(true);
    setSaid(null);
    try {
      setRead(await updateMaintenancePosition(read.id, { position_class: name }));
      classesChanged();
      setNewClass("");
    } catch (err) {
      setSaid({ text: saveErrorText(err, { offline: navigator.onLine === false }), error: true });
    } finally {
      setBusy(false);
    }
  };
  const label = cls?.position_class || key;
  const problem = costsProblem(form);
  const save = async (e) => {
    e.preventDefault();
    if (problem || busy) return;
    setBusy(true);
    setSaid(null);
    try {
      const d = await setClassCosts(costsBody(key, form));
      setCls(d);
      setForm(formOf(d.costs));
      setSaid({ text: `Saved for every ${label} position.` });
    } catch (err) {
      setSaid({ text: saveErrorText(err, { offline: navigator.onLine === false }), error: true });
    } finally {
      setBusy(false);
    }
  };
  const field = (k, labelText, help = null, optional = false, unit = workspaceCurrency()) => (
    <Field label={labelText} help={help} optional={optional}>
      <QuantityInput label={labelText} min="0" value={form[k]} suffix={unit} chars={8} disabled={!!viewOnly || busy}
                     onChange={(v) => { setForm({ ...form, [k]: v }); setSaid(null); }} />
    </Field>
  );
  return (
    <Fold title="Failure and replacement costs" summary={cls && !cls.error ? costsSummary(cls.costs) : ""}
          open={open} onToggle={setOpen} className="class-costs">
      {!key && read?.id && !viewOnly ? (
        <form className="td-fit-form stack gap-3" onSubmit={giveClass} aria-label={`A class for ${name || read?.name || "this position"}`}>
          <p className="text-muted sm m-0">
            Costs are kept per class, so like positions share them. Give {name || read?.name || "this position"} a class first:
            what kind of part goes in it. A failure mode's own costs go on the RCM tab.
          </p>
          <Field label="Class" help="Pick one the workspace has, or type a new one.">
            <PositionClassInput value={newClass} onChange={setNewClass} disabled={busy} />
          </Field>
          {said?.error && <p className="field-error" role="alert">{said.text}</p>}
          <div className="actions items-stretch">
            <button type="submit" className="secondary sm" disabled={busy || !newClass.trim()}>{busy ? "Saving…" : "Set the class"}</button>
          </div>
        </form>
      ) : !key ? (
        <p className="text-muted sm m-0">
          Costs are kept per class, so like positions share them. Give {name || read?.name || "this position"} a class
          first; a failure mode's own costs go on the RCM tab.
        </p>
      ) : cls?.error ? (
        <p className="field-error" role="alert">Couldn't read the costs of {key}: {cls.error.message}</p>
      ) : !cls ? (
        <Loading inline as="p" label="Reading the costs…" />
      ) : (
        <form className="td-fit-form stack gap-3" onSubmit={save} aria-label={`Costs of a ${label}`}>
          <p className="text-muted sm m-0">Kept on the class {label}: every position of it shares them. A failure mode's own costs (RCM tab) win.</p>
          {field("failure_cost", "A failure costs to put right", "Repair, parts and any damage.")}
          {field("planned_cost", "A planned replacement costs", "Changed before it fails, as planned.")}
          {field("downtime_hours", "A failure keeps it out of use", null, true, "hours")}
          {field("downtime_rate", "An hour out of use costs", "Lost work, a hired stand-in. Leave it empty if a failure's cost already covers it.", true)}
          {(problem || said) && (
            <p className={problem || said?.error ? "field-error" : "text-muted sm m-0"} role={problem || said?.error ? "alert" : "status"}>
              {problem || said.text}
            </p>
          )}
          <div className="actions items-stretch">
            <button type="submit" className="secondary sm" disabled={!!viewOnly || busy || !!problem}>{busy ? "Saving…" : "Save costs"}</button>
          </div>
        </form>
      )}
    </Fold>
  );
}
