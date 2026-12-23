import { useCallback, useEffect, useState } from "react";
import { getTaskRestarts, setTaskRestarts } from "../api.js";
import Section from "./ui/Section.jsx";
import Fold from "./ui/Fold.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import Button from "./ui/Button.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import ListSearch from "./ListSearch.jsx";
import LoadFailed from "./LoadFailed.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import { Checkbox, Radio } from "./ui/Controls.jsx";
import RestartDialog from "./RestartDialog.jsx";
import { LEFT_OUT, LINK_KINDS, linkChoices, linksBody, linksForm, linksProblem, linksSentence } from "../restarts.js";

// "Restarts" in the task pane: what finishing the task restarts (Change…), what its own dates count
// from when it was restarted, Restart… by hand, and its history. Each is saved on its own, not with
// the pane's Save: `onChanged()` after the links change, `onRestarted()` after a restart.
export default function TaskRestarts({ task, disabled = false, onChanged, onRestarted }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(null); // "links" | "restart"
  const load = useCallback(() => {
    setError(null);
    getTaskRestarts(task.id).then(setData).catch(setError);
  }, [task.id]);
  useEffect(() => { setData(null); load(); }, [load]);
  const live = !task.retired;
  const off = !!useViewOnly() || disabled;
  return (
    <Section title="Restarts" className="ruled mt-sec"
             tip="A big job can make smaller ones count again: an overhaul restarts the inspection, so it isn't due a month later."
             action={live && data ? { label: "Change…", quiet: true, disabled: off, onClick: () => setOpen("links"), ariaLabel: "Change what finishing it restarts" } : null}>
      {error ? <LoadFailed what="Couldn't load what it restarts." error={error} onRetry={load} />
        : !data ? <Loading label="Loading what it restarts…" />
          : (
            <div className="stack gap-2">
              <p className="m-0">{linksSentence(data)}</p>
              {data.restart && <p className="m-0">{data.restart.words}.{data.restart.visits ? ` ${data.restart.visits.words}` : ""}</p>}
              {live && !task.on_event && !data.task.in_design && (
                <div className="actions">
                  <Button variant="secondary" size="sm" disabled={off} onClick={() => setOpen("restart")}>Restart…</Button>
                </div>
              )}
              {data.history.length > 0 && (
                <Fold title="History of restarts" summary={data.history[0].words}><RestartHistory rows={data.history} /></Fold>
              )}
            </div>
          )}
      {open === "links" && (
        <RestartLinksDialog data={data} onClose={() => setOpen(null)}
                            onDone={(fresh) => { setData(fresh); setOpen(null); onChanged?.(); }} />
      )}
      {open === "restart" && (
        <RestartDialog kind="task" record={task} unit={task.by_use ? counterUnit(task) : null} onClose={() => setOpen(null)}
                       onDone={() => { setOpen(null); load(); onRestarted?.(); }} />
      )}
    </Section>
  );
}

const counterUnit = (task) => {
  const unit = (task.limits || []).find((l) => l.counter)?.counter.unit || task.unit;
  return unit === "hours" ? "h" : unit;
};

// What restarted a task or a package, and the jobs that did it without being raised for it, newest first.
export function RestartHistory({ rows }) {
  return (
    <ul className="maint-list">
      {rows.map((h, i) => <li key={`${h.on}-${h.kind}-${i}`}>{h.words}.</li>)}
    </ul>
  );
}

function RestartLinksDialog({ data, onClose, onDone }) {
  const [f, setF] = useState(() => linksForm(data));
  const [find, setFind] = useState("");
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const problem = linksProblem(f);
  const { packages, tasks } = linkChoices(data, find);
  const total = data.candidates.packages.length + data.candidates.tasks.length;
  const kinds = LINK_KINDS.filter((k) => k.value !== "everything" || data.asset)
    .map((k) => (k.value === "everything" ? { ...k, label: `Everything on ${data.asset.name}` } : k));
  const group = (label, rows) => rows.length > 0 && (
    <Field as="fieldset" label={label}>
      <div className="stack gap-1">
        {rows.map((r) => (
          <Checkbox key={r.key} checked={f.picked.includes(r.key)}
                    onChange={(e) => set({ picked: e.target.checked ? [...f.picked, r.key] : f.picked.filter((k) => k !== r.key) })}
                    label={<>
                      {r.name}{r.meta && <span className="text-muted sm"> · {r.meta}</span>}
                      {r.note && <><br /><span className="text-muted sm">{r.note}</span></>}
                    </>} />
        ))}
      </div>
    </Field>
  );
  return (
    <FormModal title={`What finishing ${data.task.name} restarts`} submitLabel="Save" onClose={onClose} canSubmit={!problem} missing={problem}
               onSubmit={async () => onDone(await setTaskRestarts(data.task.id, linksBody(f)))}>
      <p className="text-muted m-0">
        They count again from the day it&apos;s done. One step only: what they restart themselves isn&apos;t set off.
      </p>
      <Field as="fieldset" label="It restarts">
        <div className="stack gap-1">
          {kinds.map((k) => (
            <Radio key={k.value} name="restart-what" value={k.value} checked={f.what === k.value} onChange={() => set({ what: k.value })} label={k.label} />
          ))}
        </div>
      </Field>
      {f.what === "links" && (total === 0 && !data.links.length ? <EmptyState inline>No other planned work on this asset yet.</EmptyState> : (
        <>
          {total > 8 && <ListSearch value={find} onChange={setFind} label="Find a task or package" placeholder="Find a task or package" />}
          {group("Packages", packages)}
          {group("Tasks", tasks)}
          {packages.length + tasks.length === 0 && <EmptyState inline>Nothing matches “{find}”.</EmptyState>}
        </>
      ))}
      {f.what === "everything" && <p className="text-muted m-0">Every planned task and package on it and inside it, except {LEFT_OUT}.</p>}
      {f.what !== "none" && (
        <Field as="fieldset" label="Also restart them when">
          <div className="stack gap-1">
            <Checkbox checked={f.onProblem} onChange={(e) => set({ onProblem: e.target.checked })} label="It's done and finds a problem" />
            <Checkbox checked={f.onNotDone} onChange={(e) => set({ onNotDone: e.target.checked })} label="It's marked not done" />
          </div>
        </Field>
      )}
    </FormModal>
  );
}
