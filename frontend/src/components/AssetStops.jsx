import { useState } from "react";
import { Link } from "react-router-dom";
import { addStop, removeStop, updateStop } from "../api.js";
import { HOW, PLANNED, lengthText, recordedOn, stopBody, stopForm, stopProblem, whenText } from "../assetStops.js";
import { reportLink } from "../failureReports.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { LONG_TEXT } from "../maintenanceText.js";
import { deviceClockDiffers, workspaceToday, workspaceZoneName } from "../workspaceDate.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { RowMore } from "./LibRows.jsx";
import { Field } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import Button from "./ui/Button.jsx";
import { InlineError } from "./ui/Callout.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import { DateInput, DateTimeInput } from "./ui/DateTimeInput.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import FormModal from "./ui/FormModal.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

// When the asset was stopped (assetStops.js): the same list on a job, on its failure report and in the Explorer's
// Downtime view, since it's one record. `of`: what a new one is recorded on ({work_order_id} | {report_id} | {}).
// `starts`: what a new one starts from ({position_id, planned, above: [{id, name}]}, the server's stop_starts).

// A job's section. Nothing to have stopped (a round of an area with nothing on it): no section.
export function StopsSection({ of, stops = [], starts, editable, onChanged }) {
  const [form, setForm] = useState(null);
  if (!stops.length && (!editable || !starts?.above?.length)) return null;
  return (
    <Panel.Section title="Asset stopped" headingLevel={2} page
                   aside={editable && <Button variant="secondary" onClick={() => setForm({ stop: null })}>Add a stop</Button>}>
      <StopList of={of} stops={stops} usual={starts?.position_id} editable={editable} onEdit={(stop) => setForm({ stop })} onChanged={onChanged} />
      {form && <StopDialog of={of} stop={form.stop} starts={starts} onClose={() => setForm(null)} onDone={() => { setForm(null); onChanged(); }} />}
    </Panel.Section>
  );
}

// The same without a section round it (a failure report's card, the Downtime view).
export function StopList({ of, stops, usual, editable, onEdit, onChanged, empty = "No stops recorded." }) {
  const confirm = useConfirm();
  const [error, setError] = useState(null);
  const remove = async (s) => {
    if (!(await confirm({ title: "Remove this stop?", confirmLabel: "Remove stop", body: `${whenText(s)} comes off ${s.position.name}'s downtime.` }))) return;
    setError(null);
    try {
      await removeStop(s.id);
      onChanged();
    } catch (e) {
      setError(e.message);
    }
  };
  if (!stops.length) return <EmptyState inline>{empty}</EmptyState>;
  return (
    <>
      <ul className="maint-list stop-list">
        {stops.map((s) => {
          const from = recordedOn(s, of);
          return (
            <li key={s.id} className="cluster flex-nowrap items-start">
              <div className="stop-what">
                <strong>{whenText(s)}</strong>
                <div>{[s.position.id !== usual && s.position.name, lengthText(s)].filter(Boolean).join(" · ")}</div>
                {s.note && <div className="text-muted wrap-anywhere">{s.note}</div>}
                {from && (
                  <div className="text-muted sm">Recorded on {from.kind === "work_order"
                    ? <Link to={workOrderPath(from.id)}>#{from.number} {from.title}</Link>
                    : <Link to={reportLink(from)}>{from.label} {from.title}</Link>}</div>
                )}
              </div>
              {editable && s.going && <Button variant="secondary" size="sm" onClick={() => onEdit(s)}>It ran again…</Button>}
              {editable && <RowMore name={whenText(s)} actions={[{ id: "edit", label: "Edit…", onSelect: () => onEdit(s) }]}
                                    onDelete={() => remove(s)} deleteLabel="Remove…" />}
            </li>
          );
        })}
      </ul>
      {error && <InlineError>{error}</InlineError>}
    </>
  );
}

export function StopDialog({ of, stop = null, starts, onClose, onDone }) {
  const today = workspaceToday();
  const [f, setF] = useState(() => stopForm(stop, starts, today));
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const problem = stopProblem(f);
  // What may have stopped: what it's on, and what that's inside; where one was recorded elsewhere, that too.
  const places = [...(starts?.above || [])];
  if (stop && !places.some((p) => p.id === stop.position.id)) places.unshift(stop.position);
  return (
    <FormModal title={stop ? "Edit the stop" : "When was it stopped?"} submitLabel={stop ? "Save" : "Add stop"} onClose={onClose}
               canSubmit={!problem} missing={problem || null}
               onSubmit={async () => onDone(stop ? await updateStop(stop.id, stopBody(f)) : await addStop(stopBody(f, of)))}>
      {places.length > 1 && (
        <Field label="What stopped">
          <Select value={f.position_id} onChange={(e) => set({ position_id: e.target.value })}>
            {!f.position_id && <option value="">Choose…</option>}
            {places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
      )}
      <Field label="How long">
        <ChoiceChips label="How long" options={HOW} value={f.how} onChange={(how) => set({ how })} />
      </Field>
      {f.how === "times" ? (
        <>
          <Field label="Stopped" as="fieldset" help={deviceClockDiffers() ? `In the workspace's time zone, ${workspaceZoneName()}.` : null}>
            <DateTimeInput aria-label="Stopped" value={f.started} max={today} onChange={(e) => set({ started: e.target.value })} />
          </Field>
          <Field label="Ran again" as="fieldset" help="Leave it empty while it's still stopped.">
            <DateTimeInput aria-label="Ran again" value={f.ended} max={today} onChange={(e) => set({ ended: e.target.value })} />
          </Field>
        </>
      ) : (
        <>
          <Field label="Hours stopped"><QuantityInput label="Hours stopped" suffix="h" min="0" value={f.hours} onChange={(hours) => set({ hours })} /></Field>
          <Field label="On"><DateInput value={f.on} max={today} onChange={(e) => set({ on: e.target.value })} /></Field>
        </>
      )}
      <Field label="Was it planned?">
        <ChoiceChips label="Was it planned?" options={PLANNED} value={f.planned} onChange={(planned) => set({ planned })} />
      </Field>
      <Field label="Note (optional)" text={f.note} max={LONG_TEXT}><TextInput value={f.note} onChange={(e) => set({ note: e.target.value })} /></Field>
    </FormModal>
  );
}
