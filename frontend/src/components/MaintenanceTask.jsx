import { useEffect, useRef, useState } from "react";
import { CardHeader } from "./ui/Card.jsx";
import { Link, useLocation } from "react-router-dom";
import { noDutyBasis, dutyHref } from "../explorerOperations.js";
import { dayWords, dueCell, nextOf, readingWords } from "../explorerTasks.js";
import {
  createSubjectTask, getFailureModeCosts, getFailureModeIntervalInputs, getStrategyAnalysis, getMaintenancePosition, getSupportFit, getTaskIntervalBasis, getTaskLsa, linkTaskFailureMode, listTradeRates,
  retireMaintenanceTask, setModeResponse, setTaskLastDone, setTradeRate, unlinkTaskFailureMode, updateFailureMode, updateMaintenanceTask,
} from "../api.js";
import { today as workspaceToday } from "./MaintenanceParts.jsx";
import { useSendOnce } from "./ui/useSendOnce.js";
import Field from "./ui/Field.jsx";
import { Checkbox, Select as NativeSelect, TextInput } from "./ui/Controls.jsx";
import Section from "./ui/Section.jsx";
import { PanelFooter, PanelHead } from "./Panel.jsx";
import ApprovalLine from "./approvals/ApprovalLine.jsx";
import Select from "./Select.jsx";
import { formatDate } from "../dates.js";
import LoadFailed from "./LoadFailed.jsx";
import LastWork from "./LastWork.jsx";
import UsualWork from "./UsualWork.jsx";
import Loading from "./ui/Loading.jsx";
import TaskSchedule from "./TaskSchedule.jsx";
import CountsFrom, { LaterNote } from "./CountsFrom.jsx";
import VisitActions from "./VisitMoves.jsx";
import { useRoles } from "../RolesProvider.jsx";
import CounterCheck from "./CounterCheck.jsx";
import CounterOffer from "./CounterOffer.jsx";
import RateBoxes from "./RateBoxes.jsx";
import { byUse, needsCounter, unitKey } from "../addCounter.js";
import TaskExtras from "./TaskExtras.jsx";
import ChecklistField from "./ChecklistField.jsx";
import { checklistBody, checklistForm, checklistSummary, formProblem } from "../checklistAnswers.js";
import QuantityInput from "./ui/QuantityInput.jsx";
import { formFromTask, howOftenProblem, newTaskHow, previewFor, seasonProblem, taskAnchor, taskBody, taskUnitChoices, takesAlso, takesFirstDue, lastDoneChange } from "../howOften.js";
import { countsExample, planOf, planPreview } from "../countsFrom.js";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { costFields, figureText, placeholderFor, RESPONSE_KIND, responseKindOf, responseTrigger, usedText } from "../failureCosts.js";
import { costWords, labourWords, partWords } from "../taskExtras.js";
import { basisLine } from "../intervalBasis.js";
import { triggerBody, triggerState, triggerWhy } from "../taskTrigger.js";
import { taskKey as rcmTaskKey } from "../explorerRcm.js";
import { useTaskChange } from "./TaskChange.jsx";
import { timingChange } from "../taskImpact.js";
import { costWhere, fromRcm, fromText, money, SOURCE_WORDS, typedLabour } from "../lsaTab.js";
import { workedCostLine } from "../taskCosts.js";
import { taskUnits } from "../maintenanceSubjects.js";
import { AGE_NOTE, lengthNote, tooLong } from "../maintenanceText.js";
import { explorerHere } from "../products.js";
import { workspaceCurrency } from "../money.js";
import TaskTwins from "./TaskTwins.jsx";
import TaskRestarts from "./TaskRestarts.jsx";
import PackageLimits from "./PackageLimits.jsx";
import { leftOffText } from "../packageLimits.js";
import { stillToDoText } from "../visitLate.js";
import NeedsBody, { LabourRows, SparesRows, needsTotals, useNeeds } from "./TaskNeeds.jsx";
import { every } from "../taskOptimise.js";
import { restorationBody, restorationForm, restorationProblem, RESTORE_CHOICES } from "../taskRestoration.js";
import { canSupport, COMBINE_HELP, SOURCE_WORD, SUPPORT_HELP, SUPPORT_SOURCES, impactWords, supportBody, supportForm, supportProblem, withFit } from "../taskSupport.js";
import Chip from "./ui/Chip.jsx";
import { formatBound, formatNumber } from "../format.js";
import EmptyState from "./ui/EmptyState.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";

// A task on the Explorer's Maintenance tab, in the panel beside the tree (never a dialog):
// "Add task" (?addtask=<the row>), a task opened from the table (?mtask=<id>), and a failure mode's
// response added from a row's menu (?respond=failure|found&fm=<mode>). It draws the panel's title
// (the task's name), its body and the footer with Save, Cancel and Retire…; TaskSide gives it the
// panel's head (PanelHead props: the spanner, "Task · <where>"; × and Expand are the way out).
//
// In order (Derryn, 23 Nov 2026, "way too confusing"):
//   Kind of task, then What's done (the action alone, "Replace the seal": how it's done is its LSA),
//   then How often (TaskSchedule: "Every [N] [unit]", its next dates and Next due; More scheduling
//   options folded: the second limit, set calendar dates, at shutdowns, when the item is replaced),
//   then its kind's own settings (keeps it on its life; what it leaves the item as), Why it's done,
//   and the optional extras folded: Cost, Labour, Parts (each with a line saying what's set), the
//   rest of What it needs.
//
// A task from an RCM decision: what the RCM owns (its failure modes, why it's done and its kind of
// task, the decision's) is edited only on the RCM tab; here it's one quiet line, "From RCM: <its
// failure modes> · <kind> · Open in RCM ›". A response (a task raised when a failure mode fails, or
// when an inspection finds it: responses.py) has its trigger in place of How often, and a corrective
// one the cost of the failure itself (the failure mode's downtime, its cost an hour, a typed cost).

// The words of each kind: a short name (so the closed picker fits a phone) and the rest as its hint.
const KINDS = [
  { value: "", label: "Routine work", hint: "Lubricate, clean, adjust, inspect" },
  { value: "fixed_interval", label: "Replace at age", hint: "Every … since it was last done" },
  { value: "failure_finding", label: "Check a hidden function", hint: "Failure-finding" },
  { value: "on_condition", label: "Check condition" },
];
export const kindLabel = (outcome) => (KINDS.find((k) => k.value === (outcome || "")) || KINDS[0]).label;

const num = (v) => (v === "" || v == null ? null : Number(v));
const validMoney = (v) => v === "" || (Number.isFinite(Number(v)) && Number(v) >= 0);

// What the form starts from: a task's fields, or blanks for a new one.
function startFrom(task) {
  return {
    name: task?.name || "", interval: task?.interval != null ? String(task.interval) : "", unit: task?.unit || "months",
    how: formFromTask(task),
    outcome: task?.outcome || "", source: task && !fromRcm(task) ? task.source : "manual",
    // Its reference (a manual's section, a standard): `docRef`, as `reference` is the supporting
    // task's reference interval (taskSupport.js), which would otherwise overwrite it.
    docRef: task?.reference || "",
    // Its checklist's lines, and what each asks for when the job is done (checklistAnswers.js).
    checklist: checklistForm(task),
    cost: task?.cost?.typed != null ? String(task.cost.typed) : "",
    visitCost: task?.visit_cost != null ? String(task.visit_cost) : "",
    modes: new Set((task?.failure_modes || []).map((m) => m.id)),
    ...restorationForm(task),
    ...supportForm(task),
    onReplace: task?.on_replace?.set || "",
    // What the next one counts from: the day it was done, or the plan's dates (countsFrom.js).
    countsFrom: task?.counts_from?.value || "done",
    // When it was last done (a plan input the next due date and the forecasts count from).
    lastDone: task?.last_done || "",
    // What raises it besides (or instead of) its interval: a reading past a limit, an event logged
    // (taskTrigger.js). A response's trigger is its failure mode's, never changed here.
    trig: triggerState(task && !responseKindOf(task) ? task : null),
    // A response added here: its failure mode, its labour (hours and trade) and its part.
    respMode: "", hours: "", trade: "", spare: "", spareQty: "1",
    // A corrective response: the cost of the failure itself (the failure mode's own figures).
    fail: { failure_cost: "", downtime_hours: "", downtime_rate: "" },
  };
}

