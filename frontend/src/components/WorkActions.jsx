import { FailureModePicker, Field } from "./MaintenanceParts.jsx";
import { failureModeBody, failureModeReady } from "../maintenanceModes.js";
import { partChoices, stockText } from "../maintenanceSpares.js";
import {
  actionKinds, causeAsked, closeActionBlocker, closeActionKind, closeTarget, defaultFailed, foundFailedText, newItemBody,
  replaceReason, replaceRecordText,
} from "../maintenanceSubjects.js";
import { Select, TextInput } from "./ui/Controls.jsx";
import Button from "./ui/Button.jsx";
import Card from "./ui/Card.jsx";
import CauseField from "./CauseField.jsx";

// What was done on a job, one card each: checked, replaced, repaired, inspected or other work, with a
// replacement's failure mode, part and new item. The fields of the form that closes a job (WorkDoneForm.jsx)
// and of the one that puts a close right (CorrectClose.jsx).

export const KINDS = [
  // A check that found nothing to do: sent as an inspection that found it OK.
  { id: "checked", label: "Checked, nothing done" },
  { id: "replace", label: "Replaced it" },
  { id: "repair", label: "Repaired it" },
  { id: "inspect", label: "Inspected it" },
  { id: "other", label: "Other work" },
];

// The failure mode a picker's value names, in words ("" when none).
function modeName(target, mode) {
  const choice = mode?.choice || "";
  if (choice.startsWith("id:")) return (target.failure_modes || []).find((m) => m.id === choice.slice(3))?.text || "";
  if (choice.startsWith("text:")) return choice.slice(5);
  return choice === "new" ? (mode.typed || "").trim() : "";
}

// The parts the action's position lists, replacement first: what a replacement is picked from.
const listedAt = (wo, a) => partChoices(closeTarget(wo, a.where).suggested_parts).listed;

// Why the first action that isn't ready can't be sent yet, in words for the button ("" when they all can be).
export function actionsBlocker(wo, actions) {
  return actions.map((a) => closeActionBlocker(a, {
    atPosition: wo.can_replace !== false,
    modeReady: a.kind === "checked" || a.kind === "other" || (a.kind === "replace" && !a.failed) || failureModeReady(a.mode),
  })).find(Boolean) || "";
}

// The actions as sent: the same for the close and for the preview of what it moves.
// kept: the item a replacement put in, still the one meant unless another is named here (a close put right).
export function actionBodies(wo, actions) {
  return actions.map((a) => {
    const item = a.kind === "replace" && a.kept && !(a.new_name || "").trim() && !(a.new_serial || "").trim();
    return {
      ...(a.kind === "other" || a.kind === "checked" || (a.kind === "replace" && !a.failed) ? {} : failureModeBody(a.mode)),
      ...(a.kind === "replace" ? { reason: a.reason && a.failed === false ? a.reason : replaceReason(a) } : {}),
      finding: a.kind === "inspect" ? a.finding || null : null,
      ...closeActionKind(a.kind),
      ...(a.cause && causeAsked(a) ? { cause: a.cause } : {}),
      notes: a.notes || "",
      ...(item ? { item_id: a.kept.id } : { new_item: newItemBody(a, closeTarget(wo, a.where).fitted) }),
      ...(a.where ? { position_id: a.where } : {}),
      ...(a.kind === "replace" && a.part_id ? { part_id: a.part_id, from_location_id: a.from || null } : {}),
      ...(a.kind === "replace" && a.part_id && a.quantity ? { quantity: a.quantity } : {}),
    };
  });
}

// The failure modes to pick from, with the one named now when it's on none of the lists here.
function withNamed(modes, mode, names) {
  const id = mode?.choice?.startsWith("id:") ? mode.choice.slice(3) : "";
  return id && names[id] && !modes.some((m) => m.id === id) ? [...modes, { id, text: names[id] }] : modes;
}

