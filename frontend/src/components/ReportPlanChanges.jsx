import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  getFailureModeTasks, getMaintenancePosition, getPositionRcm, getRcmOptions, makeReportPlanChange, proposeReportPlanChange,
  withdrawReportPlanChange,
} from "../api.js";
import { explorerPath } from "../assetTree.js";
import { saveErrorText } from "../confirm.js";
import { explorerCmms } from "../explorerTabs.js";
import { formFromTask } from "../howOften.js";
import { SHORT_TEXT, tooLong } from "../maintenanceText.js";
import { newRcmHow, rcmHowProblem, takesFirstDate } from "../rcmHowOften.js";
import {
  PLAN_KINDS, freeActions, modeInRcm, planActions, planOutcome, planWas, planWho, proposalBody, proposalChange, proposalWhy, taskKinds,
  taskOption,
} from "../reportPlan.js";
import { workspaceToday } from "../workspaceDate.js";
import DecisionModal from "./DecisionModal.jsx";
import { RcmHowOftenFields } from "./RcmHowOften.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import { useTaskChange } from "./TaskChange.jsx";
import Panel from "./Panel.jsx";
import Button from "./ui/Button.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";
import Chip from "./ui/Chip.jsx";
import { Radio, Select, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import Section from "./ui/Section.jsx";
import "./ReportPlanChanges.css";

// The corrective actions on a failure report that change the maintenance plan, under its other actions:
// each says what it would change, now and after; Make the change does it (asking about the task's package
// and open work orders first, TaskChange.jsx); then it says what came of it. "Propose a change…" adds one.
//
//   report     the report as the server has it (its actions carry `plan`)
//   editable   whether this person can change it
//   onSaved    (the report as it is now, what to say, whether a change was added) after a change
export default function ReportPlanChanges({ report, editable, busy = false, onSaved }) {
  const change = useTaskChange();
  const [adding, setAdding] = useState(false);
  const [working, setWorking] = useState(null);
  const [failed, setFailed] = useState(null); // {id, text}
  const rows = planActions(report);
  // The plan is for an account with maintenance; one with the tree and its reports alone, or whose plan
  // ended, reads them.
  const viewOnly = useViewOnly();
  const can = editable && explorerCmms() && !viewOnly;
  if (!rows.length && !can) return null;
  const act = async (id, work, said) => {
    setWorking(id);
    setFailed(null);
    try {
      onSaved(await work(), said);
    } catch (e) {
      if (!e.cancelled) setFailed({ id, text: saveErrorText(e, { offline: navigator.onLine === false }) });
    }
    setWorking(null);
  };
  const make = (a) => {
    const w = planWas(a.plan);
    const ask = {
      title: "Make this change to the plan?", body: `${w.about}. Now: ${w.now}. After: ${w.after}.`,
      withFigures: a.plan.kind === "interval" ? w.about : undefined, // the figures say how often, now and after
      confirmLabel: "Make the change", pendingLabel: "Making the change…", destructive: false,
    };
    act(a.id, () => change({ change: a.plan.change, ask, run: () => makeReportPlanChange(report.id, a.id) }), "Changed the plan.");
  };
  const back = (a) => act(a.id, () => withdrawReportPlanChange(report.id, a.id), "Took the change back. The action stays.");
  return (
    <Section title="Changes to the plan" className="ruled" count={rows.length || null}
             action={can ? { label: "Propose a change…", onClick: () => setAdding(true), disabled: busy } : null}>
      {rows.length === 0 && <p className="field-help m-0">When the fix is to do a task more often, add one or decide the failure mode again, propose it here.</p>}
      {rows.length > 0 && (
        <ul className="rp-list stack" aria-label="Changes to the plan">
          {rows.map((a) => (
            <PlanChange key={a.id} action={a} position={report.position} can={can && a.status === "open"} busy={busy || working === a.id}
                        error={failed?.id === a.id ? failed.text : null} onMake={() => make(a)} onBack={() => back(a)} />
          ))}
        </ul>
      )}
      {adding && <ProposeChange report={report} onClose={() => setAdding(false)} onDone={(view) => { setAdding(false); onSaved(view, "Proposed the change.", true); }} />}
    </Section>
  );
}

function PlanChange({ action, position, can, busy, error, onMake, onBack }) {
  const { plan } = action;
  const w = planWas(plan);
  const made = plan.state === "made";
  const open = (id) => explorerPath("positions", { sel: position?.id, tab: "maintenance", mtask: id });
  return (
    <li className="rp-change stack">
      <div className="cluster">
        <strong className="wrap-anywhere">{w.about}</strong>
        <Chip tone={made ? "success" : "accent"}>{made ? "Made" : "Proposed"}</Chip>
        <span className="text-muted sm">{planWho(plan)}</span>
      </div>
      {action.what !== `${plan.about?.name}: ${plan.to}` && <p className="m-0 wrap-anywhere">{action.what}</p>}
      <Panel.Facts label={`The change to ${w.about}`} facts={[
        { key: "now", label: made ? "Before" : "Now", value: w.now },
        { key: "after", label: made ? "Changed to" : "After", value: w.after },
        ...planOutcome(plan).map((t) => ({
          key: t.id, label: "Since", value: <>{t.name && <><Link to={open(t.id)}>{t.name}</Link>: </>}{t.text}</>,
        })),
      ]} />
      {plan.gone && <Callout tone="warning" role={null} className="m-0">What this was about isn&apos;t in the plan any more.</Callout>}
      {error && <InlineError>{error}</InlineError>}
      {can && !made && (
        <div className="cluster">
          {!plan.gone && <Button size="sm" disabled={busy} aria-label={`Make the change to ${w.about}`} onClick={onMake}>Make the change…</Button>}
          <Button variant="secondary" size="sm" disabled={busy} aria-label={`Take back the change to ${w.about}`} onClick={onBack}>Take it back</Button>
        </div>
      )}
    </li>
  );
}

function ProposeChange({ report, onClose, onDone }) {
  const mode = report.failure_mode;
  const [kind, setKind] = useState("interval");
  const [read, setRead] = useState(null); // {tasks, mode, options} once read
  const [taskId, setTaskId] = useState("");
  const [how, setHow] = useState(null);
  const [name, setName] = useState("");
  const [outcome, setOutcome] = useState("");
  const [first, setFirst] = useState("");
  const [actionId, setActionId] = useState("");
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const [deciding, setDeciding] = useState(false);
  const today = workspaceToday();
  const pid = report.position?.id;
  const modeAt = mode?.on?.id || pid;
  useEffect(() => {
    let live = true;
    const tasks = mode ? getFailureModeTasks(mode.id).then((x) => [...(x.tasks || []), ...(x.available || [])])
      : getMaintenancePosition(pid).then((x) => x.tasks || []);
    const full = mode ? Promise.all([getPositionRcm(modeAt, "this"), getRcmOptions()]).then(([rcm, options]) => ({ mode: modeInRcm(rcm, mode.id), options })) : Promise.resolve({});
    Promise.all([tasks, full]).then(([t, f]) => {
      if (!live) return;
      setRead({ tasks: t, ...f });
      if (t.length === 1) { setTaskId(t[0].id); setHow(formFromTask(t[0])); }
    }, (e) => live && setRead({ tasks: [], failed: saveErrorText(e, { what: "read its tasks", offline: navigator.onLine === false }) }));
    return () => { live = false; };
  }, [mode, modeAt, pid]);
  const free = useMemo(() => freeActions(report), [report]);
  const task = (read?.tasks || []).find((t) => t.id === taskId) || null;
  const kinds = taskKinds(read?.mode);
  const pick = (k) => {
    setKind(k);
    setHow(k === "task" ? newRcmHow(null) : task ? formFromTask(task) : null);
  };
  const why = read ? proposalWhy({ kind, taskId, how, name, outcome }) : "Reading its tasks…";
  const send = (answer = null) => proposeReportPlanChange(report.id, proposalBody(
    proposalChange({ kind, task, modeId: mode?.id, how, name, outcome, answer, first }, today), { actionId, owner, due }));

  // A decision is made in the same dialog as on the RCM tab; only it's proposed, not saved.
  if (deciding && read?.mode && read.options) {
    return (
      <DecisionModal options={read.options} mode={read.mode} limits submitLabel="Propose it" onClose={() => setDeciding(false)}
                     onSave={async ({ hidden, consequence, decision }) => onDone(await send({
                       ...(hidden !== undefined ? { hidden } : {}), ...(consequence !== undefined ? { consequence } : {}), decision }))} />
    );
  }
  return (
    <FormModal title="Propose a change to the plan" submitLabel={kind === "decision" ? "Decide…" : "Propose it"} pendingLabel="Saving…"
               onClose={onClose} canSubmit={!why && !tooLong(name) && !tooLong(owner)} missing={why || ""}
               note="Nothing in the plan changes until the change is made from the report."
               onSubmit={async () => { if (kind === "decision") setDeciding(true); else onDone(await send()); }}>
      {({ busy }) => (
        <>
          <Field label="What changes" as="fieldset" hint={mode ? null : "A new task or decision answers a failure mode. Name it on the report first (Edit…)."}>
            {PLAN_KINDS.map((k) => (
              <Radio key={k.id} name="rp-kind" value={k.id} checked={kind === k.id} disabled={busy || (k.id !== "interval" && !read?.mode)}
                     onChange={() => pick(k.id)} label={k.label} />
            ))}
          </Field>
          {!read && <Loading />}
          {read?.failed && <InlineError>{read.failed}</InlineError>}
          {read && kind === "interval" && (
            <Field label="Task" hint={read.tasks.length ? null : "There's no task here to change. Add one instead."}>
              <Select value={taskId} disabled={busy} onChange={(e) => {
                const t = read.tasks.find((x) => x.id === e.target.value);
                setTaskId(e.target.value);
                setHow(t ? formFromTask(t) : null);
              }}>
                <option value="">Choose a task</option>
                {read.tasks.map((t) => <option key={t.id} value={t.id}>{taskOption(t)}</option>)}
              </Select>
            </Field>
          )}
          {read && kind === "task" && (
            <>
              <Field label="Kind of task">
                <Select value={outcome} disabled={busy} onChange={(e) => setOutcome(e.target.value)}>
                  <option value="">Choose</option>
                  {kinds.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
                </Select>
              </Field>
              <Field label="What's done" text={name} max={SHORT_TEXT}>
                <TextInput value={name} disabled={busy} placeholder="e.g. Look for a leak at the seal" onChange={(e) => setName(e.target.value)} />
              </Field>
            </>
          )}
          {how && kind !== "decision" && (
            <RcmHowOftenFields value={how} onChange={setHow} task={kind === "interval" ? task : null} positionId={pid} first={kind === "task" ? first : ""}
                               disabled={busy} problem={kind === "interval" || how.every ? rcmHowProblem(how) : null} />
          )}
          {how && kind === "task" && takesFirstDate(how) && (
            <Field label="First due (optional)"><DateInput value={first} disabled={busy} onChange={(e) => setFirst(e.target.value)} /></Field>
          )}
          {free.length > 0 && (
            <Field label="Corrective action">
              <Select value={actionId} disabled={busy} onChange={(e) => setActionId(e.target.value)}>
                <option value="">Add a new one</option>
                {free.map((a) => <option key={a.id} value={a.id}>{a.what}</option>)}
              </Select>
            </Field>
          )}
          {!actionId && (
            <div className="fr-modal-row">
              <Field label="Owner (optional)" text={owner} max={SHORT_TEXT}>
                <TextInput value={owner} disabled={busy} placeholder="A name" onChange={(e) => setOwner(e.target.value)} />
              </Field>
              <Field label="Due (optional)"><DateInput value={due} disabled={busy} onChange={(e) => setDue(e.target.value)} /></Field>
            </div>
          )}
        </>
      )}
    </FormModal>
  );
}
