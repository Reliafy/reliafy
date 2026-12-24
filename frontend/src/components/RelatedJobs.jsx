import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { copyWorkOrder, linkWorkOrders, listMaintenanceWorkOrders, unlinkWorkOrders } from "../api.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { tooLong } from "../maintenanceText.js";
import { saveErrorText } from "../confirm.js";
import { copyNote, copyToSend, coversRows, jobsToLink, linkChoices, linkLabel, linkToSend, relatedRows } from "../relatedJobs.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import Chip from "./ui/Chip.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";

// A job's page: the other jobs it has to do with, each with how, and a way to take off a link somebody made. Not
// there when it has none; "Link another job…" is in the page's ⋯.
export default function RelatedJobs({ wo, editable, onChanged }) {
  const [busy, setBusy] = useState(null);
  const [failed, setFailed] = useState(null);
  const rows = relatedRows(wo), covers = coversRows(wo);
  if (!rows.length && !covers.length) return null;
  const unlink = async (r) => {
    setBusy(`${r.how}${r.id}`);
    setFailed(null);
    try {
      onChanged(await unlinkWorkOrders(wo.id, r.id, r.how));
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
    setBusy(null);
  };
  return (
    <Panel.Section title="Related jobs" headingLevel={2} page>
      <ul className="maint-list">
        {rows.map((r) => (
          <li key={`${r.how}${r.id}`} className="cluster gap-2">
            <span className="wrap-anywhere">{linkLabel(r.how)}: <Link to={workOrderPath(r.id)}>#{r.number} {r.title}</Link>
              {r.subject && r.subject.id !== wo.subject?.id ? ` on ${r.subject.name}` : ""}</span>
            <Chip>{r.status === "closed" ? `Closed ${fmtDate(r.closed)}` : r.status === "cancelled" ? "Cancelled"
              : r.planned_for ? `Planned for ${fmtDate(r.planned_for)}` : r.due ? `Due ${fmtDate(r.due)}` : "Open"}</Chip>
            {editable && r.by_hand && (
              <Button variant="link" size="sm" className="quiet" disabled={busy != null} onClick={() => unlink(r)}
                      aria-label={`Unlink #${r.number}`}>{busy === `${r.how}${r.id}` ? "Unlinking…" : "Unlink"}</Button>
            )}
          </li>
        ))}
        {covers.map((c) => <li key={c.key} className="wrap-anywhere">{c.text}</li>)}
      </ul>
      {failed && <Callout tone="danger">{failed}</Callout>}
    </Panel.Section>
  );
}

// Link this job with another: how, then which. The newest closed ones can be chosen too, where that makes sense.
export function LinkJob({ wo, onClose, onDone }) {
  const choices = linkChoices(wo);
  const [how, setHow] = useState(choices[0].value);
  const [other, setOther] = useState("");
  const [jobs, setJobs] = useState(null);
  const [failed, setFailed] = useState(null);
  useEffect(() => {
    Promise.all([listMaintenanceWorkOrders({ status: "open" }), listMaintenanceWorkOrders({ status: "done", limit: 200 })])
      .then(([open, done]) => setJobs([...open.work_orders, ...done.work_orders]), (e) => { setJobs([]); setFailed(e.message); });
  }, []);
  const options = jobsToLink(wo, jobs, how);
  const chosen = options.some((o) => o.value === other) ? other : "";
  return (
    <FormModal title={`Link #${wo.number} with another job`} submitLabel="Link them" onClose={onClose}
               canSubmit={!!chosen} missing={jobs ? options.length ? "Choose the other job." : "There's no other job to link it with that way." : "Reading the jobs…"}
               onSubmit={async () => {
                 const send = linkToSend(wo.id, chosen, how);
                 const job = await linkWorkOrders(send.id, send.other_id, send.how);
                 return onDone(send.id === wo.id ? job : null);
               }}>
      <Field label="How" help={choices.find((c) => c.value === how).help}>
        <Select value={how} onChange={(e) => setHow(e.target.value)}>
          {choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </Select>
      </Field>
      <Field label="The other job">
        <Select value={chosen} searchable disabled={!options.length} placeholder="Choose a job…" options={options} onChange={(e) => setOther(e.target.value)} />
      </Field>
      {failed && <Callout tone="danger">{failed}</Callout>}
    </FormModal>
  );
}

// A new job like this one. onDone(the new job).
export function CopyJob({ wo, onClose, onDone }) {
  const [f, setF] = useState({ title: wo.title, planned_for: "", due: "" });
  const put = (key) => (e) => setF({ ...f, [key]: e.target.value });
  return (
    <FormModal title={`Copy #${wo.number}`} submitLabel="Open the copy" onClose={onClose}
               canSubmit={!!f.title.trim() && !tooLong(f.title)} missing="Say what needs doing."
               onSubmit={async () => onDone(await copyWorkOrder(wo.id, copyToSend(f)))}>
      <p>{copyNote(wo)}</p>
      <Field label="What needs doing" text={f.title}><TextInput value={f.title} onChange={put("title")} /></Field>
      <Field label="Planned for (optional)"><DateInput value={f.planned_for} onChange={put("planned_for")} /></Field>
      <Field label="Due (optional)"><DateInput value={f.due} onChange={put("due")} /></Field>
    </FormModal>
  );
}
