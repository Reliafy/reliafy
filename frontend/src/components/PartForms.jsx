import { useEffect, useRef, useState } from "react";
import { addPositionPart, createMaintenancePart, listMaintenanceParts, updateMaintenancePart, updatePositionPart } from "../api.js";
import { Field, PositionPicker } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { ClassPicker } from "./MaintenanceItemClasses.jsx";
import { PART_ROLES } from "../maintenanceSpares.js";
import { SERVICE_LEVELS, levelText } from "../sparesPlan.js";
import Loading from "./ui/Loading.jsx";
import { Checkbox, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { workspaceCurrency } from "../money.js";

// The parts forms, one copy each wherever they're used (Derryn, 9 Nov 2026: "use the same
// components so a change in one place appears in the other"): New part (the Parts tab; the
// prediction pane's "Add a part"; and, as its own fields, a form that lists parts), a
// position's parts-list entry (the position page's Parts card; the prediction pane's "Add an
// existing part…") and a part's stock levels (its page; the class forecast).
//
// `place` {positions: [{id, name, depth}], positionId}: the form also asks which position the
// part goes "On" (a branch's positions; default positionId) and how many, and puts the new part on
// that position's parts list as a component. onDone gets the part, with `on` (the position id) when
// placed. `start` {part_number, name}: what's known of it already (a spare typed on a task).
export function NewPartModal({ kinds = {}, onClose, onDone, place = null, start = null }) {
  const [f, setF] = useState({ part_number: "", name: "", manufacturer: "", unit_cost: "", item_class_id: null,
    manufacturer_id: null, ...start });
  const [on, setOn] = useState(place?.positionId || place?.positions?.[0]?.id || null);
  const [quantity, setQuantity] = useState("1");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const missing = newPartMissing(f) || (!place ? null : !on ? "Choose the position whose parts list it goes on." : Number(quantity) > 0 ? null : "Give a quantity more than 0.");
  const submit = async () => {
    const part = await createMaintenancePart({ ...f, unit_cost: f.unit_cost === "" ? null : Number(f.unit_cost) });
    if (!place) return onDone(part);
    await addPositionPart(on, { part_id: part.id, role: "component", quantity: Number(quantity) });
    return onDone({ ...part, on });
  };
  return (
    <FormModal title="New part" submitLabel="Add" canSubmit={!missing} missing={missing} onClose={onClose} onSubmit={submit}>
      <Field label="Part number"><TextInput autoFocus value={f.part_number} onChange={set("part_number")} /></Field>
      <Field label="Name"><TextInput value={f.name} placeholder="e.g. Magnesium anode" onChange={set("name")} /></Field>
      {place && (
        <>
          <Field label="On (the position whose parts list it goes on)">
            <PositionPicker positions={place.positions} value={on} onChange={setOn} emptyLabel={null} aria-label="On" />
          </Field>
          <Field label="Quantity"><TextInput type="number" inputMode="decimal" min="0" step="any" value={quantity}
                 onChange={(e) => setQuantity(e.target.value)} /></Field>
        </>
      )}
      <Field label="Manufacturer" optional><TextInput value={f.manufacturer} onChange={set("manufacturer")} /></Field>
      <Field label="Cost each" optional>
        <QuantityInput label="Cost each" min="0" value={f.unit_cost} suffix={workspaceCurrency()} chars={8}
                       onChange={(v) => setF({ ...f, unit_cost: v })} />
      </Field>
      {kinds.classes?.length > 0 && (
        <Field label="Item class" optional help="What kind of thing it is.">
          <ClassPicker classes={kinds.classes} value={f.item_class_id} onChange={(v) => setF({ ...f, item_class_id: v })} />
        </Field>
      )}
      {kinds.makers?.length > 0 && (
        <Field label="Manufacturer in the register" optional>
          <Select value={f.manufacturer_id || ""} onChange={(e) => setF({ ...f, manufacturer_id: e.target.value || null })}>
            <option value="">None</option>
            {kinds.makers.map((mk) => <option key={mk.id} value={mk.id}>{mk.name}</option>)}
          </Select>
        </Field>
      )}
    </FormModal>
  );
}

export const NEW_PART = "+new";
export const BLANK_PART = { part_number: "", name: "", unit_cost: "" };
// What a new part still needs before it can be added, or null.
export const newPartMissing = (part) => (!part.part_number.trim() ? "Give the part its part number." : !part.name.trim() ? "Give the part a name." : null);
export const createNewPart = (part) => createMaintenancePart({ part_number: part.part_number, name: part.name,
  unit_cost: part.unit_cost === "" ? null : Number(part.unit_cost) });

// A new part's own fields, where a form that lists parts makes one (`first`: the catalogue is empty).
export function NewPartFields({ part, onChange, first = false }) {
  return (
    <>
      <Field label="Part number" help={first ? "The catalogue is empty: this is its first part." : null}>
        <TextInput autoFocus value={part.part_number} onChange={(e) => onChange({ ...part, part_number: e.target.value })} />
      </Field>
      <Field label="Name"><TextInput value={part.name} placeholder="e.g. Handrail 30 m" onChange={(e) => onChange({ ...part, name: e.target.value })} /></Field>
      <Field label="Cost each" optional>
        <QuantityInput label="Cost each" min="0" value={part.unit_cost} suffix={workspaceCurrency()} chars={8}
                       onChange={(v) => onChange({ ...part, unit_cost: v })} />
      </Field>
    </>
  );
}

// Add a catalogue part to a position's parts list, or change an entry on it. `p` {id, name,
// parts_list}. `positions` [{id, name, depth, parts_list}]: also ask which position it goes "On"
// (a branch's positions; `p` is the one picked first). A part the catalogue hasn't got is made here:
// "New part…" in the list (the only choice while the catalogue is empty) asks for its number and name.
export function PartEntryModal({ p, entry, onClose, onDone, positions = null }) {
  const [catalogue, setCatalogue] = useState(null);
  const [onId, setOnId] = useState(p.id);
  const here = (positions && positions.find((x) => x.id === onId)) || p;
  const roleFor = (pos) => (pos.parts_list?.some((x) => x.role === "replacement") ? "component" : "replacement");
  const [f, setF] = useState({
    part_id: "", role: entry?.role || roleFor(p),
    quantity: entry?.quantity ?? 1, critical: !!entry?.critical, min: entry?.min_on_hand ?? "", notes: entry?.notes || "",
  });
  const [fresh, setFresh] = useState(BLANK_PART);
  const made = useRef(null); // the new part once it's in the catalogue, so a second try doesn't make it again
  useEffect(() => {
    if (!entry) listMaintenanceParts().then((d) => setCatalogue(d.parts)).catch(() => setCatalogue([]));
  }, [entry]);
  const making = !entry && catalogue !== null && (f.part_id === NEW_PART || catalogue.length === 0);
  const missing = (entry ? null : making ? newPartMissing(fresh) : f.part_id ? null : catalogue ? "Choose a part." : "Reading the parts…")
    || (Number(f.quantity) > 0 ? null : "Give a quantity per job more than 0.");
  const partId = async () => {
    if (!making) return f.part_id;
    made.current = made.current || await createNewPart(fresh);
    return made.current.id;
  };
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const listed = new Set((here.parts_list || []).map((x) => x.part.id));
  const body = {
    role: f.role, quantity: Number(f.quantity), critical: f.critical, notes: f.notes,
    ...(f.critical ? { min_on_hand: f.min === "" ? null : Number(f.min) } : {}),
  };
  const pickOn = (id) => {
    const next = positions.find((x) => x.id === id) || p;
    setOnId(next.id);
    setF((cur) => ({ ...cur, part_id: "", role: roleFor(next) }));
  };
  return (
    <FormModal title={entry ? `${entry.part.part_number} on ${p.name}` : `Add a part to ${positions ? "a parts list" : p.name}`}
               submitLabel={entry ? "Save" : "Add"} onClose={onClose}
               canSubmit={!missing} missing={missing}
               onSubmit={async () => onDone(entry ? await updatePositionPart(entry.id, body)
                 : await addPositionPart(here.id, { ...body, part_id: await partId() }))}>
      {!entry && positions && (
        <Field label="On (the position whose parts list it goes on)">
          <PositionPicker positions={positions} value={onId} onChange={pickOn} emptyLabel={null} aria-label="On" />
        </Field>
      )}
      {!entry && !(making && catalogue.length === 0) && (
        <Field label="Part">
          {catalogue === null ? <Loading inline /> : (
            <Select autoFocus value={f.part_id} onChange={set("part_id")} aria-label="Part">
              <option value="">Choose…</option>
              <option value={NEW_PART}>New part…</option>
              {catalogue.filter((pt) => !listed.has(pt.id)).map((pt) => (
                <option key={pt.id} value={pt.id}>{pt.part_number}: {pt.name}{pt.superseded_by ? " (superseded)" : ""}</option>
              ))}
            </Select>
          )}
        </Field>
      )}
      {making && <NewPartFields part={fresh} onChange={setFresh} first={catalogue.length === 0} />}
      <Field label="Role">
        <Select value={f.role} onChange={set("role")}>
          {PART_ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
        </Select>
      </Field>
      <Field label="Quantity per job"><TextInput type="number" inputMode="decimal" min="0" step="any" value={f.quantity}
             onChange={set("quantity")} /></Field>
      <Checkbox className="maint-row" checked={f.critical} onChange={(e) => setF({ ...f, critical: e.target.checked })}
                label="Critical spare: keep some in stock" />
      {f.critical && (
        <Field label="Keep at least (blank: one job's worth)"><TextInput type="number" inputMode="decimal" min="0" step="any"
               value={f.min} onChange={set("min")} /></Field>
      )}
      <Field label="Compatibility notes" optional><TextArea rows={2} value={f.notes}
             placeholder="e.g. needs the matching button kit; fits from serial 4000 on" onChange={set("notes")} /></Field>
      <p className="text-muted">What supersedes a part, and the parts interchangeable with it, come from the catalogue.</p>
    </FormModal>
  );
}

// One part's stock-level settings, kept on the part (the part's page; the class forecast's stock
// levels). `part`: the catalogue part with its settings.
const num = (v) => (v === null || v === undefined || v === "" ? null : Number(v));
export function PartStockingModal({ part, onClose, onDone }) {
  const [f, setF] = useState({
    lead_time_days: part.lead_time_days ?? "", service_level: part.service_level ?? "",
    repairable: !!part.repairable, turnaround_days: part.turnaround_days ?? "", unit_cost: part.unit_cost ?? "",
  });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <FormModal title={`Stock levels: ${part.part_number}`} submitLabel="Save" onClose={onClose}
               onSubmit={async () => onDone(await updateMaintenancePart(part.id, {
                 lead_time_days: num(f.lead_time_days), service_level: num(f.service_level),
                 repairable: f.repairable, turnaround_days: f.repairable ? num(f.turnaround_days) : null,
                 unit_cost: num(f.unit_cost),
               }))}>
      <Field label="Lead time to replenish">
        <QuantityInput label="Lead time to replenish" autoFocus min="0" value={f.lead_time_days} placeholder="30 assumed" chars={12}
                       suffix="days" onChange={(v) => setF({ ...f, lead_time_days: v })} />
      </Field>
      <Field label="Service level (chance of no stock-out)">
        <Select value={f.service_level} onChange={set("service_level")}>
          <option value="">Default (95%)</option>
          {SERVICE_LEVELS.map((l) => <option key={l} value={l}>{levelText(l)}</option>)}
        </Select>
      </Field>
      <Checkbox checked={f.repairable} onChange={(e) => setF({ ...f, repairable: e.target.checked })}
                label="Repairable: failed ones are repaired and come back" />
      {f.repairable && (
        <Field label="Repair turnaround">
          <QuantityInput label="Repair turnaround" min="0" value={f.turnaround_days} suffix="days"
                         onChange={(v) => setF({ ...f, turnaround_days: v })} />
        </Field>
      )}
      <Field label="Cost each" optional>
        <QuantityInput label="Cost each" min="0" value={f.unit_cost} suffix={workspaceCurrency()} chars={8}
                       onChange={(v) => setF({ ...f, unit_cost: v })} />
      </Field>
      <p className="text-muted">
        Hold covers the lead time (plus the review period). A repairable part’s pool covers its repair turnaround
        instead: one site, counting every unit sent as coming back, so none scrapped.
      </p>
    </FormModal>
  );
}
