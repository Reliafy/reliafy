import { useEffect, useMemo, useState } from "react";
import { createPlan, editPlanDraft, getPackage, getTaskLsa, markPlanVersion, openPlanDraft, updatePlan } from "../api.js";
import { countsExample, countsOfTiming, planOf, planOfMeter, planPreview, timingOfCounts } from "../countsFrom.js";
import { HOURS_PACKAGE_NOTE, cadenceOf, formFromTask, howOftenProblem, newTaskHow, previewFor, previewStart, takesAlso, taskAnchor } from "../howOften.js";
import { packageEditOps, taskAddOps, taskEditOps, taskPackageOps, taskRetireOps } from "../maintenancePlans.js";
import { taskUnits } from "../maintenanceSubjects.js";
import { TASK_HINT, tooLong } from "../maintenanceText.js";
import { formProblem, initialForm, unitsFor } from "../packagePage.js";
import CountsFrom, { LaterNote } from "./CountsFrom.jsx";
import HowOften, { usePreview } from "./HowOften.jsx";
import LoadFailed from "./LoadFailed.jsx";
import { Field, TASK_SOURCES, fmtDate, today } from "./MaintenanceParts.jsx";
import Modal from "./Modal.jsx";
import { Select, TextArea, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

// The dialogs of a maintenance plan (views/MaintenancePlan.jsx): its record, a new draft, a version,
// and the changes that go in a draft. A change's dialog never writes to the plan: `onAdd(ops)` puts its
// actions at the end of the draft's list (maintenancePlans.js makes them), and the server checks the
// whole list on a copy, so one that can't be made is refused here, in the dialog.

// ---- the plan's record -------------------------------------------------------------------------------

export function PlanRecordForm({ page, onClose, onDone }) {
  const { plan, subject } = page;
  const [f, setF] = useState({
    name: plan?.name || subject.name, owner: plan?.owner || "", reason: plan?.reason || "",
    every: plan ? String(plan.review_every || "") : "12", unit: plan?.review_unit || "months", next: plan?.next_review || "",
  });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const every = f.every === "" ? 0 : Number(f.every);
  const badEvery = !(Number.isInteger(every) && every >= 0 && every <= 120);
  const missing = !f.name.trim() ? "Give the plan a name." : badEvery ? "Reviewed every is a whole number up to 120, or empty." : null;
  const save = async () => {
    const body = { name: f.name.trim(), owner: f.owner.trim(), reason: f.reason.trim(), review_every: every, review_unit: f.unit };
    // A next date typed in wins; one that wasn't touched follows the interval.
    if (plan) onDone(await updatePlan(plan.id, f.next === (plan.next_review || "") ? body : { ...body, next_review: f.next || null }));
    else onDone(await createPlan({ subject_id: subject.id, ...body, ...(f.next ? { next_review: f.next } : {}) }));
  };
  return (
    <FormModal title={plan ? "Edit the plan's record" : `Set up a plan for ${subject.name}`} submitLabel={plan ? "Save" : "Set up the plan"}
               canSubmit={!missing && !tooLong(f.name) && !tooLong(f.owner)} missing={missing} onClose={onClose} onSubmit={save}>
      {!plan && (
        <p className="text-muted m-0">The record says who owns the plan and when it&apos;s reviewed, and gives it numbered versions.
          The tasks and packages here stay as they are.</p>
      )}
      <Field label="Name" text={f.name}><TextInput autoFocus value={f.name} onChange={set("name")} /></Field>
      <Field label="Owner" optional text={f.owner} help="Who answers for it: a person or a role"><TextInput value={f.owner} onChange={set("owner")} /></Field>
      <Field label="Why it exists" optional><TextArea rows={2} value={f.reason} onChange={set("reason")} /></Field>
      <Field label="Reviewed every" optional help="Leave it empty for no reviews">
        <QuantityInput label="Reviewed every" unitLabel="Unit" min="0" step="1" inputMode="numeric" chars={4} value={f.every}
                       onChange={(v) => setF({ ...f, every: v })} units={[{ value: "months", label: "months" }, { value: "years", label: "years" }]}
                       unit={f.unit} onUnitChange={(v) => setF({ ...f, unit: v })} />
      </Field>
      <Field label="Next review" optional help={plan ? null : "Empty: one interval from today"}><DateInput value={f.next} onChange={set("next")} /></Field>
    </FormModal>
  );
}

export function MarkVersionForm({ plan, onClose, onDone }) {
  const [note, setNote] = useState("");
  return (
    <FormModal title={`Mark as version ${plan.version ? plan.version + 1 : 1}`} submitLabel="Mark the version" onClose={onClose}
               onSubmit={async () => onDone(await markPlanVersion(plan.id, note.trim()))}>
      <p className="text-muted m-0">Names the plan as it is now, so it can be compared with later ones. Nothing in it changes.</p>
      <Field label="Note" optional help="Such as why, or who agreed it"><TextArea rows={2} autoFocus value={note} onChange={(e) => setNote(e.target.value)} /></Field>
    </FormModal>
  );
}

// ---- a draft ----------------------------------------------------------------------------------------------

// A new draft, or an open one's title and reason.
export function DraftForm({ draft = null, planId = null, onClose, onDone }) {
  const [f, setF] = useState({ title: draft?.title || "", reason: draft?.reason || "" });
  const body = { title: f.title.trim(), reason: f.reason.trim() };
  return (
    <FormModal title={draft ? "Edit the draft" : "Start a draft"} submitLabel={draft ? "Save" : "Start the draft"} onClose={onClose}
               canSubmit={!!body.title && !tooLong(f.title)} missing={body.title ? null : "Say what the draft is for."}
               onSubmit={async () => onDone(await (draft ? editPlanDraft(draft.id, body) : openPlanDraft({ ...body, plan_id: planId })))}>
      {!draft && (
        <p className="text-muted m-0">Prepare changes together, see what they do to the next 12 months, then issue them all at once.
          The plan stays as it is until then.</p>
      )}
      <Field label="What it's for" text={f.title} help="Such as Longer greasing intervals">
        <TextInput autoFocus value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
      </Field>
      <Field label="Reason" optional help="Shown on the work orders it changes">
        <TextArea rows={2} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
      </Field>
    </FormModal>
  );
}

// ---- changes for a draft --------------------------------------------------------------------------------------

const ADD = "Add to the draft";
const PENDING = "Checking…";
// The package a task can go in: those of the plan in use, layers named with the package they're on.
const packageOptions = (packages) => packages.filter((p) => p.status !== "retired").map((p) => (
  <option key={p.id} value={p.id}>{p.parent ? `${p.name} (a layer on ${p.parent.name})` : p.name}</option>
));

// The next dates under How often. plan: where the plan's dates go on from, when they're what it counts from (countsFrom.js).
function taskPreview(how, task, subject, plan = null) {
  const positionId = subject?.kind === "position" ? subject.id : null;
  const from = plan ? planPreview(plan, { today: today(), lastDone: task?.last_done })
    : { ...previewStart(task?.last_done, today()), anchor: taskAnchor(task, today()), positionId };
  return { preview: previewFor(how, from), shutdowns: !!positionId };
}

// A record read in full before its form shows; `children` draws the form.
function Loaded({ title, what, read, onClose, children }) {
  const [state, setState] = useState({ data: null, error: null });
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let live = true;
    setState({ data: null, error: null });
    read().then((data) => live && setState({ data, error: null })).catch((e) => live && setState({ data: null, error: e.message }));
    return () => { live = false; };
    // Read once, when the dialog opens (and again on Try again).
  }, [tries]); // eslint-disable-line react-hooks/exhaustive-deps
  if (state.data) return children(state.data);
  return (
    <Modal title={title} onClose={onClose}>
      {state.error ? <LoadFailed what={what} error={state.error} onRetry={() => setTries((n) => n + 1)} /> : <Loading />}
    </Modal>
  );
}