// The form as text, to tell whether anything was changed since it opened (`modes` is a Set).
const formText = (f) => JSON.stringify({ ...f, modes: [...f.modes].sort() });

// When the item is replaced: restart the schedule or keep it (backend/maintenance/restart.py). Short
// words; "" is the default, named ("Restart (default)"), with why in the field's help.
function onReplaceOptions(task) {
  const d = task?.on_replace;
  const word = (v) => (v === "restart" ? "Restart" : "Keep");
  return [
    { value: "", label: d ? `${word(d.default)} (default)` : "Default" },
    { value: "restart", label: "Restart" },
    { value: "keep", label: "Keep" },
  ];
}

// When a saved task is next due, the same as its Next due cell in the table (Derryn, 23 Nov 2026:
// blank when we don't know, never a date from today or from running 24 h a day): one plain line.
// By use with nothing to count it: a counter can be added there and then (`onCounter`).
function DueBasis({ task, positionId = null, root = null, onCounter = null, rows = null }) {
  const n = nextOf(task);
  const unit = positionId && onCounter ? needsCounter(task) : null;
  if (unit) {
    return <CounterOffer unit={unit} position={{ id: positionId, name: task.subject.name }} rows={rows} inForm onAdded={onCounter}
                         lead={<><strong>Next due:</strong> not known. No {unit} counter on {task.subject.name} yet.</>} />;
  }
  const c = dueCell(n);
  const byUse = (task.limits || []).find((l) => l.basis);
  const noDuty = byUse && noDutyBasis(byUse.basis) && positionId;
  return (
    <p className="field-help mt-due-line" role="note">
      <strong>Next due:</strong>{" "}
      {n.on ? <span className={n.overdue ? "pk-overdue" : undefined}>{c.words}{n.overdue ? " · overdue" : ""}</span>
        : n.at_reading != null ? c.words : n.counted ? `${dayWords(n.counted)}, counted from the day it was added` : "not known"}
      {n.on && n.at_reading != null ? ` (${readingWords(n)})` : ""}
      {n.on && n.at_reading == null && byUse ? `, or sooner if ${["hours", "h"].includes(byUse.counter?.unit || task.unit) ? "the hours get" : "the meter gets"} there first` : ""}
      {!n.on && n.why ? ` (${n.why.charAt(0).toLowerCase()}${n.why.slice(1)})` : ""}.
      {noDuty ? <> <Link to={dutyHref(positionId, root)}>Set a duty</Link>.</> : null}
      {task.left_off ? ` ${leftOffText(task)}` : null}
      {stillToDoText(task) ? ` ${stillToDoText(task)}` : null}
    </p>
  );
}

// The counters on a position, by unit ("hours", "km"): which units of use its tasks can count.
const counterUnits = (pos) => (pos?.measurements || []).filter((p) => p.kind === "counter").map((p) => p.unit);

