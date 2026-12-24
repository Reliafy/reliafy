import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { declineRequest, getAlreadyReported, linkRequest, listMaintenanceWorkOrders, raiseRequestJob } from "../api.js";
import { approvalPath, requestLine } from "../approvals.js";
import { peopleToSend } from "../maintenancePeople.js";
import { insteadText, jobChoices, jobFrom, jobWaiting } from "../maintenanceRequests.js";
import { LONG_TEXT, tooLong } from "../maintenanceText.js";
import { Field } from "./MaintenanceParts.jsx";
import { PeopleField, PriorityField, usePeople } from "./PeopleParts.jsx";
import { usePlaces } from "./ReportProblem.jsx";
import Select from "./Select.jsx";
import Callout from "./ui/Callout.jsx";
import { TextArea, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";

// The three answers to a request, each its own dialog: raise a job for it, add it to a job that's open already, or
// decline it. `how`: which ("raise", "link", "decline"); null for none. `job`: the id of the one already picked to add
// it to. onDone(said, job) once it's saved.
export default function RequestAnswer({ how, request, job, onClose, onDone }) {
  if (!how) return null;
  const Dialog = { raise: RaiseJob, link: AddToJob, decline: Decline }[how];
  return <Dialog key={request.id} request={request} picked={job} onClose={onClose} onDone={onDone} />;
}

// Before another answer: that a job raised from the request waits for approval already, and what becomes of it.
function JobWaits({ request, how }) {
  const waits = jobWaiting(request);
  return waits && (
    <Callout tone="warning" role={null} title="A job for this is waiting for approval already">
      <p className="m-0"><Link className="link" to={approvalPath(waits.id)}>{requestLine(waits)}</Link>. {insteadText(how)}</p>
    </Callout>
  );
}

function RaiseJob({ request, onClose, onDone }) {
  const start = useMemo(() => jobFrom(request), [request]);
  const [title, setTitle] = useState(start.title);
  const [on, setOn] = useState(start.on_id);
  const [priority, setPriority] = useState(start.priority);
  const [due, setDue] = useState("");
  const [people, setPeople] = useState([]);
  const team = usePeople();
  const places = usePlaces();
  // What it's about can be an item, or something the list hasn't read yet.
  const options = useMemo(() => {
    const own = request.on && !request.on.retired && !(places || []).some((p) => p.value === request.on.id)
      ? [{ value: request.on.id, label: request.on.name, hint: request.on.path || undefined }] : [];
    return [{ value: "", label: places ? "Choose an asset or place…" : "Loading…" }, ...own, ...(places || [])];
  }, [places, request.on]);
  const photos = request.photos.length;
  return (
    <FormModal title={`Raise a job from request #${request.number}`} submitLabel="Raise the job" pendingLabel="Raising…" onClose={onClose}
               canSubmit={!!title.trim() && !tooLong(title) && !!on}
               missing={!title.trim() ? "Say what needs doing." : !on ? "Choose the asset or place the job is on." : null}
               note={`What was written${photos ? ` and the ${photos === 1 ? "photo" : `${photos} photos`} go` : " goes"} onto the job.`}
               onSubmit={async () => {
                 const given = peopleToSend(people);
                 const job = await raiseRequestJob(request.id, { title: title.trim(), on_id: on, priority, ...(due ? { due } : {}), ...(given.length ? { people: given } : {}) });
                 onDone(job.already_raised ? job.message : `Job #${job.number} raised.`, job);
               }}>
      <Field label="What needs doing" text={title}><TextInput autoFocus value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field label="On"><Select value={on} onChange={setOn} options={options} searchable /></Field>
      <PriorityField value={priority} onChange={setPriority} />
      <Field label="Due" optional><DateInput value={due} onChange={(e) => setDue(e.target.value)} /></Field>
      <PeopleField value={people} onChange={setPeople} team={team} />
    </FormModal>
  );
}

// Reported already: the open jobs on the same asset first, then every other open one.
function AddToJob({ request, picked, onClose, onDone }) {
  const [jobs, setJobs] = useState(null);
  const [job, setJob] = useState(picked || "");
  useEffect(() => {
    let live = true;
    const here = request.on ? getAlreadyReported(request.on.id).then((d) => d.jobs).catch(() => []) : Promise.resolve([]);
    Promise.all([here, listMaintenanceWorkOrders({ status: "open" }).then((d) => d.work_orders || []).catch(() => [])])
      .then(([near, all]) => live && setJobs(jobChoices(near, all, request.on?.name)));
    return () => { live = false; };
  }, [request]);
  return (
    <FormModal title={`Add request #${request.number} to an open job`} submitLabel="Add to the job" onClose={onClose} canSubmit={!!job}
               missing={job ? null : jobs && !jobs.length ? "There are no open jobs. Raise one instead." : "Choose the job."}
               note={`What was written${request.photos.length ? " and the photos go" : " goes"} onto the job.`}
               onSubmit={async () => {
                 const w = await linkRequest(request.id, job);
                 onDone(`Request #${request.number} added to job #${w.number}.`, w);
               }}>
      <JobWaits request={request} how="link" />
      <Field label="Which job?">
        <Select value={job} onChange={setJob} searchable disabled={!jobs?.length}
                options={[{ value: "", label: !jobs ? "Loading…" : jobs.length ? "Choose a job…" : "No open jobs" }, ...(jobs || [])]} />
      </Field>
    </FormModal>
  );
}

function Decline({ request, onClose, onDone }) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title={`Decline request #${request.number}`} submitLabel="Decline" pendingLabel="Declining…" onClose={onClose}
               canSubmit={!!reason.trim() && !tooLong(reason, LONG_TEXT)} missing={reason.trim() ? null : "Say why."}
               onSubmit={async () => {
                 await declineRequest(request.id, reason.trim());
                 onDone(`Request #${request.number} declined.`, null);
               }}>
      <JobWaits request={request} how="decline" />
      <Field label="Why?" text={reason} max={LONG_TEXT} help={`${request.by_name || "Whoever reported it"} will read this.`}>
        <TextArea autoFocus rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </FormModal>
  );
}