export function ChangeTaskForm({ task, onClose, onAdd }) {
  return (
    <Loaded title={`Change ${task.name}`} what="Couldn't load the task." read={() => getTaskLsa(task.id)} onClose={onClose}>
      {(read) => <ChangeTask task={read.task} onClose={onClose} onAdd={onAdd} />}
    </Loaded>
  );
}

function ChangeTask({ task, onClose, onAdd }) {
  const own = task.counts_from || {};
  const was = useMemo(() => ({ name: task.name, trade: task.trade || "", instructions: task.instructions || "", how: formFromTask(task),
    counts: task.counts_from?.value || "done" }), [task]);
  const [f, setF] = useState(was);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  // What the next one counts from: a task's own choice on an interval; in a package it's the package's.
  const choice = takesAlso(f.how) && !!own.choice;
  const asSaved = Number(f.how.every) === Number(task.interval) && f.how.unit === task.unit;
  const plan = { ...planOf(task), ...(asSaved ? {} : { due: null, due_reading: null }) };
  const ops = taskEditOps(task.id, was, choice ? f : { ...f, counts: was.counts }, taskAnchor(task, today(), f.how));
  const problem = howOftenProblem(f.how);
  const missing = !f.name.trim() ? "Give the task a name." : problem || (ops.length ? null : "Nothing changed yet.");
  return (
    <FormModal title={`Change ${task.name}`} submitLabel={ADD} pendingLabel={PENDING} canSubmit={!missing && !tooLong(f.name)} missing={missing}
               onClose={onClose} onSubmit={() => onAdd(ops)}>
      <Field label="Task" text={f.name} hint={TASK_HINT}><TextInput value={f.name} onChange={set("name")} /></Field>
      <HowOften value={f.how} onChange={(how) => setF({ ...f, how })} units={taskUnits(task.subject?.kind || "position")} withAlso problem={problem}
                {...taskPreview(f.how, task, task.subject, choice && f.counts === "plan" ? plan : null)} />
      {takesAlso(f.how) && (choice || own.why) && (
        <CountsFrom value={choice ? f.counts : own.value} onChange={(counts) => setF({ ...f, counts })} follows={choice ? null : own.package} why={choice ? "" : own.why}
                    example={countsExample({ value: f.counts, every: f.how.every, unit: f.how.unit, today: today(), law: task.source === "statutory", plan })} />
      )}
      {choice && own.later && (
        <LaterNote later={own.later} chosen={f.counts === "done"} onChoose={(instead) => setF({ ...f, counts: instead ? "done" : "plan" })}
                   after={`Next due ${fmtDate(own.later.if_done)} once the draft is issued, counted from the day it was done.`} />
      )}
      <Field label="Who may do it" optional text={f.trade} help="A trade, licence or competency"><TextInput value={f.trade} onChange={set("trade")} /></Field>
      <Field label="Instructions" optional><TextArea rows={3} value={f.instructions} onChange={set("instructions")} /></Field>
    </FormModal>
  );
}