export default function MaintenanceTask({ row, taskId = null, taskName = "", head = null, headingRef = null, uses = null, onBack, onDone,
  onChanged = null, onOptimise = null, needsOpen = false, section = null, respond = null, dirtyRef = null, rows = null }) {
  const location = useLocation();
  const change = useTaskChange(); // a new timing, or retiring it, asks about its package and open work orders
  // Reliafy Maintenance's operators (the roles' check): "All dates in a window" is theirs (SUP-SCH-01).
  const operator = !!useRoles()?.has?.maintenance;
  const adding = !taskId;
  const [loaded, setLoaded] = useState({ key: null, task: null, data: null, modes: [], counters: [], costs: null, error: null });
  // The extras' fold-outs: Cost, Labour, Parts, Tools and method (and a corrective response's failure
  // cost); `section` (a sub-item clicked in the tree, ?msec=) opens one, ?needs=1 Tools and method.
  const [folds, setFolds] = useState(() => ({ ...(section ? { [section]: true } : {}), ...(needsOpen ? { needs: true } : {}) }));
  const foldRefs = { cost: useRef(null), labour: useRef(null), parts: useRef(null), needs: useRef(null) };
  const [f, setF] = useState(() => startFrom(null));
  const [rates, setRates] = useState({});
  const [attempt, setAttempt] = useState(0); // Try again after a failed load
  // A new task's How often starts empty: its reason stays a muted line beside the greyed button
  // (Reason.md) until the user edits it or tries to send (Enter in a field), never red at once.
  const [tried, setTried] = useState(false);
  const [howEdited, setHowEdited] = useState(false);
  const opened = useRef(null); // the form as it opened (formText)
  const key = `${row.key}:${taskId || (respond ? `resp:${respond.kind}:${respond.mode || ""}` : "new")}`;

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const data = taskId ? await getTaskLsa(taskId) : null;
        const task = data ? data.task : null;
        // A position's failure modes (to say which the task prevents) and its counters (the units it can count).
        const posId = task ? (task.subject?.kind === "position" ? task.subject.id : null) : (row.type === "pos" ? row.key : null);
        const pos = posId ? await getMaintenancePosition(posId) : null;
        const modeId = task ? responseKindOf(task) && task.trigger.failure_mode_id : respond?.kind === "failure" ? respond.mode : null;
        const costs = modeId && responseKindOf(task || { trigger: { kind: respond?.kind } }) === "failure"
          ? await getFailureModeCosts(modeId).catch(() => null) : null;
        if (!live) return;
        setLoaded({ key, task, data, modes: pos?.failure_modes || [], counters: counterUnits(pos), costs, error: null });
        const start = startFrom(task);
        if (!task && !respond) start.how = newTaskHow(counterUnits(pos));
        if (respond && !task) start.respMode = respond.mode || (pos?.failure_modes || [])[0]?.id || "";
        if (costs?.own) start.fail = Object.fromEntries(Object.entries(costs.own).map(([k, v]) => [k, v == null ? "" : String(v)]));
        setF(start);
        setRates({});
        opened.current = formText(start);
      } catch (e) {
        if (live) setLoaded({ key, task: null, data: null, modes: [], counters: [], costs: null, error: e });
      }
    })();
    return () => { live = false; };
  }, [key, attempt]); // eslint-disable-line react-hooks/exhaustive-deps

  const task = loaded.key === key ? loaded.task : null;
  const needs = useNeeds(loaded.key === key ? loaded.data : null);
  useEffect(() => {
    if (!needsOpen) return;
    setFolds((x) => ({ ...x, needs: true }));
    if (needs.ready) setTimeout(() => foldRefs.needs.current?.scrollIntoView({ block: "start" }), 0);
  }, [needsOpen, needs.ready]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!section) return;
    setFolds((x) => ({ ...x, [section]: true }));
    if (needs.ready) setTimeout(() => foldRefs[section]?.current?.scrollIntoView({ block: "start" }), 0);
  }, [section, needs.ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const ready = loaded.key === key && !loaded.error;
  const rcm = !!task && fromRcm(task);
  // A response: "failure" (corrective) or "found" (follow-on), saved or being added.
  const resp = task ? responseKindOf(task) : respond?.kind || null;
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  // How often: interval and unit mirror it, for what reads them (its restoration fields).
  const setHow = (how) => { setHowEdited(true); setF((x) => ({ ...x, how, interval: how.every, unit: how.unit })); };
  const flip = (id) => setF((x) => { const m = new Set(x.modes); if (m.has(id)) m.delete(id); else m.add(id); return { ...x, modes: m }; });
  const missing = task?.cost?.lsa?.missing_rates?.filter((t) => t !== "no trade") || [];
  const restoreProblem = !resp && f.outcome === "fixed_interval" && !f.supporting ? restorationProblem(f) : null;
  const supportable = !resp && canSupport(f.outcome);
  const supportIssue = supportable ? supportProblem(f) : null;
  const eventOnly = !resp && f.trig.mode === "event" && !f.trig.withInterval;
  const howProblem = resp || eventOnly ? null : howOftenProblem(f.how) || seasonProblem(f.how);
  const trigProblem = resp ? "" : triggerWhy(f.trig);
  const failProblem = Object.values(f.fail).every(validMoney) ? null : "Enter the failure's figures as numbers, 0 or more.";
  const respProblem = resp && adding ? (!f.respMode ? "Pick the failure mode it answers." : !validMoney(f.hours) ? "Enter the hours, 0 or more." : null)
    : adding && !validMoney(f.hours) ? "Enter the labour hours, 0 or more." : null;
  const viewOnly = useViewOnly();
  const can = !viewOnly && ready && !formProblem(f.checklist) && !!f.name.trim() && !tooLong(f.name) && !howProblem && validMoney(f.cost) && validMoney(f.visitCost)
    && Object.values(rates).every(validMoney) && !restoreProblem && !supportIssue && !failProblem && !respProblem && !trigProblem;
  const subject = { kind: row.type === "loc" ? "location" : "position", id: row.key, name: row.ref?.name };
  // Why the greyed button is greyed, beside it: the first thing to do, in the field's own words.
  const why = viewOnly || !ready || can ? viewOnly : [!f.name.trim() ? "Type what's done first." : null, formProblem(f.checklist) || null, howProblem, trigProblem, restoreProblem,
    supportIssue, failProblem, respProblem].find(Boolean) || (tooLong(f.name) ? "Shorten what's done first." : "Enter the costs as numbers, 0 or more.");
  // A task on an interval says what its next one counts from; one at shutdowns or raised by an event counts
  // from the day done, and a pattern has its own dates (plan_dates.py).
  const countsChoice = !resp && !eventOnly && takesAlso(f.how) && (adding || !!task?.counts_from?.choice);
  const howShown = adding && !tried && !howEdited ? null : howProblem;

  // The failure's own figures, when changed (on the failure mode: failure_costs.py).
  const saveFailCost = async (modeId) => {
    const own = loaded.costs?.own || {};
    const body = {};
    for (const [k, v] of Object.entries(f.fail)) if ((own[k] ?? null) !== num(v)) body[k] = num(v);
    if (modeId && Object.keys(body).length) await updateFailureMode(modeId, body);
  };

  // Changed and not saved, for the Explorer to ask before leaving it (`dirtyRef`): what's typed against
  // what it opened with, its labour, parts and tools included.
  const changed = ready && opened.current != null && (formText(f) !== opened.current
    || Object.values(rates).some((v) => v !== "") || (!adding && Object.keys(needs.body()).length > 0));
  useEffect(() => { if (dirtyRef) dirtyRef.current = changed; }, [dirtyRef, changed]);
  useEffect(() => () => { if (dirtyRef) dirtyRef.current = false; }, [dirtyRef]);

  // Its visit deferred, skipped or put back: the task's own dates read again, what's typed kept.
  const refreshDue = async () => {
    onChanged?.();
    const { task: fresh } = await getTaskLsa(task.id);
    setLoaded((x) => (x.key === key ? { ...x, task: fresh } : x));
  };

  const send = useSendOnce(async () => {
    for (const [trade, rate] of Object.entries(rates)) if (rate !== "") await setTradeRate(trade, Number(rate));
    if (resp && adding) {
      // A failure mode's response (responses.py): made with what's done, its labour, cost and part.
      const made = await setModeResponse(f.respMode, resp, {
        name: f.name.trim(),
        labour: typedLabour(f.hours, f.trade) || [],
        cost: num(f.cost),
        spares: f.spare.trim() ? [{ name: f.spare.trim(), qty: Number(f.spareQty) || 1 }] : [],
      });
      if (resp === "failure") await saveFailCost(f.respMode);
      return () => onDone(`Added ${made?.name || f.name.trim()}.`, made?.id || null);
    }
    const ids = [...f.modes];
    const how = resp ? {} : taskBody(f.how, taskAnchor(task, workspaceToday(), f.how));
    // Its trigger, when changed (a response's is its failure mode's, never changed here).
    const trigNow = resp ? null : triggerBody(f.trig);
    const trigChanged = !resp && JSON.stringify(trigNow) !== JSON.stringify(triggerBody(triggerState(task)));
    // What the RCM owns (its kind of task) isn't sent for an RCM task, nor a response's (its trigger says it).
    const fields = { name: f.name.trim(), ...how, ...(rcm || resp ? {} : { outcome: f.outcome || null }) };
    const needed = adding ? {} : needs.body();
    if (adding) {
      const made = await createSubjectTask(subject, {
        ...fields, also_interval: how.also_interval || null, rule: how.rule || null, source: f.source, reference: f.docRef,
        ...(f.checklist.rows.length ? { checklist: checklistBody(f.checklist) } : {}),
        ...(ids.length && subject.kind === "position" ? { failure_mode_ids: ids } : {}),
        ...(countsChoice && f.countsFrom === "plan" ? { counts_from: "plan" } : {}),
      });
      if (f.cost !== "") await updateMaintenanceTask(made.id, { cost: Number(f.cost) });
      // The labour typed in its Labour boxes: kept as its LSA labour (PLN-HND-01: it used to be dropped).
      const labour = typedLabour(f.hours, f.trade);
      if (labour) await updateMaintenanceTask(made.id, { resources: { labour } });
      if (how.season || how.excluding) await updateMaintenanceTask(made.id, { season: how.season, excluding: how.excluding });
      const extra = restorationBody(null, f);
      if (Object.keys(extra).length) await updateMaintenanceTask(made.id, extra);
      // Keeps it on its life: after its failure modes are linked (it supports only modes it serves).
      const sup = supportable ? supportBody(null, f, { modes: subject.kind === "position" ? ids : [], unit: f.unit }) : {};
      if (Object.keys(sup).length) await updateMaintenanceTask(made.id, sup);
      // By use, on a position nothing counts in its unit: no date until something does, so it's asked now.
      const uncounted = subject.kind === "position" ? needsCounter(made) : null;
      return () => {
        if (!uncounted) { onDone(`Added ${made.name}.`, made.id); return; }
        opened.current = formText(f); // saved: leaving asks nothing
        setCounterCheck({ taskId: made.id, name: made.name, unit: uncounted });
        onChanged?.();
      };
    }
    const edit = {
      ...fields, ...needed, ...(rcm || resp ? {} : { source: f.source, reference: f.docRef }),
      ...(trigChanged ? { trigger: trigNow } : {}),
      ...(JSON.stringify(f.checklist) !== JSON.stringify(checklistForm(task)) ? { checklist: checklistBody(f.checklist, task) } : {}),
      ...((task.cost?.typed ?? null) !== num(f.cost) ? { cost: num(f.cost) } : {}),
      ...(!task.package && (task.visit_cost ?? null) !== num(f.visitCost) ? { visit_cost: num(f.visitCost) } : {}),
    };
    // What the next one counts from is saved further down, and asked about here with the rest.
    const counts = countsChoice && f.countsFrom !== task.counts_from.value ? { counts_from: f.countsFrom } : {};
    await change({ change: timingChange(task.id, { ...edit, ...counts }, task), run: () => updateMaintenanceTask(task.id, edit) });
    if (resp === "failure") await saveFailCost(task.trigger.failure_mode_id);
    // Last done, when changed (PLN-HND-01): the next due date and the forecasts count from it.
    const lastDone = resp ? null : lastDoneChange(task, f.lastDone);
    if (lastDone) await setTaskLastDone(task.id, lastDone);
    if (resp) {
      return () => onDone(`Saved ${f.name.trim()}.`, task.id);
    }
    // What it leaves the item as, how it's counted, its age at a shutdown: after its kind is saved.
    const extra = restorationBody(task, f);
    if (Object.keys(extra).length) await updateMaintenanceTask(task.id, extra);
    if (!rcm) {
      const had = new Set((task.failure_modes || []).map((m) => m.id));
      for (const id of ids) if (!had.has(id)) await linkTaskFailureMode(task.id, id);
      for (const id of had) if (!f.modes.has(id)) await unlinkTaskFailureMode(task.id, id);
    }
    // Keeps it on its life (after its failure modes, which it may name): a kind that can't be
    // supporting (a check) clears it.
    const served = rcm ? (task.failure_modes || []).map((m) => m.id) : ids;
    const sup = supportBody(task, supportable ? f : { ...f, supporting: false }, { modes: served, unit: f.unit });
    if (Object.keys(sup).length) await updateMaintenanceTask(task.id, sup);
    if ((f.onReplace || null) !== (task.on_replace?.set || null)) await updateMaintenanceTask(task.id, { on_replace: f.onReplace || null });
    // After its interval and last done: the plan's dates go on from the date those give it.
    if (counts.counts_from) await updateMaintenanceTask(task.id, counts);
    // A new interval: the same task on identical positions may be brought in line (offered first).
    if (Number(f.interval) !== Number(task.interval) || f.unit !== task.unit) {
      return () => {
        opened.current = formText(f); // saved: leaving asks nothing
        setTwinCheck({ taskId: task.id, name: f.name.trim(), interval: Number(f.interval), unit: f.unit });
        onChanged?.(); // the table beside it, while the offer waits for its answer
      };
    }
    return () => onDone(`Saved ${f.name.trim()}.`, task.id);
  }, can);
  const [twinCheck, setTwinCheck] = useState(null);
  const [counterCheck, setCounterCheck] = useState(null);

  // The task as it is now, what's typed in the form kept.
  const freshTask = (failed) => getTaskLsa(task.id)
    .then((d) => setLoaded((x) => (x.key === key ? { ...x, task: d.task } : x))).catch(() => failed?.());
  // A counter added from the task: its date is read again, and what's typed in the form stays.
  const counterAdded = () => { onChanged?.(); return freshTask(); };
  // Its package's visits against its own limits, answered here (PackageLimits.jsx).
  const [limitSaid, setLimitSaid] = useState(null);
  const limitsSaved = (_pkg, said) => {
    setLimitSaid(said);
    onChanged?.();
    freshTask(() => setAttempt((n) => n + 1));
  };

  const retire = async () => {
    const ask = {
      title: "Retire this task?", body: `“${task.name}” stops falling due and raising work orders. It stays in the history.`,
      confirmLabel: "Retire the task", pendingLabel: "Retiring…", failedWhat: "retire it",
    };
    try {
      await change({ change: { task_id: task.id, retire: true }, ask, run: () => retireMaintenanceTask(task.id, "") });
    } catch (e) { if (e.cancelled) return; throw e; }
    onDone(`Retired ${task.name}.`, null);
  };

  // The panel's title: the task's name (as saved), or what's being added; under it, where it's from.
  const top = (title, sub = null) => (
    <PanelHead mode="inline" {...(head || {})} title={title} headingRef={headingRef}
               sub={sub ? <span className="mt-from">{sub}</span> : null}
               path={!head && onBack ? <button type="button" className="link pk-back" onClick={onBack} disabled={send.busy}>← All tasks here</button> : null} />
  );
  const named = task?.name || taskName || "Maintenance task";
  const addTitle = resp ? (resp === "failure" ? "Add what's done if it fails" : "Add what's done when it's found")
    : `Add a task to ${row.ref?.name || "this row"}`;
  if (twinCheck) {
    return (
      <div className="mt-form">
        {top(twinCheck.name)}
        <div className="pnl-body"><div className="pnl-sec pnl-sec-bare rw-pbody pk-panel mt-pane">
          <p className="field-help" role="status">Saved {twinCheck.name}.</p>
          <TaskTwins {...twinCheck}
                     onDone={(said) => onDone(said ? `Saved ${twinCheck.name}. ${said}` : `Saved ${twinCheck.name}.`, twinCheck.taskId)} />
        </div></div>
      </div>
    );
  }
  if (counterCheck) {
    return (
      <div className="mt-form">
        {top(counterCheck.name)}
        <div className="pnl-body"><div className="pnl-sec pnl-sec-bare rw-pbody pk-panel mt-pane">
          <CounterOffer unit={counterCheck.unit} position={subject} rows={rows}
                        lead={<><strong>Added {counterCheck.name}.</strong> No {counterCheck.unit} counter on {subject.name} yet, so it has no due date.</>}
                        onAdded={(text) => onDone(`Added ${counterCheck.name}. ${text}`, counterCheck.taskId)} />
        </div></div>
        <PanelFooter className="mt-acts">
          <button type="button" className="secondary" onClick={() => onDone(`Added ${counterCheck.name}.`, counterCheck.taskId)}>Not now</button>
        </PanelFooter>
      </div>
    );
  }
  if (loaded.key === key && loaded.error) {
    return (
      <div className="mt-form">
        {top(adding ? addTitle : named)}
        <div className="pnl-body"><div className="pnl-sec pnl-sec-bare rw-pbody pk-panel mt-pane">
          <LoadFailed what={adding ? "Couldn't load this position's failure modes." : "Couldn't load the task."} error={loaded.error}
                      onRetry={() => setAttempt((n) => n + 1)} />
        </div></div>
      </div>
    );
  }
  if (!ready) {
    return (
      <div className="mt-form">
        {top(adding ? addTitle : named)}
        <div className="pnl-body"><div className="pnl-sec pnl-sec-bare rw-pbody pk-panel mt-pane">
          <Loading shape="fields" rows={4} label={adding ? "Loading…" : "Loading the task…"} />
        </div></div>
      </div>
    );
  }
  const onPosition = subject.kind === "position";
  const units = taskUnitChoices({ place: !onPosition || taskUnits(subject.kind).length < 5, counters: loaded.counters, form: f.how });
  const modes = loaded.modes;
  const rcmTab = explorerHere(location.pathname, location.search, { sel: row.key, tab: "rcm" });
  // The next dates it gives: from when it was last done, else from today.
  const today = workspaceToday();
  // A first due date set (and not done since): the dates start from it.
  const lastDone = f.lastDone || null;
  const firstDue = !lastDone && takesFirstDue(f.how) && f.how.firstDue ? f.how.firstDue : null;
  // Its interval and dates as saved: the plan's own date still stands (a changed one is worked out here).
  const asSaved = !!task && !firstDue && Number(f.interval) === Number(task.interval) && f.unit === task.unit && f.lastDone === (task.last_done || "");
  const plan = planOf(task, asSaved);
  const onPlan = countsChoice && f.countsFrom === "plan" && !!plan && !firstDue;
  const preview = resp ? null : previewFor(f.how, onPlan
    ? { ...planPreview(plan, { today, lastDone }), count: 3 }
    : { from: firstDue || lastDone || today, after: !!lastDone && !firstDue,
      anchor: taskAnchor(task, today, f.how), fixed: !!firstDue, positionId: onPosition ? subject.id : null, count: 3 });
  const lawful = f.source === "statutory" || task?.source === "statutory";
  const countsField = countsChoice || (task && !resp && takesAlso(f.how) && (task.counts_from?.package || task.counts_from?.why)) ? {
    value: countsChoice ? f.countsFrom : "", onPlan: (countsChoice ? f.countsFrom : task.counts_from.value) === "plan",
    node: (
      <CountsFrom value={countsChoice ? f.countsFrom : task.counts_from.value} disabled={send.busy}
                  follows={countsChoice ? null : task.counts_from.package} why={countsChoice ? "" : task.counts_from.why}
                  onChange={(v) => setF((x) => ({ ...x, countsFrom: v }))}
                  example={countsExample({ value: f.countsFrom, every: f.how.every, unit: f.how.unit, plan, today, law: lawful,
                    lastDone: asSaved ? "" : f.lastDone, firstDue: firstDue || "" })} />
    ),
  } : null;
  const firstMode = rcm ? (task.failure_modes || [])[0] : null;
  const rcmPath = task ? explorerHere(location.pathname, location.search, {
    sel: task.subject?.id, tab: "rcm", ...(firstMode ? { fm: rcmTaskKey(firstMode.id, task.id) } : {}),
  }) : null;
  const nameNote = lengthNote(f.name, undefined, "say how in its LSA");
  const lsaCost = task?.cost?.lsa?.amount;
  const respModeName = resp ? (task?.trigger?.failure_mode?.text || modes.find((m) => m.id === f.respMode)?.text || "") : "";
  // Under the title: where it came from. An RCM task: what the RCM owns, read-only, and the way there.
  const sub = adding ? null : rcm ? (
    <>
      From RCM: {(task.failure_modes || []).map((m) => m.text).join(", ") || "its decision"} · {kindLabel(task.outcome)} ·{" "}
      <Link to={rcmPath} className="link quiet mt-rcm-link">Open in RCM ›</Link>
    </>
  ) : resp ? `Failure mode: ${respModeName}` : fromText({ ...task, modes: task.failure_modes });
  const replaceField = task && task.subject?.kind === "position" && !task.on_event && !resp ? {
    value: f.onReplace,
    node: (
      <Field label="When the item is replaced" help={task.on_replace?.restarted_on && (f.onReplace || task.on_replace.default) === "restart"
        ? `Restarted when the item was fitted on ${formatDate(task.on_replace.restarted_on)}.`
        : `Restart counts again from the new item${task.package ? ", and leaves it off its package's visits that come too soon" : ""}; keep runs on.${task.on_replace?.why ? ` Default here: ${task.on_replace.why}.` : ""}`}>
        <Select value={f.onReplace} onChange={(v) => setF((x) => ({ ...x, onReplace: v }))} options={onReplaceOptions(task)}
                ariaLabel="When the item is replaced" className="mt-onreplace" />
      </Field>
    ),
  } : null;
  const labourSum = needs.ready ? labourWords(needs.draft.labour) : labourWords(Number(f.hours) > 0 ? [{ hours: f.hours, trade: f.trade }] : []);
  const partSum = needs.ready ? partWords(needs.draft.spares) : partWords(f.spare.trim() ? [{ name: f.spare, qty: f.spareQty }] : []);
  // The cost in force while folded: typed, or (nothing typed) its LSA's, said so.
  const costSum = costWords(f.cost, task?.package ? null : f.visitCost)
    || workedCostLine(task?.cost, money);
  const failSum = resp === "failure" ? usedText(loaded.costs?.used) && Object.values(f.fail).some((v) => v !== "")
    ? Object.entries(f.fail).filter(([, v]) => v !== "").map(([k, v]) => figureText(k, Number(v))).join(" · ") : "" : "";
  return (
    <form className="mt-form" aria-label={adding ? (resp ? addTitle : "Add a task") : `Task: ${task.name}`}
          onSubmit={(e) => { e.preventDefault(); if (can) send.submit(); else setTried(true); }}
          // Enter in a one-line field with the button greyed (no submit fires): the problems turn red.
          onKeyDown={(e) => { if (e.key === "Enter" && !can && e.target.tagName === "INPUT") setTried(true); }}>
      {top(adding ? addTitle : task.name, sub)}
      <div className="pnl-body"><div className="pnl-sec pnl-sec-bare rw-pbody pk-panel mt-pane">
        {task && <ApprovalLine about={task.id} />}
        {/* 1. Kind of task: the RCM's own is in the line under the title (edited in RCM only). */}
        {resp ? (
          <Field label="Kind of task">
            <p className="mt-fixed">{RESPONSE_KIND[resp]}</p>
          </Field>
        ) : !rcm && (
          <Field label="Kind of task">
            <Select value={f.outcome} onChange={(v) => setF((x) => ({ ...x, outcome: v }))} options={KINDS}
                    ariaLabel="Kind of task" className="mt-kind" />
          </Field>
        )}
        {resp && adding && (
          <Field label="Failure mode" error={modes.length ? null : <span>This position has no failure modes yet. <Link to={rcmTab}>Add one on its RCM tab</Link>, then its response here.</span>}>
            <Select value={f.respMode} onChange={(v) => setF((x) => ({ ...x, respMode: v }))} ariaLabel="Failure mode" className="mt-kind"
                    options={modes.map((m) => ({ value: m.id, label: m.text }))} />
          </Field>
        )}
        {/* 2. What's done: the action alone. */}
        <Field label="What's done" error={nameNote?.over ? nameNote.text : null}
               count={nameNote && !nameNote.over ? nameNote.text : null}>
          <TextInput autoFocus={adding} value={f.name} onChange={set("name")} placeholder={resp === "failure" ? "e.g. Replace the drive belt" : "e.g. Inspect the guard"} />
        </Field>
        {/* 3. How often: one line; a response is raised by its event instead. */}
        {resp ? (
          <Section title="When" className="ruled mt-sec">
            <p className="mt-fixed">{responseTrigger(resp, respModeName)}. Next due: none (raised by the event, not on a date).</p>
          </Section>
        ) : (
          <Section title="How often" className="ruled mt-sec"
                   action={onOptimise ? { label: "Optimise…", quiet: true, onClick: onOptimise, ariaLabel: `Optimise how often to do ${task.name}`, disabled: send.busy } : null}>
            <TaskSchedule value={f.how} onChange={setHow} units={units} shutdowns={onPosition} disabled={send.busy}
                          problem={howShown} preview={preview} counts={countsField} replace={replaceField} fromToday={!!task && !f.lastDone} seasons
                          allDates={operator}
                          trigger={task ? { task, state: f.trig, set: (trig) => setF((x) => ({ ...x, trig })) } : null} />
            {onPosition && !eventOnly && unitKey(f.how.unit) !== unitKey(task?.unit) && (
              <CounterCheck positionId={subject.id} unit={f.how.unit} rows={rows} byDate={Number(f.how.also) > 0 && !byUse(f.how.alsoUnit)} />
            )}
            {trigProblem && f.trig.mode === "event" && <p className="field-error" role="alert">{trigProblem}</p>}
            {task && !eventOnly && (
              <Field label="Last done" optional className="mt-last-done"
                     help={task.restart ? "It was restarted after this, so its dates count from the restart below."
                       : onPlan ? "The next is the first of the plan's dates after it." : "The next due date and the forecasts count from it."}>
                <DateInput value={f.lastDone} max={today} disabled={send.busy} aria-label="Last done"
                           onChange={(e) => setF((x) => ({ ...x, lastDone: e.target.value }))} />
              </Field>
            )}
            {task && <LastWork work={loaded.data?.last_work} className="field-help mt-due-line" />}
            {task && <DueBasis task={task} positionId={task.subject?.kind === "position" ? task.subject.id : null}
                               root={new URLSearchParams(location.search).get("root")} onCounter={counterAdded} rows={rows} />}
            {countsChoice && task?.counts_from?.later && (f.countsFrom === "plan" || task.counts_from.value === "plan") && (
              <LaterNote later={task.counts_from.later} chosen={f.countsFrom === "done"} disabled={send.busy}
                         after={`Next due ${formatDate(task.counts_from.later.if_done)} once saved, counted from the day it was done.`}
                         onChoose={(instead) => setF((x) => ({ ...x, countsFrom: instead ? "done" : "plan" }))} />
            )}
            {task && <VisitActions targetId={task.id} settings stamp={task.next_due} onChanged={refreshDue} />}
            {task?.package && <PackageLimits own pkg={task.package} tasks={[{ ...task, task_id: task.id }]} onChanged={limitsSaved} />}
            {limitSaid && <p className="text-muted sm m-0" role="status">{limitSaid}</p>}
            {task && rcm && firstMode && !eventOnly && <RcmBasis modeId={firstMode.id} task={task} to={rcmPath} />}
            {task && <RestsOn taskId={task.id} onOptimise={onOptimise} />}
            {f.outcome === "fixed_interval" && <More summary="How replace at age is counted">{AGE_NOTE}</More>}
          </Section>
        )}
        {/* What finishing it restarts, and Restart… by hand: each saved on its own, not with Save below. */}
        {task && !resp && <TaskRestarts task={task} disabled={send.busy} onChanged={() => freshTask()} onRestarted={() => { freshTask(); onDone(`Restarted ${task.name}.`, task.id); }} />}
        {/* Who usually does it, and how urgent its jobs are: saved on its own too. */}
        {task && <UsualWork targetId={task.id} stamp={task.package?.id || ""} disabled={send.busy}
                            wrap={(body) => <Section title="Who does it" className="ruled mt-sec">{body}</Section>} />}
        {supportable && (
          <SupportFields f={f} setF={setF} task={task} problem={supportIssue}
                         modes={rcm ? (task.failure_modes || []) : modes.filter((m) => f.modes.has(m.id))} />
        )}
        {!resp && f.outcome === "fixed_interval" && (
          <RestorationFields f={f} setF={setF} task={task} problem={restoreProblem} />
        )}
        {/* Why it's done: a task added directly says it here (an RCM task's is the RCM's). */}
        {!rcm && !resp && (
          <Section title="Why it's done" className="ruled mt-sec">
            <Field label="Reason" optional>
              <NativeSelect value={f.source} onChange={set("source")}>
                {Object.entries(SOURCE_WORDS).map(([k, l]) => <option key={k} value={k}>{l[0].toUpperCase() + l.slice(1)}</option>)}
              </NativeSelect>
            </Field>
            <Field label="Reference" optional>
              <TextInput value={f.docRef} onChange={set("docRef")} placeholder="e.g. Owner's manual §7, AS 1851 table 5" />
            </Field>
            {modes.length > 0 && (
              <Field as="fieldset" label="Failure modes it prevents" optional className="mt-modes">
                {modes.map((m) => (
                  <Checkbox key={m.id} checked={f.modes.has(m.id)} onChange={() => flip(m.id)} label={m.text} />
                ))}
              </Field>
            )}
          </Section>
        )}
        {/* The optional extras, each folded with a line saying what's set. */}
        <TaskExtras className="ruled mt-sec" open={folds} onToggle={(k, o) => setFolds((x) => ({ ...x, [k]: o }))} items={[
          { key: "cost", title: "Cost", summary: costSum, ref: foldRefs.cost, id: "task-cost", body: (
            <>
              <Field label={`Each time (${workspaceCurrency()})`} optional
                     help={adding ? "Blank: worked out from its labour and parts." : null}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={f.cost} onChange={set("cost")}
                           placeholder={lsaCost != null ? `${money(lsaCost)} from its LSA` : "e.g. 180"} />
              </Field>
              {!adding && (
                <p className="field-help" role="note">
                  <strong>{task.cost?.amount != null ? `${money(task.cost.amount)} each time. ` : ""}</strong>
                  {costWhere(task.cost)}{" "}
                  {f.cost !== "" && lsaCost != null ? `Clear the box to use its LSA's ${money(lsaCost)}.` : ""}
                </p>
              )}
              {!adding && f.cost === "" && <RateBoxes trades={missing} rates={rates} onRates={setRates} disabled={send.busy} />}
              {/* A task in no package is a visit of its own: its call-out and setup (backend/maintenance/visit_costs.py). */}
              {!adding && !task.package && !resp && (
                <Field label={`Call-out and setup each time (${workspaceCurrency()})`} optional help="Counted in the forecast's planned cost.">
                  <TextInput type="number" inputMode="decimal" min="0" step="any" value={f.visitCost} onChange={set("visitCost")} />
                </Field>
              )}
              {!adding && task.package && (
                <p className="field-help" role="note">Done on {task.package.name}&apos;s visits: their call-out is set on the package.</p>
              )}
            </>
          ) },
          { key: "labour", title: "Labour", summary: labourSum, ref: foldRefs.labour, id: "task-labour", body: (
            <>
              {needs.ready ? <LabourRows data={loaded.data} needs={needs} disabled={send.busy} /> : (
                <div className="mt-restore-row">
                  <Field label="Hours">
                    <QuantityInput label="Hours" value={f.hours} onChange={(v) => setF((x) => ({ ...x, hours: v }))} suffix="h" chars={5} />
                  </Field>
                  <Field label="Trade" optional>
                    <TextInput value={f.trade} onChange={set("trade")} placeholder="e.g. Mechanic" maxLength={200} />
                  </Field>
                </div>
              )}
            </>
          ) },
          { key: "parts", title: "Parts", summary: partSum, ref: foldRefs.parts, id: "task-parts", body: (
            <>
              {needs.ready ? <SparesRows data={loaded.data} needs={needs} disabled={send.busy} /> : resp ? (
                <div className="mt-restore-row">
                  <Field label="Part" optional>
                    <TextInput value={f.spare} onChange={set("spare")} placeholder="e.g. Drive belt" maxLength={200} />
                  </Field>
                  <Field label="Quantity">
                    <QuantityInput label="Quantity" value={f.spareQty} onChange={(v) => setF((x) => ({ ...x, spareQty: v }))} suffix="×" chars={3} />
                  </Field>
                </div>
              ) : <p className="field-help">Add its parts once it&apos;s saved.</p>}
            </>
          ) },
          // The rest of what it needs (its LSA): tools, consumables, access, method and instructions.
          task && needs.ready ? { key: "needs", title: "Tools and method", summary: needsTotals(loaded.data.task.resources || {}),
            ref: foldRefs.needs, id: "task-needs", body: <NeedsBody data={loaded.data} needs={needs} disabled={send.busy} /> } : null,
          resp ? null : { key: "checklist", title: "Checklist", summary: checklistSummary(f.checklist), id: "task-checklist", body: (
            <ChecklistField value={f.checklist} onChange={(checklist) => setF((x) => ({ ...x, checklist }))} folded={false}
                            points={adding ? { [`${subject.kind}_id`]: subject.id } : { task_id: task.id }} />
          ) },
          resp === "failure" ? { key: "failure", title: "Cost of the failure itself (besides the repair)", summary: failSum, id: "task-failure-cost", body: (
            <>
              <div className="mt-restore-row">
                {costFields().map((c) => (
                  <Field key={c.key} label={c.key === "failure_cost" ? "Or a failure's whole cost, typed" : c.label} optional
                         help={c.key === "failure_cost" ? "Overrides the repair's cost above." : null}>
                    <QuantityInput label={c.label} value={f.fail[c.key]} suffix={c.suffix} chars={7}
                                   placeholder={loaded.costs ? placeholderFor(c.key, loaded.costs).replace(/^Not set$/, "") : ""}
                                   onChange={(v) => setF((x) => ({ ...x, fail: { ...x.fail, [c.key]: v } }))} />
                  </Field>
                ))}
              </div>
              {loaded.costs && <p className="field-help" role="note">{usedText(loaded.costs.used)}</p>}
              {failProblem && <p className="field-error" role="alert">{failProblem}</p>}
            </>
          ) } : null,
        ]} />
        {respProblem && f.name.trim() && <p className="field-error" role="alert">{respProblem}</p>}
        {uses}
        {send.error && <p className="field-error" role="alert">{send.error}</p>}
      </div></div>
      {/* The shared footer: Save and Cancel; Retire… last, in outline (it asks first). */}
      <PanelFooter className="mt-acts" status={send.busy ? null : why}
                   danger={!adding && !rcm ? { label: "Retire…", onClick: retire, disabled: !!viewOnly || send.busy } : null}>
        <button type="submit" disabled={!can || send.busy}>{send.busy ? "Saving…" : adding ? (resp ? "Add" : "Add task") : "Save"}</button>
        <button type="button" className="secondary" onClick={onBack} disabled={send.busy}>Cancel</button>
      </PanelFooter>
    </form>
  );
}