// correcting: the close is being put right, so what the fields say of "now" is left out.
// names: what the parts and places in it are called, by id, for one no list here has any more.
export default function WorkActions({ wo, actions, onActions, startWhere = "", correcting = false, names = {} }) {
  const kinds = actionKinds(KINDS, wo);
  // A replacement can only be recorded at a position (an item's: where it's fitted now).
  const atPosition = wo.can_replace !== false;
  const inside = wo.package ? [] : wo.inside_positions || [];
  const update = (i, patch) => onActions((as) => as.map((a, j) => (j === i ? { ...a, ...patch } : a)));
  const pickPart = (i, id) => {
    const pt = listedAt(wo, actions[i]).find((x) => x.id === id);
    update(i, { part_id: id, from: pt ? mostStock(pt) : "", quantity: null });
  };
  const removeAt = (i) => onActions((as) => as.filter((_, j) => j !== i));
  return (
    <>
      {actions.map((a, i) => {
        const target = closeTarget(wo, a.where);
        const listed = listedAt(wo, a);
        return (
        <Card size="inner" pad="sm" key={i} className="maint-action">
          <div className="rcm-form">
            {inside.length > 0 && (
              <Field label="On">
                <Select value={a.where || ""} onChange={(e) => update(i, { where: e.target.value, mode: null, part_id: "", from: "" })}>
                  <option value="">{wo.position?.name || wo.subject?.name} (this work order's)</option>
                  <optgroup label="Inside it">
                    {inside.map((p) => (
                      <option key={p.id} value={p.id}>{p.label}{p.fitted?.item ? `: ${p.fitted.item.name}${p.fitted.item.serial ? ` (${p.fitted.item.serial})` : ""}` : ""}</option>
                    ))}
                  </optgroup>
                </Select>
              </Field>
            )}
            {wo.package && a.where && names[a.where] && <p className="m-0">On <strong>{names[a.where]}</strong></p>}
            <Field label="What was done">
              <Select value={a.kind} onChange={(e) => update(i, { kind: e.target.value })}>
                {!a.kind && <option value="">Choose…</option>}
                {kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
              </Select>
            </Field>
            {a.kind === "inspect" && (
              <Field label="Finding">
                <Select value={a.finding || ""} onChange={(e) => update(i, { finding: e.target.value })}>
                  <option value="">Choose…</option>
                  <option value="ok">OK</option>
                  <option value="degraded">Degraded</option>
                  <option value="found_failed">Found failed</option>
                </Select>
              </Field>
            )}
            {a.kind === "replace" && atPosition && (
              <Field label="Did it fail?">
                <Select value={a.failed == null ? "" : a.failed ? "yes" : "no"} onChange={(e) => update(i, { failed: e.target.value === "yes" })}>
                  {a.failed == null && <option value="">Choose…</option>}
                  <option value="yes">Yes, it failed</option>
                  <option value="no">No, a planned replacement</option>
                </Select>
              </Field>
            )}
            {a.kind && a.kind !== "other" && a.kind !== "checked" && atPosition && (a.kind !== "replace" || a.failed) && (
              <Field label={a.kind === "replace" ? "Which way did it fail?" : "Failure mode"} optional={a.kind !== "replace"}>
                <FailureModePicker modes={withNamed(target.failure_modes, a.mode, names)} classModes={target.class_failure_modes} value={a.mode}
                                   onChange={(mode) => update(i, { mode })}
                                   noneLabel={a.kind === "replace" ? "Not known" : "None"} />
              </Field>
            )}
            {atPosition && causeAsked(a) && <CauseField value={a.cause} onChange={(cause) => update(i, { cause })} />}
            {a.kind === "replace" && listed.length > 0 && (
              <>
                <Field label="Part fitted (from the parts list)">
                  <Select value={a.part_id || ""} onChange={(e) => pickPart(i, e.target.value)}>
                    <option value="">Not from the parts list</option>
                    {a.part_id && !listed.some((pt) => pt.id === a.part_id) && <option value={a.part_id}>{names[a.part_id] || "The part recorded"}</option>}
                    {listed.map((pt) => <option key={pt.id} value={pt.id}>{partLabel(pt)}</option>)}
                  </Select>
                </Field>
                {a.part_id && (
                  <Field label="Take it from stock at">
                    <StockPicker part={listed.find((x) => x.id === a.part_id)} value={a.from || ""}
                                 places={correcting && a.from ? [{ id: a.from, name: names[a.from] || "Where it came from" }] : []}
                                 onChange={(from) => update(i, { from })} />
                  </Field>
                )}
              </>
            )}
            {a.kind === "replace" && (
              <>
                <Field label="New item" optional={!!(a.kept || a.part_id || target.fitted)}
                       help={a.kept ? `Only if it was another one. Left empty, it's ${a.kept.name}, as recorded.`
                         : a.part_id || target.fitted ? "Left empty, it's named after the part or what it replaces." : null}>
                  <TextInput value={a.new_name || ""}
                         placeholder={listed.find((x) => x.id === a.part_id)?.name || target.fitted?.item?.name || "e.g. Rheem 315 L"}
                         onChange={(e) => update(i, { new_name: e.target.value })} />
                </Field>
                <Field label="New item's serial" optional>
                  <TextInput value={a.new_serial || ""} onChange={(e) => update(i, { new_serial: e.target.value })} />
                </Field>
              </>
            )}
            <Field label="Notes" optional>
              <TextInput value={a.notes || ""} onChange={(e) => update(i, { notes: e.target.value })} />
            </Field>
          </div>
          {a.kind === "replace" && atPosition && !correcting && (
            <p className="text-muted" role="status">{replaceRecordText(a, target, modeName(target, a.mode))}</p>
          )}
          {a.kind === "inspect" && a.finding === "found_failed" && atPosition && !correcting && (
            <p className="text-muted" role="status">{foundFailedText(target)}</p>
          )}
          {(actions.length > 1 || correcting) && (
            <div className="maint-row"><Button variant="secondary" onClick={() => removeAt(i)}>Remove this action</Button></div>
          )}
        </Card>
        );
      })}
      <div className="maint-row">
        <Button variant="secondary" onClick={() => onActions((as) => [...as, { kind: "", failed: defaultFailed(wo), where: as[as.length - 1]?.where || startWhere }])}>{actions.length ? "Add another action" : "Add an action"}</Button>
      </div>
    </>
  );
}

export function partLabel(pt) {
  return `${pt.part_number}: ${pt.name}${pt.note ? `, ${pt.note}` : ""} · ${stockText(pt)}`;
}

// The store holding the most of a part, if any: where a part is taken from by default.
export function mostStock(pt) {
  const best = [...(pt.stock || [])].sort((a, b) => b.quantity - a.quantity)[0];
  return best && best.quantity > 0 ? best.location.id : "";
}

// Where to take a part from: the stores holding it (with how many), then any other
// location; or leave stock as it is.
export function StockPicker({ part, places = [], value, onChange }) {
  const held = (part?.stock || []).filter((s) => s.quantity > 0);
  const heldIds = new Set(held.map((s) => s.location.id));
  return (
    <Select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Don't change stock</option>
      {held.map((s) => <option key={s.location.id} value={s.location.id}>{s.location.name} ({s.quantity} there)</option>)}
      {places.filter((l) => !heldIds.has(l.id)).map((l) => <option key={l.id} value={l.id}>{l.name} (none there)</option>)}
    </Select>
  );
}