// A new task for the plan. mode: the failure mode it's for ({id, text, position}), when it was started from one.
export function AddTaskForm({ page, changes, mode = null, onClose, onAdd }) {
  const places = page.covers.on;
  const [f, setF] = useState({ on: mode?.position?.id || page.subject.id, name: "", source: "manual", reference: "", mode: mode?.id || "", trade: "", package: "", counts: "done" });
  const on = places.find((p) => p.id === f.on) || page.subject;
  const [how, setHow] = useState(() => newTaskHow([]));
  const choice = takesAlso(how) && !f.package; // in a package it counts as the package does
  const modes = page.modes_without_task.filter((m) => m.position.id === f.on);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const problem = howOftenProblem(how);
  const missing = !f.name.trim() ? "Give the task a name." : problem;
  return (
    <FormModal title={mode ? `Add a task for “${mode.text}”` : "Add a task"} submitLabel={ADD} pendingLabel={PENDING} canSubmit={!missing && !tooLong(f.name)}
               missing={missing} onClose={onClose} onSubmit={() => onAdd(taskAddOps(on, { ...f, how, counts: choice ? f.counts : "done" }, changes, today()))}>
      <Field label="Task" text={f.name} hint={TASK_HINT}><TextInput autoFocus value={f.name} onChange={set("name")} /></Field>
      <Field label="On">
        <Select value={f.on} disabled={!!mode} onChange={(e) => setF({ ...f, on: e.target.value, mode: "" })}>
          {places.map((p) => <option key={p.id} value={p.id}>{p.within ? `${p.within} › ${p.name}` : p.name}</option>)}
        </Select>
      </Field>
      <HowOften value={how} onChange={setHow} units={taskUnits(on.kind)} withAlso problem={how.every !== "" ? problem : null} {...taskPreview(how, null, on)} />
      {choice && (
        <CountsFrom value={f.counts} onChange={(counts) => setF({ ...f, counts })}
                    example={countsExample({ value: f.counts, every: how.every, unit: how.unit, today: today(), law: f.source === "statutory" })} />
      )}
      {on.kind === "position" && modes.length > 0 && (
        <Field label="Failure mode it prevents" optional help="Those here with no task yet">
          <Select value={f.mode} disabled={!!mode} onChange={set("mode")}>
            <option value="">None</option>
            {modes.map((m) => <option key={m.id} value={m.id}>{m.text}</option>)}
          </Select>
        </Field>
      )}
      <Field label="Where it comes from">
        <Select value={f.source} onChange={set("source")}>
          {["manual", "oem", "statutory", "other"].map((k) => <option key={k} value={k}>{TASK_SOURCES[k]}</option>)}
        </Select>
      </Field>
      <Field label="Reference" optional help="Such as a manual's section, or a standard's clause"><TextInput value={f.reference} onChange={set("reference")} /></Field>
      <Field label="Who may do it" optional><TextInput value={f.trade} onChange={set("trade")} /></Field>
      {on.kind === "position" && page.packages.length > 0 && (
        <Field label="Package" optional>
          <Select value={f.package} onChange={set("package")}>
            <option value="">None: done on its own</option>
            {packageOptions(page.packages)}
          </Select>
        </Field>
      )}
    </FormModal>
  );
}