// A task from an RCM decision: what its interval rests on, the same one line as the RCM tab's
// "Interval based on" (intervalBasis.js), from the calculation saved with its decision. The
// calculation itself opens in place there (it's the decision's evidence), so the way is a link.
function RcmBasis({ modeId, task, to }) {
  const [got, setGot] = useState(null);
  const [headline, setHeadline] = useState(null);
  useEffect(() => {
    let live = true;
    getFailureModeIntervalInputs(modeId, task.id).then((g) => {
      if (!live) return;
      setGot(g || {});
      if (g?.evidence?.type === "strategy_analysis") getStrategyAnalysis(g.evidence.id).then((a) => live && setHeadline(a?.headline || null), () => {});
    }, () => live && setGot({}));
    return () => { live = false; };
  }, [modeId, task.id]);
  if (!got) return null;
  const line = basisLine(task, got, got.evidence ? { artifact_name: got.evidence.name, headline } : null);
  return (
    <p className="field-help mt-basis" role="note">
      <strong>Interval based on:</strong> {line.text}{" "}
      <Link to={to} className="link quiet mt-rcm-link">{line.worked ? "Change in RCM ›" : "Calculate in RCM ›"}</Link>
    </p>
  );
}

// What the task's interval rests on (an Optimise saved as its evidence): the model, linked, and a
// word when that model has been refitted since, so its optimum may have moved (never changed by itself).
function RestsOn({ taskId, onOptimise }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    let live = true;
    getTaskIntervalBasis(taskId).then((d) => live && setRows(d.rests_on || []), () => live && setRows([]));
    return () => { live = false; };
  }, [taskId]);
  if (!rows.length) return null;
  return (
    <div className="mt-rests stack gap-1" role="note">
      {rows.map((r) => (
        <p key={r.failure_mode_id} className="field-help">
          {r.use ? `Every ${every(r.use.value, r.use.unit)}` : "Its interval"} rests on{" "}
          {r.model && !r.model.gone ? <Link to={r.model.path}>{r.model.name}</Link> : <Link to={`/strategy/analyses/${encodeURIComponent(r.analysis.id)}`}>{r.analysis.name}</Link>}
          {rows.length > 1 ? ` (${r.mode})` : ""}.
          {r.moved && (
            <span className="mt-moved"> ! The model has been refitted since: its optimum may have moved.
              {onOptimise && <> <button type="button" className="link" onClick={onOptimise}>Re-optimise…</button></>}
            </span>
          )}
        </p>
      ))}
    </div>
  );
}

