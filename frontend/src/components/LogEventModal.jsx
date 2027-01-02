import { useState } from "react";
import { logPositionEvent } from "../api.js";
import { SHORT_TEXT, lengthMissing } from "../maintenanceText.js";
import { Field } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { TextArea, TextInput } from "./ui/Controls.jsx";

// Log an event at a position (the tree's row menu "Log an event…", or the
// Summary tab's Work area): something that happened there, in your words (a
// storm, a lightning strike, an overflow), and the day. Every task on the
// position, or inside it, whose trigger names that event raises its work
// order (one per event: none while one is open). `today` is the workspace's
// day; onDone gets the server's answer ({event, work_orders_raised}).
export default function LogEventModal({ positionId, positionName, today, onClose, onDone }) {
  const workOrders = useWorkManagementOn();
  const [eventType, setEventType] = useState("");
  const [note, setNote] = useState("");
  const [when, setWhen] = useState(today || "");
  const missing = !eventType.trim() ? "Say what happened." : lengthMissing(eventType, "what happened") || (when ? null : "Say the day it happened.");
  const submit = async () => {
    onDone(await logPositionEvent(positionId, { event_type: eventType.trim(), note: note.trim(), when }));
  };
  return (
    <FormModal title="Log an event" submitLabel="Log it" pendingLabel="Logging…" canSubmit={!missing} missing={missing}
               onClose={onClose} onSubmit={submit}>
      <p className="text-muted fr-modal-where">At <strong>{positionName || "this position"}</strong></p>
      <p className="text-muted">{workOrders ? "Tasks here, or inside it, set to run on this event raise their work orders."
        : "It's kept in the position's history, as data for its models."}</p>
      <Field label="What happened" text={eventType} max={SHORT_TEXT}>
        <TextInput autoFocus value={eventType} placeholder="e.g. Lightning strike" onChange={(e) => setEventType(e.target.value)} />
      </Field>
      <Field label="Details" optional>
        <TextArea rows={2} value={note} placeholder="e.g. Board tripped at 3 pm" onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Field label="When">
        <DateInput value={when} max={today || undefined} onChange={(e) => setWhen(e.target.value)} />
      </Field>
    </FormModal>
  );
}
