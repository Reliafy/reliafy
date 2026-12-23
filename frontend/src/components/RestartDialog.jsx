import { useEffect, useState } from "react";
import { restartSchedule } from "../api.js";
import usePreview from "../usePreview.js";
import { today } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import Field from "./ui/Field.jsx";
import Section from "./ui/Section.jsx";
import Callout from "./ui/Callout.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Loading from "./ui/Loading.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import RestartRows, { OpenJobs } from "./RestartRows.jsx";
import {
  chooseVisit, restartBody, restartForm, restartProblem, restNotes, stepOptions, stillOffered, tickCancel,
} from "../restarts.js";

// Restart by hand: a task, a package (at a step of its rhythm) or everything on a position and
// inside it, counting again from a day or a reading, with a reason. What moves shows as the form
// changes, before anything is saved.
//
//   kind     "task" | "package" | "position"
//   record   {id, name}
//   unit     the counter's unit when it can restart from a reading ("h"), else null
//   steps    a package's rhythm (its read's `steps`), to pick the visit it restarts at
//   onDone(result)  after it's saved
const TITLES = { task: "Restart", package: "Restart", position: "Restart everything on" };
const WHAT = {
  task: "It counts again from here. It isn't recorded as done: its history says it was restarted, and why.",
  package: "Its visits count again from here. Nothing is recorded as done: its history says it was restarted, and why.",
  position: "Every planned task and package here and inside it counts again from this day, except tasks set to keep their dates. Nothing is recorded as done.",
};
const BY = [{ value: "day", label: "A day" }, { value: "reading", label: "A reading" }];

export default function RestartDialog({ kind, record, unit = null, steps = null, onClose, onDone }) {
  const now = today();
  const [f, setF] = useState(() => restartForm(now));
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const visits = kind === "package" ? stepOptions(steps) : [];
  const problem = restartProblem(f);
  const ready = !restartProblem(f, { reasonNeeded: false });
  // The reason isn't part of what's asked again as it's typed: it moves nothing.
  const { shown, error, waiting } = usePreview(restartSchedule, ready ? restartBody(kind, record.id, { ...f, reason: "" }, { preview: true }) : null);
  useEffect(() => {
    if (shown) setF((x) => ({ ...x, cancel: stillOffered({ ...x, also_did: [] }, shown).cancel }));
  }, [shown]);
  const notes = restNotes(shown);
  return (
    <FormModal title={`${TITLES[kind]} ${record.name}`} submitLabel="Restart" pendingLabel="Restarting…" onClose={onClose}
               canSubmit={!problem && !error} missing={problem}
               onSubmit={async () => onDone(await restartSchedule(restartBody(kind, record.id, f)))}>
      <p className="text-muted m-0">{WHAT[kind]}</p>
      {unit && (
        <Field label="Count from">
          <ChoiceChips label="Count from" options={BY} value={f.by} onChange={(by) => set({ by })} />
        </Field>
      )}
      {f.by === "reading" ? (
        <Field label="Reading" help="On the running total, which goes on past a meter that's been replaced.">
          <QuantityInput label="Reading" type="text" chars={8} suffix={unit} value={f.reading} onChange={(reading) => set({ reading })} autoFocus />
        </Field>
      ) : (
        <Field label={unit ? "Day" : "Count from"}>
          <DateInput value={f.on} max={now} onChange={(e) => set({ on: e.target.value })} />
        </Field>
      )}
      {visits.length > 0 && (
        <Field label="Start with" help="The first visit after the restart. The rest follow in order.">
          <Select value={f.step} onChange={(e) => set({ step: e.target.value })}>
            {visits.map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}
          </Select>
        </Field>
      )}
      <Field label="Why" help="For example, the compressor was swapped by a contractor.">
        <TextInput value={f.reason} onChange={(e) => set({ reason: e.target.value })} />
      </Field>
      {error ? <Callout tone="danger">{error.message}</Callout>
        : ready && !shown ? <Loading label="Working out what moves…" /> : null}
      {ready && shown && !error && (
        <Section title="What moves" count={shown.restarted.length > 1 ? shown.restarted.length : null}
                 aside={waiting ? <span className="text-muted sm" role="status">Working out what moves…</span> : null}>
          <RestartRows rows={shown.restarted} choices={f.choices} onChoice={(id, v) => setF((x) => chooseVisit(x, id, v))} />
          {notes.map((t) => <p key={t} className="text-muted sm m-0">{t}</p>)}
        </Section>
      )}
      {ready && shown && !error && <OpenJobs jobs={shown.open_jobs} cancel={f.cancel} onTick={(job, on) => setF((x) => tickCancel(x, job, on))} />}
    </FormModal>
  );
}