// Long guidance folded under one short line (progressive disclosure): the line says what's inside.
function More({ summary, children }) {
  return (
    <details className="mt-more">
      <summary>{summary}</summary>
      <p className="field-help">{children}</p>
    </details>
  );
}

// What a replace-or-restore task leaves the item as (as new, or part of its age taken away, with
// every Nth task a full replacement), whether its interval counts running hours, and its age limit
// at a shutdown. A repairable RBD built on the position reads these (its Maintenance plan).
function RestorationFields({ f, setF, task, problem }) {
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const r = task?.restoration;
  const calendar = ["days", "weeks", "months", "years"].includes(f.unit);
  return (
    <Section title="What it leaves the item as" className="ruled mt-sec mt-restore">
      {f.supporting ? (
        <p className="field-help" role="note">It keeps the item on its life (above): it restores none of its age.</p>
      ) : (
        <Field label="After the task">
          <NativeSelect value={f.restoreKind} onChange={set("restoreKind")}>
            {RESTORE_CHOICES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </NativeSelect>
        </Field>
      )}
      {!f.supporting && f.restoreKind !== "as_new" && (
        <div className="mt-restore-row">
          <Field label="Restores (% of the age)">
            <TextInput type="number" inputMode="decimal" min="0" max="100" step="any" value={f.restores} onChange={set("restores")}
                       placeholder="e.g. 70" />
          </Field>
          <Field label="Every Nth task is a full replacement" optional>
            <TextInput type="number" inputMode="numeric" min="2" max="100" step="1" value={f.replaceEvery} onChange={set("replaceEvery")}
                       placeholder="e.g. 3" />
          </Field>
          {f.replaceEvery !== "" && (
            <Field label={`Replacement cost (${workspaceCurrency()})`} optional>
              <TextInput type="number" inputMode="decimal" min="0" step="any" value={f.replacementCost} onChange={set("replacementCost")} />
            </Field>
          )}
        </div>
      )}
      {!f.supporting && <p className="field-help" role="note">
        {f.restoreKind === "as_new"
          ? "The item is as good as new after each task (replaced, or fully overhauled)."
          : `An overhaul that takes away ${f.restores || "X"}% of ${f.restoreKind === "kijima1" ? "the age gained since the last task" : "its whole age"}: 100% is as good as new, 0% as old as before.`}
        {f.replaceEvery !== "" && f.replacementCost === "" ? " With no replacement cost, a replacement is charged nothing until you set one." : ""}
      </p>}
      {!f.supporting && r?.source === "assumed" && (
        <p className="field-help" role="note">
          Not set yet: taken as restoring none of its age, as servicing work (greasing, cleaning, adjusting) usually
          does, so the forecast counts no failures off for it. Choose As new if it replaces or fully restores the item.
        </p>
      )}
      {!f.supporting && r?.source === "decision" && (
        <p className="field-help" role="note">
          Its failure modes&apos; decisions set this for themselves ({r.by_mode.map((x) => `${x.text}: ${x.words}`).join("; ")}).
          {r.conflict ? " They disagree: an RBD takes the least restoring." : ""} Saving here sets it for every failure mode it serves.
        </p>
      )}
      {calendar && (
        <div className="stack gap-1">
          <Checkbox checked={f.runningHours} onChange={(e) => setF((x) => ({ ...x, runningHours: e.target.checked }))}
                    label="Counted in running hours" />
          <More summary="What this changes">
            Every {f.interval || "N"} {f.unit} of running, not of the calendar. An RBD turns it into calendar time through the
            block&apos;s Runs %; its due dates here stay on the calendar.
          </More>
        </div>
      )}
      <div className="mt-restore-row">
        <Field label="Only if older than" optional help="At a shutdown: it's replaced only once it's that old.">
          <TextInput type="number" inputMode="decimal" min="0" step="any" value={f.olderThan} onChange={set("olderThan")} placeholder="—" />
        </Field>
        <Field label="Unit" className="mt-unit">
          <NativeSelect value={f.olderUnit} onChange={set("olderUnit")}>{["days", "weeks", "months", "years"].map((u) => <option key={u} value={u}>{u}</option>)}</NativeSelect>
        </Field>
      </div>
      {problem && <p className="field-error" role="alert">{problem}</p>}
    </Section>
  );
}

// Keeps it on its life (a supporting task, taskSupport.js): greasing or an oil change keeps the part
// on the life its model describes rather than renewing it. What it supports (the failure modes it
// prevents, ticked above, or its whole life), the interval the life model assumes, the optional
// impact if it isn't done (failure rate × k), grace, and where the impact comes from ("Assumed"
// by default, shown as a chip), or fitted from history (SupportFit). Used in what-ifs and when its interval runs
// past the reference.
function SupportFields({ f, setF, task, problem, modes }) {
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const flip = (id) => setF((x) => { const m = new Set(x.supports); if (m.has(id)) m.delete(id); else m.add(id); return { ...x, supports: m }; });
  const combined = task?.support?.combined;
  const chip = f.k !== "" ? <Chip tone={f.supportSource === "assumed" ? "warning" : "neutral"}>{SOURCE_WORD[f.supportSource] || "Assumed"}</Chip> : null;
  return (
    <Section title="Keeps it on its life" className="ruled mt-sec mt-support" aside={f.supporting ? chip : null}>
      <Checkbox checked={f.supporting} label="Supporting: it keeps the item on its life (greasing, an oil change)"
                onChange={(e) => setF((x) => ({ ...x, supporting: e.target.checked, reference: x.reference || (e.target.checked ? String(x.interval || "") : "") }))} />
      {!f.supporting && <p className="field-help">{SUPPORT_HELP}</p>}
      {f.supporting && (
        <>
          {modes.length > 0 ? (
            <Field as="fieldset" label="What it supports" optional help="None ticked: the part's whole life." className="mt-modes">
              {modes.map((m) => <Checkbox key={m.id} checked={f.supports.has(m.id)} onChange={() => flip(m.id)} label={m.text} />)}
            </Field>
          ) : (
            <p className="field-help">It supports the part&apos;s whole life. Link a failure mode it prevents to name one instead.</p>
          )}
          <div className="mt-restore-row">
            <Field label={`Reference interval (${f.unit})`} help="The interval the life model assumes.">
              <TextInput type="number" inputMode="decimal" min="0" step="any" value={f.reference} onChange={set("reference")}
                         placeholder={String(f.interval || "")} />
            </Field>
            <Field label="If it isn't done: failure rate ×" optional help="Blank: supports, no modelled impact.">
              <TextInput type="number" inputMode="decimal" min="1" max="100" step="any" value={f.k} onChange={set("k")} placeholder="e.g. 2" />
            </Field>
            <Field label="Grace (% overdue)" optional help="Overdue by more than this before the impact applies.">
              <TextInput type="number" inputMode="decimal" min="0" max="100" step="any" value={f.grace} onChange={set("grace")} placeholder="0" />
            </Field>
          </div>
          {f.k !== "" && (
            <div className="mt-restore-row">
              <Field label="Where the impact comes from">
                <NativeSelect value={f.supportSource} onChange={set("supportSource")}>
                  {SUPPORT_SOURCES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </NativeSelect>
              </Field>
              <Field label="Note" optional>
                <TextInput value={f.supportNote} onChange={set("supportNote")} placeholder="e.g. Maker's manual §4.2" />
              </Field>
            </div>
          )}
          {task?.id && task.support && <SupportFit taskId={task.id} onUse={(use) => setF((x) => withFit(x, use))} />}
          <p className="field-help" role="note">
            {impactWords(f.k === "" ? null : { k: f.k })}: the forecast uses it in what-ifs, and when its interval runs past the
            reference. {COMBINE_HELP}
            {combined ? ` On this part, with ${combined.tasks.filter((t) => t.id !== task.id).map((t) => `${t.name} (× ${t.k})`).join(", ")}: × ${combined.k} if none is done.` : ""}
          </p>
        </>
      )}
      {problem && <p className="field-error" role="alert">{problem}</p>}
    </Section>
  );
}

// Fit the impact from history (forecast plan step 9; support_fit.py): k with its 90% two-sided range from the
// items where the task holds the life up, "not shown to matter" when the range includes 1, or why it can't be
// estimated (service timing barely varies, too few failures). "Use this" fills the fields (source Fitted, the
// fit kept as evidence); Save keeps it, as with any change.
function SupportFit({ taskId, onUse }) {
  const [fit, setFit] = useState({ busy: false, data: null, error: null });
  const go = () => {
    setFit({ busy: true, data: null, error: null });
    getSupportFit(taskId).then((data) => setFit({ busy: false, data, error: null }),
      (e) => setFit({ busy: false, data: null, error: e.message }));
  };
  const d = fit.data;
  const fmt = (v) => (v == null ? "∞" : formatNumber(v, { sig: 2 }));
  const kText = (k, range) => formatBound(k, { lower: range?.[0] ?? null, upper: range?.[1] ?? null }, { form: "sentence", fmt: (n) => formatNumber(n, { sig: 2 }) });
  return (
    <div className="mt-fit">
      <button type="button" className="secondary sm" onClick={go} disabled={fit.busy}>
        {fit.busy ? "Fitting from history…" : "Fit the impact from history…"}
      </button>
      {fit.error && <p className="field-error" role="alert">Couldn&apos;t fit it: {fit.error}</p>}
      {d && (
        <div className="mt-fit-out" role="status">
          <p className={d.identifiable ? "" : "mt-fit-gap"}>{d.words}</p>
          {d.identifiable && (
            <p className="field-help">
              {d.method}. Failure rate × {kText(d.k, d.range)} while overdue,
              from {d.exposure?.failures} failures, {Math.round((d.exposure?.overdue_share || 0) * 100)}% of the time overdue.
              {d.group && <> A plain comparison of failures per hour gives × {fmt(d.group.k)}.</>}
            </p>
          )}
          {d.history && <p className="field-help">{d.history.items} items, {d.history.services} times done, by {d.history.clock || "—"}.</p>}
          {d.use && (
            <button type="button" className="secondary sm" onClick={() => onUse(d.use)}>
              {d.use.impact ? `Use × ${d.use.impact.k} (Fitted)` : "Use: supports, no modelled impact"}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

// Every trade's hourly rate, in the panel beside the tree (?rates=1 on the Maintenance tab):
// the rates set, and the trades the tasks' labour uses with none yet. Each saves when it's left.
export function TradeRates({ onBack = null, onChanged }) {
  const [state, setState] = useState({ rates: null, error: null });
  const [draft, setDraft] = useState({});
  const [said, setSaid] = useState(null);
  const load = () => listTradeRates().then((d) => setState({ rates: d.rates, error: null }), (e) => setState({ rates: null, error: e }));
  useEffect(() => { load(); }, []);
  const save = async (r) => {
    const v = draft[r.trade];
    if (v === undefined || (v === "" ? null : Number(v)) === r.rate || !validMoney(v)) return;
    try {
      await setTradeRate(r.trade, v === "" ? null : Number(v));
      setSaid(`Saved the rate for ${r.trade}.`);
      await load();
      onChanged();
    } catch (e) {
      setSaid(e.message);
    }
  };
  return (
    <div className="pk-view mt-pane" role="region" aria-label="Trade rates">
      {onBack && (
        <>
          <button type="button" className="link pk-back" onClick={onBack}>← All tasks here</button>
          <CardHeader level={3} className="pk-view-head" title="Trade rates" />
        </>
      )}
      <p className="text-muted">An hourly rate for each trade prices the labour in every task&apos;s LSA, and so its cost each time. Leave one blank to leave that trade unpriced.</p>
      {said && <p className="text-muted" role="status">{said}</p>}
      {state.error && <LoadFailed what="Couldn't load the trade rates." error={state.error} onRetry={load} />}
      {!state.rates && !state.error && <Loading shape="fields" rows={3} label="Loading the trade rates…" />}
      {state.rates?.length === 0 && <EmptyState inline>No trades yet: they come from the labour in the tasks&apos; LSA.</EmptyState>}
      {state.rates?.length > 0 && (
        <ul className="pk-members mt-rate-list">
          {state.rates.map((r) => (
            <li key={r.trade} className="pk-member">
              <div className="pk-member-main">
                <span className="pk-member-name">{r.trade}</span>
                <span className="text-muted pk-sub">{r.tasks ? `${r.tasks} task${r.tasks === 1 ? "" : "s"}` : "No tasks use it"}</span>
              </div>
              <QuantityInput size="compact" label={`Hourly rate for ${r.trade}`} min="0" suffix={`${workspaceCurrency()} an hour`}
                             value={draft[r.trade] ?? (r.rate ?? "")} onChange={(v) => setDraft({ ...draft, [r.trade]: v })}
                             onBlur={() => save(r)} onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