export function RetireTaskForm({ task, onClose, onAdd }) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title={`Take ${task.name} off the plan`} submitLabel={ADD} pendingLabel={PENDING} onClose={onClose}
               onSubmit={() => onAdd(taskRetireOps(task.id, reason))}>
      <p className="text-muted m-0">Once the draft is issued it no longer falls due. Its history stays, and it can be put back.</p>
      <Field label="Why" optional help="Shown on the work orders it comes off"><TextArea rows={2} autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </FormModal>
  );
}

export function TaskPackageForm({ task, packages, onClose, onAdd }) {
  const from = task.package?.id || "";
  const [to, setTo] = useState(from);
  return (
    <FormModal title={`Which package ${task.name} is in`} submitLabel={ADD} pendingLabel={PENDING} canSubmit={to !== from}
               missing={to === from ? "Choose another package." : null} onClose={onClose} onSubmit={() => onAdd(taskPackageOps(task.id, from, to))}>
      <Field label="Package" help="A task in no package is done, and raised, on its own">
        <Select value={to} onChange={(e) => setTo(e.target.value)}>
          <option value="">None: done on its own</option>
          {packageOptions(packages)}
        </Select>
      </Field>
    </FormModal>
  );
}

export function ChangePackageForm({ pkg, onClose, onAdd }) {
  return (
    <Loaded title={`Change ${pkg.name}`} what="Couldn't load the package." read={() => getPackage(pkg.id)} onClose={onClose}>
      {(read) => <ChangePackage pkg={read} onClose={onClose} onAdd={onAdd} />}
    </Loaded>
  );
}

function ChangePackage({ pkg, onClose, onAdd }) {
  const [form, setForm] = useState(() => initialForm(pkg));
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const fixed = !!pkg.parent || form.timing === "fixed";
  const hours = form.how.unit === "hours";
  const problem = formProblem(form, pkg);
  const ops = problem ? [] : packageEditOps(pkg, form);
  const missing = problem || (ops.length ? null : "Nothing changed yet.");
  const preview = problem || hours ? null : previewFor(form.how, { from: today(), anchor: pkg.cadence?.anchor || today(), fixed });
  const dates = usePreview(preview);
  const step = cadenceOf(form.how);
  return (
    <FormModal title={`Change ${pkg.name}`} submitLabel={ADD} pendingLabel={PENDING} canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={() => onAdd(ops)}>
      <Field label="Name" text={form.name}><TextInput value={form.name} onChange={set("name")} /></Field>
      <HowOften value={form.how} onChange={(how) => setForm({ ...form, how })} units={unitsFor(pkg)} patterns={fixed && !hours} problem={problem}
                preview={preview} datesNote={hours ? HOURS_PACKAGE_NOTE : ""} />
      {!pkg.parent && (
        <CountsFrom value={countsOfTiming(form.timing)} onChange={(v) => setForm({ ...form, timing: timingOfCounts(v) })}
                    example={problem ? "" : countsExample({ value: countsOfTiming(form.timing), every: step.every, unit: step.unit, today: today(),
                      plan: hours ? planOfMeter(pkg.cadence?.by_hours, step.every) : null, planned: dates.dates })} />
      )}
      <Field label="Trade" optional><TextInput value={form.trade} onChange={set("trade")} /></Field>
    </FormModal>
  );
}

export function RetirePackageForm({ pkg, onClose, onAdd }) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title={`Take ${pkg.name} off the plan`} submitLabel={ADD} pendingLabel={PENDING} onClose={onClose}
               onSubmit={() => onAdd([{ do: "packages.retire", args: { package_id: pkg.id, ...(reason.trim() ? { reason: reason.trim() } : {}) } }])}>
      <p className="text-muted m-0">{pkg.tasks ? "Its tasks stay in the plan, and go back to being done on their own." : "It holds no tasks."}</p>
      <Field label="Why" optional><TextArea rows={2} autoFocus value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
    </FormModal>
  );
}
