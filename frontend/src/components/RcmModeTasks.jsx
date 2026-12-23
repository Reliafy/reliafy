import { useEffect, useId, useRef, useState } from "react";
import { urlAsk } from "../urlAsks.js";
import { Link, useLocation } from "react-router-dom";
import CounterCheck from "./CounterCheck.jsx";
import { calculationReplaces, evidenceGone, goneLines, goneSaid, notesWith } from "../evidenceGone.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { saveErrorText } from "../confirm.js";
import { DEFAULT_OUTCOMES, INTERVAL_UNITS, TASK_ORDER, allowedChoices, modeAnswers, startUnit, worthLine } from "../decisionCheck.js";
import {
  FOUND_EMPTY, OUTCOME_LABEL, ROLE, addableOutcomes, decisionCardLines, decisionRows, decisionWithKind, decisionWithMember, decisionWithNewFirst, isMemberTask, decisionWithoutMember,
  decisionWithOnFound, decisionWithTaskEvidence, taskEvidence, decisionWithOutcome, everyText, findsSomething, isCombination, onEventOnly, onlyOnEvent, roleLine, tasksDropped, tasksOf, taskServesTip, taskSharedText, triggerText,
} from "../rcmWorksheet.js";
import { getFailureModeIntervalInputs, getStrategyAnalysis, getTaskLsa, saveStrategyAnalysis, updateMaintenanceTask } from "../api.js";
import { basisAction, basisLine } from "../intervalBasis.js";
import { calculatorFor } from "../rcmIntervals.js";
import IntervalCalculator from "./IntervalCalculator.jsx";
import { asksInterval, triggerBody, triggerState, triggerWhy } from "../taskTrigger.js";
import TriggerFields from "./TriggerFields.jsx";
import { madeTask, startBody, startWhy, takesStart } from "../taskStart.js";
import { modeTaskRows, secondTaskHint, taskKey } from "../explorerRcm.js";
import { explorerPath } from "../assetTree.js";
import { explorerHere } from "../products.js";
import { costChangedText, needsRate, taskCostLine } from "../taskCosts.js";
import { money } from "../lsaTab.js";
import { TaskMeasurementField } from "./TaskMeasurement.jsx";
import TaskChoice from "./TaskChoice.jsx";
import Chip from "./ui/Chip.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import Field, { SavedMark } from "./ui/Field.jsx";
import InputGroup from "./ui/InputGroup.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { Select, TextArea, TextInput } from "./ui/Controls.jsx";
import { PlusIcon } from "./icons.jsx";
import { RowMore } from "./LibRows.jsx";
import RcmTaskDue from "./RcmTaskDue.jsx";
import { PointModal } from "../views/MaintenancePosition.jsx";
import TaskTwins from "./TaskTwins.jsx";
import { tabPlace } from "../explorerTabs.js";
import { modeRestorationBody, modeRestorationForm, modeRestorationProblem, restorationWords } from "../taskRestoration.js";
import { canSupport, COMBINE_HELP, SOURCE_WORD, impactWords, modeSupportBody, supportsMode } from "../taskSupport.js";
import Switch from "./ui/Switch.jsx";
import { formatCount } from "../format.js";
import Loading from "./ui/Loading.jsx";
import { InlineError } from "./ui/Callout.jsx";

// Step 3 of a failure mode's details, "Proactive task or default action" (the
// Explorer's RCM tab), edited in place like step 2 (Derryn, 9 Nov 2026: the
// card's ⋯ asked the step-2 questions again in a dialog; it's gone). Top to
// bottom:
//
// (Derryn, 9 Nov 2026: step 3 is a yes or no, "Task(s) worth doing" · "No task is worth
// doing"; each task carries its own kind, a small chip on its line (KindChip) that changes
// it; "Task(s) worth doing" with no task opens the first task's row, its kind first, and
// nothing is saved until that task is; no bridge line. The evidence moved to the panel's
// Rationale row, "Based on:". Older notes below describe the rest.)
// 1. "Which task is worth doing?" (TaskChoice, shared with the decision
//    dialog): the kinds the RCM decision diagram allows for the mode's two
//    answers, then "No task is worth doing" (its default actions, and run to
//    failure's reason). One tap saves the whole decision (its notes and
//    evidence kept; the task it has kept when the kind of task changes); a
//    second tap on the chosen chip clears it. A change that takes tasks off
//    the mode asks first, naming them. Until step 2 is answered the chips are
//    shown but disabled, with why.
//    Under the chosen chip, a short bridge says what the card below holds
//    (TaskChoice `bridge`); the worth-doing test is each chip's tooltip.
// 2. The tasks: each task is a row of its own in the tree, under the failure mode
//    (the tree's fifth level; Derryn, 9 Nov 2026: "I'm thinking that task actually
//    becomes another level in the tree"), so here they're a plain list, one line
//    each (name · kind · interval), each a link that picks the task's row; its
//    details (RcmTaskSections, below) change it. What has no row stays here as a
//    card: run to failure "When it fails:" with what's done on failure (`own`),
//    accept "Accepted:" and redesign "Change:" with the first line of the failure
//    mode's notes and rationale. A scheduled decision with no task yet shows the
//    task form instead (a new task's name and how often, Enter saves; or an
//    existing task: one on this position or above it). "+ Add a task" (dashed)
//    only when the rules allow a combination and a task exists: its kind, then the
//    form. A task saved from either form is picked in the tree once it's there.
// 3. "Evidence", open: the evidence line (`why`, built by Details: Link
//    evidence… opens the evidence picker alone). The rationale is the failure
//    mode's notes and rationale, under its title: one place (Derryn, 9 Nov 2026).
//
// No decision and tasks linked before: those tasks under their own heading.
// Each write goes at once through `ops` (useTreeRcm) and the row is read
// again, so the step follows.
//
//   r         the failure mode's row (read afresh after each save)
//   ops       modeTasks, editTask, removeTask, decide; none: the chips disabled
//   readOnly  no edits at all
//   options   the server's RCM options (labels, hints, run-to-failure reasons)
//   why       the evidence line (shown with a decision)
//   own       run to failure's "What's done on failure" field
//   addStart  a value that, when it changes, opens "Add a task" (the row menu's Add a task…)
//   onSaid    (text) a few words in the page's status line once something's done
//   onPick    (key) picks a row in the tree (a task's row)
//   onBegin   (on) the first task's form is open (true) or not, before anything is decided

// A failure mode's steps as one two-column grid, "step | choice" (Derryn, 9 Nov 2026: "this
// can be made a lot more dense. Let's try a table layout with step and choice"): one row per
// question, a hairline between rows, no help sentences. `n`: the step number (accent colour).
export const StepLabel = ({ n = null, id, children, saved = 0 }) => (
  <div className="rw-sl" id={id}>
    <span>{n != null && <><span className="rw-stepn">{n}</span> · </>}{children}</span>
    <SavedMark saved={saved} />
  </div>
);

const SCHEDULED = ["on_condition", "fixed_interval", "failure_finding"];
const FINDS_HERE = ["on_condition", "failure_finding"];
const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;
// "every 6 months", or "on event: 120 mm on POOL-RAIN" for a task raised by an event.
const every = (t) => everyText(t);
const KIND_LABEL = { ...OUTCOME_LABEL, redesign: "Redesign (until the change is made)" };
// A task name of each kind, shown in the empty box.
const NAME_EG = { on_condition: "e.g. Look for frayed strands", failure_finding: "e.g. Sound the alarm", fixed_interval: "e.g. Replace the lamp" };
const LOCKED = "Answer step 2 first: what's worth doing depends on the consequence.";
// "Task(s) worth doing" is on for a decision with tasks (a kind, or a combination; Derryn,
// 9 Nov 2026). Tasks linked before any decision don't make it so: a tap adopts them.
const scheduledDecision = (d) => !!d && (isCombination(d) || SCHEDULED.includes(d.outcome));
const fromDecision = (d) => ({
  outcome: d?.outcome || null, noTask: DEFAULT_OUTCOMES.includes(d?.outcome), rtfBasis: d?.rtf_basis || null,
  yes: scheduledDecision(d),
});
// What a confirm says about the tasks a change takes off the failure mode.
function droppedWords(going) {
  return going.map((t) => (t.shared_with
    ? `“${t.name}” also serves ${plural(t.shared_with, "other failure mode")}, so it stays with them: only this failure mode comes off it.`
    : `“${t.name}” serves only this failure mode, so it is retired. It stays in the history and can be restored.`)).join(" ");
}

// Takes a task off a failure mode, after asking: a combination's member comes off the
// decision with its task (the others kept by their task); any other task is retired, or
// unlinked when it serves other modes too. Resolves true once it's done.
export async function removeTaskFromMode({ confirm, ops, mode, task, onSaid }) {
  const d = mode.ref.decision || null;
  const without = d ? decisionWithoutMember(d, task.id) : null;
  const ok = await confirm({
    title: "Remove this task?", body: droppedWords([task]), confirmLabel: task.shared_with ? "Remove from this failure mode" : "Retire the task",
    pendingLabel: "Removing…", failedWhat: "remove it",
    run: () => (without ? ops.decide(mode, { consequence: mode.ref.consequence || null, decision: without }) : ops.removeTask(mode, task)).then(() => true),
  });
  if (ok) onSaid?.(task.shared_with ? "Removed the task from this failure mode." : "Retired the task.");
  return !!ok;
}

// The interval calculator for a failure mode's tasks: `link(task, kind, fill)` is the
// "Calculate…" beside a task's interval (none where it can't be used), `dialog` the
// calculator while it's open. Its "Use N unit" writes the interval on the task (or into
// the form being changed: `fill`), adds one paragraph on how it was worked out to the
// failure mode's notes and rationale, and, when the decision has no evidence yet, saves
// the calculation as a strategy analysis linked as its evidence.
// Using a worked-out interval (the calculator's "Use N unit", in a dialog or in place): the interval
// on the task (or into a form: `fill`), how it was worked out added to the failure mode's notes, and
// the calculation saved as this task's evidence when it has none, or when its evidence is an
// earlier calculation (the new one replaces it: the calculation is kept with the task). Each task
// keeps its own: a combination's other tasks keep theirs (decisionWithTaskEvidence).
export async function applyInterval({ r, ops, task, fill = null, onSaid }, { value, unit, line, analysis }) {
  const d = r.ref.decision || null;
  const mine = d ? taskEvidence(d, task?.id) : null;
  const member = !isCombination(d) || d.outcomes.some((o) => o.task_id === task?.id);
  let linked = false;
  let gone = [];
  if (d && member && (!mine || mine.type === "strategy_analysis")) {
    const kept = await saveStrategyAnalysis(analysis.name, analysis.kind, analysis.inputs);
    await ops.decide(r, { consequence: r.ref.consequence || null, decision: decisionWithTaskEvidence(d, task?.id, { type: "strategy_analysis", id: kept.id }) }, { noted: true });
    gone = calculationReplaces(d, task?.id, analysis.name);
    linked = true;
  }
  if (fill) fill(value, unit);
  else await ops.editTask(task.id, { interval: value, unit });
  await ops.set(r, "notes", notesWith(r.ref.notes, [...goneLines(gone), line]));
  onSaid?.(`${fill ? "Put the interval in the form" : "Saved the interval"} and added how it was worked out to the notes${linked ? ", with the calculation" : ""}.${goneSaid(gone)}`);
}

function useIntervalCalc({ r, ops, can, busy = false, onSaid }) {
  const [calc, setCalc] = useState(null); // {task, kind, fill?}
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  useEffect(() => setCalc(null), [r.key]);
  const useInterval = async (payload) => {
    await applyInterval({ r, ops, task: calc.task, fill: calc.fill, onSaid }, payload);
    if (alive.current) setCalc(null);
  };
  const link = (t, kind, fill = null) => (t?.id && can && ops?.editTask && ops?.set && calculatorFor(kind) ? (
    <button type="button" className="link rim-calc" disabled={busy} aria-label={`Calculate how often to do “${t.name}”`}
            title="Calculate the interval from the failure's numbers" onClick={() => setCalc({ task: t, kind, fill })}>
      Calculate…
    </button>
  ) : null);
  const dialog = calc ? <IntervalCalculator r={r} task={calc.task} kind={calc.kind} onClose={() => setCalc(null)} onUse={useInterval} /> : null;
  return { link, dialog };
}

export default function RcmModeTasks({
  r, ops = null, readOnly = false, addStart = null, onSaid, options = null, own = null, onPick = null, n = 3, onBegin = null,
}) {
  const confirm = useConfirm();
  const d = r.ref.decision || null;
  const tasks = tasksOf(r.ref);
  const answers = modeAnswers(r.ref);
  const answered = !!answers.consequence;
  const can = !readOnly && !!ops?.decide;
  // A decision that schedules nothing (run to failure, accept, redesign) is one card too.
  const cards = d
    ? decisionCardLines(d, tasks).filter((l) => l.task || l.member || (l.key === "decision" && !SCHEDULED.includes(d.outcome)))
    : decisionRows(null, tasks).map((row) => ({
      key: row.key, kind: null, name: row.task.text || row.task.name, every: everyText(row.task) || null, task: row.task, member: null,
    }));
  // A task with a row in the tree is a line linking to it; the rest (run to failure's action,
  // accept, redesign, a task the tree has no row for) stay cards here.
  const rowsHere = modeTaskRows(r.ref);
  const listed = rowsHere.map((x) => ({ key: x.task.id, task: x.task, outcome: x.outcome }));
  const carded = cards.filter((l) => !(l.task?.id && rowsHere.some((x) => x.task.id === l.task.id)));
  const linkedBefore = !d && tasks.some((t) => t.id);
  const [pick, setPick] = useState(() => fromDecision(d));
  const [editing, setEditing] = useState(null); // the task being changed in place
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const [adding, setAdding] = useState(false);
  // "Task(s) worth doing" picked with no task yet: the first task's row, its kind first.
  // Nothing is saved until that task is.
  const [first, setFirst] = useState(false);
  const [saved, setSaved] = useState(0);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  // Another failure mode: everything starts again. The same one read again: the choice follows
  // the decision (a pending "No task is worth doing" stays while none is saved).
  const keyWas = useRef(r.key);
  useEffect(() => {
    if (keyWas.current !== r.key) {
      keyWas.current = r.key;
      setPick(fromDecision(d)); setEditing(null); setAdding(false); setFirst(false); setFailed(null); setSaved(0); setScheduling(false);
      return;
    }
    setPick((p) => (d ? fromDecision(d) : { outcome: null, noTask: p.noTask && !TASK_ORDER.includes(p.outcome), rtfBasis: null, yes: p.yes }));
    if (scheduledDecision(d)) setFirst(false);
  }, [r.key, d?.outcome, d?.rtf_basis]); // eslint-disable-line react-hooks/exhaustive-deps
  const addable = can && d ? addableOutcomes(d, r.ref) : [];
  const canAdd = addable.length > 0 && tasks.some((t) => t.id);
  // The row menu's Add a task…: "Add a task" opened (when another task can join the decision).
  const opened = useRef(null);
  useEffect(() => {
    if (addStart == null || addStart === opened.current) return;
    opened.current = addStart;
    if (canAdd) setAdding(true);
  }, [addStart, canAdd]);
  // A decision whose task is done on an event, with no interval (e.g. "every manual shock
  // dose"): its words are saved but no task is scheduled. Shown as the saved task it is, "on
  // an event", with "Set how often…" opening the task form; not as a form left open.
  const eventTask = onlyOnEvent(d, tasks);
  const [scheduling, setScheduling] = useState(false);
  // A first task wanted: a scheduled decision whose task has gone, or "Task(s) worth doing"
  // picked on a mode with no task.
  const needsFirst = can && ((d && !isCombination(d) && SCHEDULED.includes(d.outcome) && !tasks.some((t) => t.id) && (!eventTask || scheduling))
    || (first && pick.yes && !scheduledDecision(d)));
  // The first task's form is up, before there's any decision: the steps over it can give way.
  useEffect(() => { onBegin?.(first); }, [first]); // eslint-disable-line react-hooks/exhaustive-deps
  const kindsHere = allowedChoices(TASK_ORDER, answers.hidden, answers.consequence);
  const decide = (decision) => ops.decide(r, { consequence: r.ref.consequence || null, decision });
  const errorText = (e) => saveErrorText(e, { offline: navigator.onLine === false });

  // A tap in "Which task is worth doing?": saved when it makes a whole decision (run to failure
  // waits for its reason); "No task is worth doing" alone waits for what's done instead.
  const choose = async (next) => {
    if (busy || !can) return;
    const prev = pick;
    setFailed(null);
    if (next.yes) {
      // "Task(s) worth doing": tasks a decision has already make it so; tasks linked before any
      // decision are adopted (the first, of its own kind); otherwise the first task's row opens.
      setPick(next);
      if (scheduledDecision(d)) return;
      if (linkedBefore) {
        const t = tasks.find((x) => x.id);
        const kind = kindsHere.includes(t.outcome) ? t.outcome : kindsHere[0];
        setBusy(true);
        try {
          await decide(decisionWithOutcome(null, tasks, kind));
        } catch (e) {
          if (alive.current) { setBusy(false); setPick(prev); setFailed(errorText(e)); }
          return;
        }
        if (!alive.current) return;
        setBusy(false);
        setSaved((x) => x + 1);
        onSaid?.("Saved the decision.");
        return;
      }
      setFirst(true);
      return;
    }
    if (!next.noTask && !next.outcome && prev.yes && !scheduledDecision(d)) {
      // "Task(s) worth doing" taken back before any task was saved: as it was.
      setFirst(false);
      setPick(fromDecision(d));
      return;
    }
    setFirst(false);
    setPick(next);
    let target; // the outcome to save; null clears the decision; undefined saves nothing
    if (next.outcome && (next.outcome !== "rtf" || next.rtfBasis)) target = next.outcome;
    else if (!next.outcome && !next.noTask) target = d ? null : undefined;
    else if (next.noTask && !next.outcome && d && DEFAULT_OUTCOMES.includes(d.outcome)) target = null;
    if (target === undefined) return;
    const decision = target ? decisionWithOutcome(d, tasks, target, next.rtfBasis) : null;
    const going = tasksDropped(d, tasks, target);
    const said = (target ? "Saved the decision." : "Cleared the decision.") + goneSaid(evidenceGone(d, decision));
    if (going.length) {
      const ok = await confirm({
        title: target ? "Change the decision?" : "Clear the decision?",
        body: `${target ? "The new decision schedules no task for" : "With no decision, nothing is scheduled for"} ${going.length === 1 ? "this task" : "these tasks"}. ${droppedWords(going)}`,
        confirmLabel: target ? "Change the decision" : "Clear the decision",
        pendingLabel: "Saving…", failedWhat: "save it", run: () => decide(decision).then(() => true),
      });
      if (!alive.current) return;
      if (!ok) { setPick(prev); return; }
    } else {
      setBusy(true);
      try {
        await decide(decision);
      } catch (e) {
        if (alive.current) { setBusy(false); setPick(prev); setFailed(errorText(e)); }
        return;
      }
      if (!alive.current) return;
      setBusy(false);
    }
    setSaved((n) => n + 1);
    onSaid?.(said);
  };

  // What's done when a check finds it (a card's "Then, if found"), saved with the decision.
  const saveFound = (l, text) => decide(decisionWithOnFound(d, l.found.at, text));

  const submitEdit = (task, l) => async (body, found) => {
    if (busy) return false;
    setBusy(true);
    setFailed(null);
    try {
      await ops.editTask(task.id, body);
      if (l.found && found !== undefined && found !== (l.found.text || "")) await saveFound(l, found);
      if (alive.current) { setBusy(false); setEditing(null); }
      onSaid?.("Saved the task.");
      return true;
    } catch (e) {
      if (alive.current) { setBusy(false); setFailed(errorText(e)); }
      return false;
    }
  };

  const { link: calcLink, dialog: calcDialog } = useIntervalCalc({ r, ops, can, busy, onSaid });
  const remove = (t) => removeTaskFromMode({ confirm, ops, mode: r, task: t, onSaid });

  // The task rows under this failure mode in the tree: listed here as links to them.
  const rowTasks = new Set(rowsHere.map((x) => x.task.id));
  // A task saved from a form here: picked in the tree once the read brings it (a new id).
  const pickNew = useRef(null);
  const taskIds = tasks.map((t) => t.id).filter(Boolean).join(",");
  useEffect(() => {
    const before = pickNew.current;
    if (!before) return;
    const fresh = tasks.find((t) => t.id && !before.has(t.id) && rowTasks.has(t.id));
    if (!fresh) return;
    pickNew.current = null;
    onPick?.(taskKey(r.key, fresh.id));
  }, [taskIds]); // eslint-disable-line react-hooks/exhaustive-deps
  const watching = (save) => (member) => {
    pickNew.current = new Set(tasks.map((t) => t.id).filter(Boolean));
    return save(member).catch((e) => { pickNew.current = null; throw e; });
  };

  const card = (l) => {
    const t = l.task;
    const role = roleLine(l, r.ref.notes);
    if (t && editing === t.id && can) {
      return (
        <li key={l.key} className="rim-line rim-card rim-one editing">
          <TaskEditCard key={t.id} r={r} task={t} lead={role.lead} busy={busy} failed={failed}
                        calculate={(fill) => calcLink(t, l.outcome || t.outcome || d?.outcome, fill)}
                        found={l.found ? { label: ROLE[l.outcome].then, text: l.found.text } : null}
                        onCancel={() => { setEditing(null); setFailed(null); }} onSubmit={submitEdit(t, l)} />
        </li>
      );
    }
    // Run to failure's action on failure is edited in its card (`own`); accept and redesign read the notes.
    const ownHere = l.key === "decision" && d?.outcome === "rtf" && own;
    const empty = l.task || ownHere ? null : l.outcome === "accept" ? "Say why in Notes and rationale above"
      : l.outcome === "redesign" ? "Say what's to change in Notes and rationale above"
        : l.outcome === "rtf" ? "Say what's done when it fails" : null;
    const name = ownHere ? null : role.name;
    const acts = t?.id && can ? (
      <RowMore name={t.name}
               actions={[{ id: "edit", label: "Edit…", disabled: busy, reason: busy ? "Saving…" : undefined,
                           onSelect: () => { setFailed(null); setAdding(false); setEditing(t.id); } }]}
               deleteLabel={t.shared_with ? "Remove from this failure mode…" : "Remove…"}
               deleteReason={busy ? "Saving…" : undefined} onDelete={() => remove(t)} />
    ) : null;
    const chips = t && (t.shared_with || t.package);
    const calcHere = role.every ? calcLink(t, l.outcome || t?.outcome || d?.outcome) : null;
    return (
      <li key={l.key} className="rim-line rim-card rim-one">
        <div className="rim-r1">
          <span className="rim-tname rim-r1-body">
            {role.lead && <span className="rim-trole">{role.lead}</span>}
            {role.lead && (name || role.every || (!name && empty)) ? " " : null}
            {name || (empty && <span className="rim-empty">{empty}</span>)}
            {(name || empty) && role.every ? " · " : null}
            {role.every && <span className="rim-tevery">{role.every}</span>}
          </span>
          {calcHere && <span className="rim-tcalc">{calcHere}</span>}
          {acts && <span className="rim-tacts">{acts}</span>}
        </div>
        {ownHere && <div className="rim-own">{own}</div>}
        {l.found && t && (
          <FoundLine key={`${r.key}:${l.key}:found`} label={ROLE[l.outcome].then} value={l.found.text}
                     can={can} onSave={(text) => saveFound(l, text).then(() => onSaid?.("Saved what's done when it's found."))} />
        )}
        {(t?.instructions || chips) && (
          <div className="rim-r3">
            {t?.instructions && <Instructions text={t.instructions} />}
            {chips ? (
              <span className="rim-chips">
                {t.shared_with ? <Chip title={taskServesTip(t)}>{taskSharedText(t)}</Chip> : null}
                {t.package && (
                  <Link className="chip chip-neutral chip-btn" title={`Done on this work package's visits: open it in ${tabPlace("maintenance")}`}
                        to={explorerPath(t.package.subject?.kind === "location" ? "locations" : "positions",
                                         { sel: t.package.subject?.id, tab: "maintenance", mpkg: t.package.id })}>
                    In: {t.package.name}
                  </Link>
                )}
              </span>
            ) : null}
          </div>
        )}
      </li>
    );
  };

  // Rows of the steps grid ("step | choice", Details): the task worth doing, the tasks, the
  // evidence. Each label cell names its row; the evidence cell is a group named by its label.
  const yesNow = pick.yes && !pick.noTask;
  // Run to failure, accept or redesign on its own: its card sits under the chips, in step 3.
  const defaultCards = d && !scheduledDecision(d) ? carded : [];
  const hasTasks = needsFirst || (eventTask && !scheduling) || (yesNow && (listed.length > 0 || (scheduledDecision(d) && carded.length > 0) || canAdd))
    || (!d && cards.length > 0);
  return (
    <div className={"rim-step rw-sg" + (editing ? " has-edit" : "")}>
      <StepLabel n={n} saved={saved}>Task worth doing?</StepLabel>
      <div className="rw-sc">
        <TaskChoice options={options} hidden={answers.hidden} consequence={answers.consequence} value={pick} onChange={choose}
                    disabled={!can || !answered || busy} locked={answered ? null : LOCKED} moveOnly bare />
        {failed && !editing && <p className="field-error" role="alert">{failed}</p>}
        {defaultCards.length > 0 && <ul className="rim-lines rim-cards" aria-label="The decision's action">{defaultCards.map(card)}</ul>}
      </div>
      {hasTasks && (
        <>
          <StepLabel>Tasks</StepLabel>
          <div className="rw-sc rim-tasks-cell">
            {eventTask && !needsFirst && (
              <ul className="rim-lines rim-cards" aria-label="The decision's task">
                <li className="rim-line rim-card rim-one">
                  <div className="rim-r1">
                    <span className="rim-tname rim-r1-body">
                      {ROLE[d.outcome]?.lead && <><span className="rim-trole">{ROLE[d.outcome].lead}</span>{" "}</>}
                      {String(d.task).trim()} · <span className="rim-tevery" title="No interval: it's done each time the event happens, not on a schedule.">on an event</span>
                    </span>
                    {can && (
                      <span className="rim-tacts">
                        <button type="button" className="link" disabled={busy} aria-label={`Set how often to do “${String(d.task).trim()}”`}
                                onClick={() => { setFailed(null); setScheduling(true); }}>Set how often…</button>
                      </span>
                    )}
                  </div>
                  {FINDS_HERE.includes(d.outcome) && (
                    <FoundLine key={`${r.key}:event:found`} label={ROLE[d.outcome].then} value={d.on_found || ""} can={can}
                               onSave={(text) => decide(decisionWithOnFound(d, 0, text)).then(() => onSaid?.("Saved what's done when it's found."))} />
                  )}
                </li>
              </ul>
            )}
            {needsFirst && (
              <div className="rim-card rim-one editing" role="group" aria-label="The decision's task">
                <NewTaskCard key={`${r.key}:${d?.outcome || "first"}`} r={r} d={d} ops={ops}
                             kinds={kindsHere} kind={SCHEDULED.includes(d?.outcome) ? d.outcome : null}
                             start={{ name: SCHEDULED.includes(d?.outcome) ? d.task || "" : "", interval: SCHEDULED.includes(d?.outcome) ? d.interval ?? "" : "" }}
                             onSave={watching((member) => decide(decisionWithNewFirst(d, member)))}
                             onCancel={first ? () => { setFirst(false); setPick(fromDecision(d)); } : eventTask ? () => setScheduling(false) : null}
                             onDone={(said) => { setFirst(false); setScheduling(false); setSaved((x) => x + 1); onSaid?.(said); }} />
              </div>
            )}
            {d && listed.length > 0 && <TaskList r={r} lines={listed} label="The decision's tasks" onPick={onPick} ops={ops} can={can} onSaid={onSaid} />}
            {scheduledDecision(d) && carded.length > 0 && <ul className="rim-lines rim-cards" aria-label="The decision's action">{carded.map(card)}</ul>}
            {!d && cards.length > 0 && (
              <>
                <h4 className="rim-before">Tasks linked before the decision</h4>
                {listed.length > 0 && <TaskList r={r} lines={listed} label="Tasks linked before the decision" onPick={onPick} ops={ops} can={can} onSaid={onSaid} />}
                {carded.length > 0 && <ul className="rim-lines rim-cards" aria-label="Other tasks linked before the decision">{carded.map(card)}</ul>}
              </>
            )}
            {canAdd && yesNow && !editing && (adding ? (
              <div className="rim-card rim-one rim-adding editing" role="group" aria-label="Add a task">
                <NewTaskCard r={r} d={d} ops={ops} kinds={addable}
                             onSave={watching((member) => decide(decisionWithMember(d, member)))}
                             onCancel={() => setAdding(false)}
                             onDone={(said) => { setAdding(false); onSaid?.(said); }} />
              </div>
            ) : (
              // The same dashed full-width add row as the tree's lists (Derryn, 9 Nov 2026).
              <button type="button" className="add-row rim-addrow" disabled={busy}
                      onClick={(e) => { if (e.detail < 2) { setFailed(null); setAdding(true); } }}>
                <PlusIcon />Add a task
              </button>
            ))}
            <TaskCosts tasks={tasks} decision={d} positionId={r.ref.position_id} />
            {calcDialog}
          </div>
        </>
      )}
    </div>
  );
}

// What each of the mode's tasks costs each time, read from the task on its position (the
// Maintenance tab, where it's set: typed, or from its LSA), never asked for again here; and a
// line where a saved calculation behind the decision used another figure (the decision keeps
// its saved numbers until it's calculated again).
function TaskCosts({ tasks, decision, positionId }) {
  const location = useLocation();
  const shown = (tasks || []).filter((t) => t.id && t.cost);
  const changed = decision?.cost_changed || [];
  if (!shown.length && !changed.length) return null;
  const open = (t) => explorerHere(location.pathname, location.search, { sel: t.position_id || positionId, tab: "maintenance", mtask: t.id });
  return (
    <div className="rim-costs" role="group" aria-label="What the tasks cost">
      {shown.map((t) => (
        <p key={t.id} className="text-muted rim-cost">
          {taskCostLine(t, money)} <Link to={open(t)}>{t.cost.amount == null ? "Set it" : "Change"}</Link>
          {needsRate(t.cost) && <> · <Link to={explorerHere(location.pathname, location.search, { sel: t.position_id || positionId, tab: "maintenance", rates: "1" })}>Trade rates…</Link></>}
        </p>
      ))}
      {changed.map((c) => (
        <p key={`${c.task_id}:${c.analysis_id}`} className="rim-cost rim-cost-changed" role="note">{costChangedText(c, money)}</p>
      ))}
    </div>
  );
}

// ---- one card shape in every state (Derryn, 10 Nov 2026) ---------------------------
// "The final box changes appearance": a task's card is the same three rows whether it
// is shown, being changed or not made yet. Row 1: the role ("Check:", "Do:", …) and
// the task, with "every N unit"; its links (Edit, Remove) or Save at the right. Row 2,
// for a check: "Then, if found:" (or "Then, if failed:") and what's done. Row 3, quiet:
// the instructions' first line and the chips, or, while it's changed, its other fields.
// Changing or making a task puts inputs exactly where the words were.

function Row1({ lead, children, acts = null }) {
  return (
    <div className="rim-r1">
      <div className="rim-r1-body">
        {lead && <span className="rim-trole">{lead}</span>}
        {children}
      </div>
      {acts && <span className="rim-tacts">{acts}</span>}
    </div>
  );
}

function Row2({ lead, id, children, hideLabel = false }) {
  return (
    <div className="rim-r2">
      <label className={hideLabel ? "sr-only" : "rim-trole"} htmlFor={id}>{lead}</label>
      {children}
    </div>
  );
}

// "every [6] [months]" in row 1: where the card's "· every 6 months" is.
function EveryInputs({ interval, unit, onInterval, onUnit, busy, invalid = false }) {
  const units = INTERVAL_UNITS.includes(unit) ? INTERVAL_UNITS : [unit, ...INTERVAL_UNITS];
  // One control, the number and its unit (QuantityInput), sized to the number and left-aligned.
  return (
    <span className="rim-every">
      <span className="text-muted sm" aria-hidden="true">every</span>
      <QuantityInput label="Interval" value={interval} onChange={onInterval} units={units} unit={unit} onUnitChange={onUnit}
                     unitLabel="Interval unit" chars={5} placeholder="e.g. 6" disabled={busy} invalid={invalid} />
    </span>
  );
}

// The reason an interval can't be kept ("" when it can).
function intervalWhy(raw) {
  const n = Number(raw);
  if (String(raw).trim() === "") return "Enter how often: an interval above 0.";
  return Number.isFinite(n) && n > 0 ? "" : "Enter an interval above 0.";
}

// A task for the decision not made yet, in the card's shape: with `kinds` (another task
// for a combination) its kind first as chips; then "New task · Existing task"; row 1 the
// role and a new task's name and how often (Enter saves), or the picker of a task on
// this position or above it (it keeps its own interval for every mode it serves); row 2,
// for a check, what's done when it finds it. A redesign needs no task: the others stand
// in until the change is made. `onSave(member)` writes it ({outcome, task, interval,
// interval_unit, on_found?}, {outcome, task_id, on_found?} or {outcome}) and returns a
// promise; a refusal shows here with everything as typed. Escape cancels (when it can be).
function NewTaskCard({ r, d, ops, kind: fixed = null, kinds = null, start = {}, onSave, onCancel = null, onDone }) {
  // Starts on a kind the decision doesn't have yet (any kind may come again, a click away).
  // The first task of a mode with no decision yet starts with no kind ticked (unless only one
  // is allowed): the kind is the RCM choice itself, so it's never pre-chosen for the user.
  const [kind, setKind] = useState(() => {
    if (fixed) return fixed;
    if (!d) return kinds?.length === 1 ? kinds[0] : null;
    const have = isCombination(d) ? d.outcomes.map((o) => o.outcome) : [d?.outcome];
    return kinds?.find((k) => !have.includes(k)) || kinds?.[0];
  });
  const [use, setUse] = useState("new"); // "new" | "existing"
  const [name, setName] = useState(start.name || "");
  const [interval, setInterval_] = useState(start.interval != null ? String(start.interval) : "");
  const [unit, setUnit] = useState(() => startUnit(d || {}));
  const [unitPicked, setUnitPicked] = useState(!!start.interval); // chosen here (or the decision's own), not where the box starts
  const [choices, setChoices] = useState(null);
  const [picked, setPicked] = useState("");
  const [found, setFound] = useState("");
  // "First due", folded behind a link: most tasks start one interval from today.
  const [dueOpen, setDueOpen] = useState(false);
  const [due, setDue] = useState("");
  // "Calculate…" before the task exists: the calculator beneath the form, its answer in the interval
  // box; the calculation is kept as the task's evidence once it's saved with that interval.
  const [calcOpen, setCalcOpen] = useState(false);
  const [worked, setWorked] = useState(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const [tried, setTried] = useState(false);
  const alive = useRef(true);
  const dueId = `rim-due${useId()}`;
  useEffect(() => () => { alive.current = false; }, []);
  const foundId = `rim-found${useId()}`;
  const scheduled = SCHEDULED.includes(kind);
  useEffect(() => {
    if (use !== "existing" || choices !== null) return undefined;
    let on = true;
    ops.modeTasks(r).then((out) => { if (on) setChoices(out.available || []); },
      (e) => { if (on) { setChoices([]); setFailed(saveErrorText(e, { offline: navigator.onLine === false })); } });
    return () => { on = false; };
  }, [use, choices, ops, r]);
  const n = Number(interval);
  const asksDue = scheduled && use === "new" && takesStart({ unit });
  const why = !kind ? "Choose the kind of task." : !scheduled ? null
    : use === "existing" ? (picked ? null : "Choose a task.")
      : !name.trim() ? "Name the task." : intervalWhy(interval) || (asksDue && startWhy(due)) || null;
  const canWork = scheduled && use === "new" && !!calculatorFor(kind) && !!ops?.set;
  useEffect(() => { setCalcOpen(false); setWorked(null); }, [kind, use]);
  const hint = kinds && scheduled && use === "new" ? secondTaskHint(r) : null;
  const here = r.ref.position_id;
  const save = async (e) => {
    e?.preventDefault();
    setTried(true);
    if (busy || why) return;
    const said = findsSomething(kind) && found.trim() ? { on_found: found.trim() } : {};
    const member = !scheduled ? { outcome: kind }
      : use === "existing" ? { outcome: kind, task_id: picked, ...said }
        : { outcome: kind, task: name.trim(), interval: n, interval_unit: unit, ...said };
    setBusy(true);
    setFailed(null);
    const before = [...(r.ref.tasks || []), ...(r.ref.decision?.tasks || [])].map((t) => t.id);
    try {
      const out = await onSave(member);
      // A first due date: set on the task just made (the decision makes it; then its start).
      const made = asksDue && due.trim() ? madeTask(before, out, member.task) : null;
      if (made) await ops.editTask(made.id, startBody(due));
      let said = use === "existing" && scheduled ? "Linked the task." : "Added the task.";
      const gone = goneSaid(evidenceGone(d, out?.decision));
      if (canWork && worked && worked.value === n && worked.unit === unit) {
        const task = madeTask(before, out, member.task);
        // The task is made whatever happens here: what couldn't be kept is said, not refused.
        said = await applyInterval({ r: { ...r, ref: { ...r.ref, ...out } }, ops, task, fill: () => {} }, worked)
          .then(() => "Added the task, with how its interval was worked out.",
            (err) => `Added the task. Its calculation wasn't kept: ${saveErrorText(err, { offline: navigator.onLine === false })}`);
      }
      if (alive.current) setBusy(false);
      onDone?.(said + gone);
    } catch (err) {
      if (!alive.current) return;
      setBusy(false);
      setFailed(saveErrorText(err, { offline: navigator.onLine === false }));
    }
  };
  const acts = (
    <>
      {onCancel && <button type="button" className="secondary sm" onClick={onCancel} disabled={busy}>Cancel</button>}
      {/* While the calculator is open, its Use is the one primary. */}
      <button type="submit" className={calcOpen ? "secondary sm" : "sm"} disabled={busy} aria-busy={busy || undefined}>
        {busy ? "Saving…" : use === "existing" && scheduled ? "Link task" : "Save"}
      </button>
    </>
  );
  return (
    <>
    <form className="rim-tform rim-addform rim-onecard" onSubmit={save}
          onKeyDown={(e) => {
            if (e.key !== "Escape" || !onCancel || busy) return;
            e.preventDefault();
            e.stopPropagation(); // the form closes, not the panel
            onCancel();
          }}>
      {(kinds || scheduled) && (
        <div className="rim-top">
          {kinds && (
            <ChoiceChips label="Kind of task" autoFocus value={kind} disabled={busy}
                         options={kinds.map((k) => ({ value: k, label: KIND_LABEL[k] || k }))}
                         onChange={(v) => { if (v) setKind(v); }} />
          )}
          {scheduled && (
            <ChoiceChips label="New or existing task" className="rim-seg" value={use} disabled={busy}
                         options={[{ value: "new", label: "New task" }, { value: "existing", label: "Existing task" }]}
                         onChange={(v) => { if (v) { setFailed(null); setUse(v); } }} />
          )}
        </div>
      )}
      <Row1 lead={ROLE[kind]?.lead} acts={acts}>
        {!kind ? (
          <span className="rim-empty">Choose the kind of task first.</span>
        ) : !scheduled ? (
          <span className="rim-empty">the other task stands in until the change is made. Say what's to change in Notes and rationale, under the title.</span>
        ) : use === "new" ? (
          <>
            <TextInput className="rim-in-name" value={name} readOnly={busy} placeholder={NAME_EG[kind] || "e.g. Replace the lamp"} aria-label="Task"
                       aria-invalid={tried && !name.trim() ? "true" : undefined} onChange={(e) => setName(e.target.value)} />
            <EveryInputs interval={interval} unit={unit} onInterval={setInterval_} onUnit={(u) => { setUnit(u); setUnitPicked(true); }} busy={busy}
                         invalid={tried && !!intervalWhy(interval)} />
            {canWork && (
              <button type="button" className="link" disabled={busy} aria-expanded={calcOpen} onClick={() => setCalcOpen((o) => !o)}>
                {calcOpen ? "Close the calculator" : "Calculate…"}
              </button>
            )}
          </>
        ) : choices === null ? <Loading inline label="Reading the tasks…" /> : choices.length === 0 ? (
          <span className="rim-empty">No other task on this position or above it: choose New task.</span>
        ) : (
          <Select className="rim-in-name" value={picked} disabled={busy} onChange={(e) => setPicked(e.target.value)} aria-label="Existing task">
            <option value="">Choose a task…</option>
            {choices.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}{every(t) ? ` · ${every(t)}` : ""}{t.position?.id !== here ? ` · on ${t.position?.name}` : ""}{t.serves ? ` · serves ${plural(t.serves, "failure mode")}` : ""}
              </option>
            ))}
          </Select>
        )}
      </Row1>
      {scheduled && findsSomething(kind) && (
        <Row2 lead={ROLE[kind].then} id={foundId}>
          <TextInput id={foundId} value={found} readOnly={busy} placeholder={FOUND_EMPTY} maxLength={500} onChange={(e) => setFound(e.target.value)} />
        </Row2>
      )}
      {asksDue && (dueOpen ? (
        <Row2 lead="First due" id={dueId}>
          <TextInput id={dueId} type="date" value={due} readOnly={busy} autoFocus
                     aria-invalid={tried && startWhy(due) ? "true" : undefined} onChange={(e) => setDue(e.target.value)} />
        </Row2>
      ) : (
        <button type="button" className="link rim-tquietlink" disabled={busy} onClick={() => setDueOpen(true)}>
          Set when it's first due…
        </button>
      ))}
      {scheduled && use === "new" && !calcOpen && <CounterCheck positionId={here} unit={unit} />}
      {(hint || (use === "existing" && scheduled) || failed || (tried && why && !busy)) && (
        <div className="rim-r3">
          {hint && <p className="rw-fhelp text-muted xs">{hint}</p>}
          {use === "existing" && scheduled && <p className="rw-fhelp text-muted xs">It keeps its own interval for every failure mode it serves.</p>}
          {failed && <p className="field-error" role="alert">{failed}</p>}
          {tried && why && !busy && <p className="rim-why text-muted xs">{why}</p>}
        </div>
      )}
    </form>
    {canWork && calcOpen && (
      <IntervalCalculator inline r={r} task={{ name, unit: unitPicked || interval !== "" ? unit : null }} kind={kind} onClose={() => setCalcOpen(false)}
                          onUse={async (payload) => {
                            setInterval_(String(payload.value));
                            setUnit(payload.unit);
                            setWorked(payload);
                            setCalcOpen(false);
                          }} />
    )}
    </>
  );
}

// Changing a task (its card's Edit), in the card's shape: row 1 its name and how
// often in place of the words; row 2, for a check, what's done when it finds it;
// row 3 its other fields: what raises it (every interval, or an event: a reading past
// a limit, or an event logged by name; taskTrigger.js), a task by use's measurement
// (what it counts, with the last-done reading on a new one) and its instructions.
// Saved once (the button says so until the server answers); a refusal shows here with
// everything as typed.
function TaskEditCard({ r, task, lead, busy, failed, found = null, calculate = null, onCancel, onSubmit }) {
  const d = r.ref.decision;
  const [name, setName] = useState(task?.name || "");
  const [interval, setInterval_] = useState(task?.interval != null ? String(task.interval) : "");
  const [unit, setUnit] = useState(task?.unit || startUnit(d || {}));
  const [foundText, setFoundText] = useState(found?.text || "");
  // The kind of task is the decision's (the chip in step 3), never asked again here.
  const outcome = task?.outcome || (d && SCHEDULED.includes(d.outcome) ? d.outcome : "");
  const [instructions, setInstructions] = useState(task?.instructions || "");
  const [meas, setMeas] = useState({ body: null, error: null });
  const [trig, setTrig] = useState(() => triggerState(task));

  const foundId = `rim-found${useId()}`;

  const nameBox = useRef(null);
  useEffect(() => {
    // Focused, its start in view (a long name isn't shown scrolled to its end).
    const el = nameBox.current;
    el?.focus();
    if (el) el.scrollLeft = 0;
  }, []);
  const n = Number(interval);
  const timed = asksInterval(trig);
  const intervalOk = !timed || (interval.trim() !== "" && Number.isFinite(n) && n > 0);
  const can = !!name.trim() && intervalOk && !triggerWhy(trig) && !busy && !meas.error;
  const why = busy ? null : !name.trim() ? "Name the task first."
    : timed && interval.trim() === "" ? "Enter how often: an interval above 0."
    : !intervalOk ? "Enter an interval above 0." : triggerWhy(trig) || (meas.error ? "Settle the measurement first." : null);
  const acts = (
    <>
      <button type="button" className="secondary sm" onClick={onCancel} disabled={busy}>Cancel</button>
      <button type="submit" className="sm" disabled={!can} aria-busy={busy || undefined}>{busy ? "Saving…" : "Save task"}</button>
    </>
  );
  return (
    <form className="rim-tform rim-onecard" aria-label={`Change “${task?.name || "the task"}”`} onSubmit={(e) => {
      e.preventDefault();
      if (!can) return;
      onSubmit({ name: name.trim(), ...(timed ? { interval: n, unit } : {}), outcome: outcome || null,
        instructions: instructions.trim(), ...(timed ? meas.body || {} : {}), trigger: triggerBody(trig) },
      found ? foundText.trim() : undefined);
    }}>
      <Row1 lead={lead} acts={acts}>
        <TextInput ref={nameBox} className="rim-in-name" value={name} readOnly={busy} aria-label="Task"
                   placeholder="What to do, e.g. Replace the acid pump" onChange={(e) => setName(e.target.value)} />
        {timed ? (
          <>
            <EveryInputs interval={interval} unit={unit} onInterval={setInterval_} onUnit={setUnit} busy={busy}
                         invalid={interval.trim() !== "" && !(Number.isFinite(n) && n > 0)} />
            {calculate?.((value, u) => { setInterval_(String(value)); setUnit(u); })}
          </>
        ) : <span className="rim-tevery">on an event (below)</span>}
      </Row1>
      {found && (
        <Row2 lead={found.label} id={foundId}>
          <TextInput id={foundId} value={foundText} readOnly={busy} placeholder={FOUND_EMPTY} maxLength={500}
                     onChange={(e) => setFoundText(e.target.value)} />
        </Row2>
      )}
      <div className="rim-r3">
        {task?.shared_with ? (
          <p className="rw-fhelp text-muted xs">It also serves {plural(task.shared_with, "other failure mode")}: the change applies to all of them.</p>
        ) : null}
        {/* What raises the task is the interval unless asked otherwise: a quiet link swaps
            to an event (a reading past a limit, or a logged event) and back (Derryn, 9 Nov 2026). */}
        {/* Raising a task on an event is set on the Maintenance tab (Derryn, 23 Nov 2026): here only
            a task that has one keeps its fields (and Back to every interval). */}
        {trig.mode === "event" && (
          <TriggerFields task={task} trig={trig} setTrig={setTrig} busy={busy}
                         onBack={() => setTrig((x) => ({ ...x, mode: "interval" }))} />
        )}
        {task?.id && timed && (
          <TaskMeasurementField taskId={task.id} unit={unit} disabled={busy} onChange={(body, error) => setMeas({ body, error })} />
        )}
        {meas.error && <p className="field-error" role="alert">{meas.error}</p>}
        <Field label="Instructions" optional>
          <TextArea value={instructions} readOnly={busy} onChange={(e) => setInstructions(e.target.value)} />
        </Field>
        {failed && <p className="field-error" role="alert">{failed}</p>}
        {why && <p className="rim-why text-muted xs">{why}</p>}
      </div>
    </form>
  );
}

// A check's row 2 on its card, shown: "Then, if found:" (or "Then, if failed:") and what's
// done when the check finds it, one line, kept when you leave it or press Enter, "✓ Saved"
// once it is; greyed "Say what's done when the check finds it" while empty. Read-only:
// the words, or that greyed line.
function FoundLine({ label, value, can, onSave, hideLabel = false }) {
  const [draft, setDraft] = useState(value || "");
  const [saved, setSaved] = useState(0);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const sent = useRef(null);
  useEffect(() => { setDraft(value || ""); setError(null); sent.current = null; }, [value]);
  const id = `rim-found${useId()}`;
  if (!can && !busy) {
    return (
      <div className="rim-r2">
        <span className={hideLabel ? "sr-only" : "rim-trole"}>{label}</span> {value || <span className="rim-empty">{FOUND_EMPTY}</span>}
      </div>
    );
  }
  const commit = async () => {
    const text = draft.trim();
    if (busy || text === (value || "") || text === sent.current) return;
    sent.current = text;
    setBusy(true);
    setError(null);
    try {
      await onSave(text);
      setSaved((n) => n + 1);
    } catch (e) {
      sent.current = null;
      setError(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Row2 lead={label} id={id} hideLabel={hideLabel}>
      <TextInput id={id} value={draft} readOnly={busy} placeholder={FOUND_EMPTY} maxLength={500}
                 aria-invalid={error ? "true" : undefined}
                 onChange={(e) => { setDraft(e.target.value); sent.current = null; }} onBlur={commit}
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); commit(); } }} />
      <SavedMark saved={saved} />
      {error && <p className="field-error" role="alert">{error}</p>}
    </Row2>
  );
}

// A task's instructions in row 3: the first line, with "Show all" when there's more.
function Instructions({ text }) {
  const [open, setOpen] = useState(false);
  const [long, setLong] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    const el = box.current;
    if (el && !open) setLong(el.scrollHeight > el.clientHeight + 1);
  }, [text, open]);
  return (
    <>
      <span ref={box} className={"rim-tinst text-muted sm" + (open ? "" : " clamped one")}>{text}</span>
      {(long || open) && (
        <button type="button" className="link rim-tmore" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? "Show less" : "Show all"}
        </button>
      )}
    </>
  );
}

// Step 3's list of the decision's tasks: one line each, its name a link that picks its row
// in the tree (where it's changed), then its kind and how often, quietly.
// A task's kind, as a small chip that changes it (Derryn, 9 Nov 2026: step 3 is a yes or
// no; each task carries its own kind): only the kinds the decision diagram allows for the
// mode's answers, the worth-doing test as its tooltip. A member of the decision changes
// the decision (decisionWithKind); a task outside it changes its own outcome. Read-only,
// or with one kind only: the kind in words.
// Whether a task's kind can be changed here: editable, a kind of task, and another the diagram allows.
export function kindEditable(mode, kind, ops, can) {
  const answers = modeAnswers(mode.ref);
  return !!(can && ops?.decide && TASK_ORDER.includes(kind) && allowedChoices(TASK_ORDER, answers.hidden, answers.consequence, kind).length >= 2);
}

export function KindChip({ mode, task, kind, ops = null, can = false, onSaid = null }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const answers = modeAnswers(mode.ref);
  const kinds = allowedChoices(TASK_ORDER, answers.hidden, answers.consequence, kind);
  const label = OUTCOME_LABEL[kind] || kind;
  const tip = worthLine(kind, answers.hidden, answers.consequence) || undefined;
  if (!kindEditable(mode, kind, ops, can)) return <span className="rim-kindtext" title={tip}>{label}</span>;
  const change = async (next) => {
    const d = mode.ref.decision || null;
    const decision = decisionWithKind(d, tasksOf(mode.ref), task.id, next);
    if (!decision && isMemberTask(d, task.id)) return;
    setBusy(true);
    setFailed(null);
    try {
      if (decision) await ops.decide(mode, { consequence: mode.ref.consequence || null, decision });
      else await ops.editTask(task.id, { outcome: next });
      onSaid?.(`Made “${task.name}” ${String(OUTCOME_LABEL[next] || next).toLowerCase()}.${decision ? goneSaid(evidenceGone(d, decision)) : ""}`);
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Select className="rim-kindchip" aria-label={`Kind of “${task.name || task.text}”`} title={tip} value={kind} disabled={busy}
              onChange={(e) => change(e.target.value)}>
        {kinds.map((k) => <option key={k} value={k}>{OUTCOME_LABEL[k] || k}</option>)}
      </Select>
      {failed && <span className="field-error" role="alert"> {failed}</span>}
    </>
  );
}

// The Tasks row's list (Derryn, 9 Nov 2026: "a small aligned list, one line per task"):
// columns aligned across the tasks: the kind (a compact chip that changes it), the name as
// the link to the task's row (cut short with an ellipsis, its full name as the tooltip,
// never wrapping), how often in the muted colour, then the "Serves N here" and work-package
// chips at the right. What's done when a check finds it isn't repeated here (it's on the
// task's row and panel). At phone width each task stacks: the name over kind · interval.
function TaskList({ r, lines, label, onPick, ops = null, can = false, onSaid = null }) {
  return (
    <ul className="rim-tasklist" aria-label={label}>
      {lines.map((l) => {
        const t = l.task;
        const name = t.name || t.text;
        const when = every(t) || null;
        return (
          <li key={l.key}>
            <span className="rim-tl-kind">
              {l.outcome ? <KindChip mode={r} task={t} kind={l.outcome} ops={ops} can={can} onSaid={onSaid} /> : null}
            </span>
            <span className="rim-tl-name">
              {onPick ? (
                <button type="button" className="link rim-tgo" onClick={() => onPick(taskKey(r.key, t.id))} title={`${name}: show this task in the tree`}>
                  {name}
                </button>
              ) : <span title={name}>{name}</span>}
            </span>
            <span className="rim-tl-when text-muted sm">{when || ""}</span>
            <span className="rim-tl-chips">
              {t.shared_with ? <Chip title={taskServesTip(t)}>{taskSharedText(t)}</Chip> : null}
              {t.package && (
                <Link className="chip chip-neutral chip-btn" title={`Done on this work package's visits: open it in ${tabPlace("maintenance")}`}
                      to={explorerPath(t.package.subject?.kind === "location" ? "locations" : "positions",
                                       { sel: t.package.subject?.id, tab: "maintenance", mpkg: t.package.id })}>
                  In: {t.package.name}
                </Link>
              )}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

// ---- a task's own details (the tree's fifth level) ------------------------------------
// The task row's panel in the failure mode's grid style, "step | choice" (Derryn, 9 Nov
// 2026: "review the UI of the task page"): a fixed muted label column, a hairline between
// rows, one line per row, one column at phone width. The RCM says what and why; how it's done
// (its instructions, labour, tools) is the LSA's, so no instructions here (Logistics links
// there). These are its first rows, each kept as you go:
// - Kind: the kind chip-select (only the kinds the decision diagram allows for the mode);
// - Interval: "every [N] [unit]" edited in place (kept on Enter, leaving it or a new unit),
//   Calculate…, and the quiet "Raise it on an event instead…" (the event's fields appear
//   beneath only when chosen); a task by use says what it counts, changed beneath too;
// - Then, if found (on condition; "Then, if failed" for failure finding): the response.
// Based on, Serves and Logistics are the rows Details adds after them.
//   r     the task's row; mode: its failure mode's row (the decision and the saves go through it)
//   ops   the Explorer's ops (editTask, decide, set)
export function RcmTaskSections({ r, mode, ops, readOnly = false, onSaid, basis = null, rows = null, toolsAt = 0, onTools = null }) {
  const t = r.ref.task || {};
  const outcome = r.ref.outcome || null;
  const d = mode?.ref.decision || null;
  const can = !readOnly && !!ops?.editTask;
  const location = useLocation();
  const [twinCheck, setTwinCheck] = useState(null); // an interval just changed: the same task elsewhere
  const [counted, setCounted] = useState(0); // counters added here: the due date is read again
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const [saved, setSaved] = useState({});
  const markSaved = (k) => setSaved((x) => ({ ...x, [k]: (x[k] || 0) + 1 }));
  useEffect(() => { setFailed(null); setSaved({}); }, [r.key]);
  const errorText = (e) => saveErrorText(e, { offline: navigator.onLine === false });
  const save = async (body, said, mark) => {
    if (busy) return false;
    setBusy(true);
    setFailed(null);
    try {
      await ops.editTask(t.id, body);
      setBusy(false);
      if (mark) markSaved(mark);
      onSaid?.(said);
      return true;
    } catch (e) {
      setBusy(false);
      setFailed(errorText(e));
      return false;
    }
  };
  const eventOnly = onEventOnly(t);
  const found = r.ref.found && findsSomething(outcome) ? r.ref.found : null;
  const then = ROLE[outcome]?.then || "Then, if found:";
  return (
    <>
      {/* Its kind is the chip under the title; a row here only to change it (Derryn, 23 Nov 2026). */}
      {outcome && kindEditable(mode, outcome, ops, can) && (
        <section className="rw-sg rw-steps-first" aria-label="Kind">
          <StepLabel>Kind</StepLabel>
          <div className="rw-sc rim-tcell">
            <KindChip mode={mode} task={t} kind={outcome} ops={ops} can={can} onSaid={onSaid} />
          </div>
        </section>
      )}
      <section className={"rw-sg" + (outcome && kindEditable(mode, outcome, ops, can) ? "" : " rw-steps-first")} aria-label="Interval">
        <StepLabel saved={saved.interval}>Interval</StepLabel>
        <div className="rw-sc rim-tcell">
          <div className="rim-ivline">
            {can && !eventOnly ? (
              <IntervalInline key={`${t.id}:${t.interval}:${t.unit}`} task={t} d={d} busy={busy}
                              onSave={(interval, unit) => save({ interval, unit }, "Saved the interval.", "interval")
                                .then((ok) => { if (ok) setTwinCheck({ taskId: t.id, name: t.name, interval, unit }); })} />
            ) : <span className="rim-tevery">{every(t) || "No interval yet"}</span>}
          </div>
          {/* By use too, once something counts it: its date is read, not set. */}
          {!eventOnly && (
            <RcmTaskDue key={`${t.id}:${counted}`} task={t} can={can && takesStart(t)} busy={busy}
                     onSave={(value) => save(startBody(value), value ? "Saved when it's first due." : "Back to one interval from when it was last done.", "interval")} />
          )}
          {/* What raises it besides its interval (a reading past a limit, an event someone logs) is
              the Maintenance tab's (Derryn, 23 Nov 2026): said here, changed there. */}
          {t.trigger && (
            <p className="text-muted sm wrap-anywhere m-0">
              {eventOnly ? "Only " : "Or "}{triggerText(t.trigger)}{eventOnly ? "" : ", whichever comes first"}.{" "}
              <Link className="rim-quietgo" to={explorerHere(location.pathname, location.search, { sel: t.position_id || mode?.ref.position_id, tab: "maintenance", mtask: t.id })}>
                Change in Maintenance ›
              </Link>
            </p>
          )}
          {can && !eventOnly && <CountsField task={t} busy={busy} rows={rows} onSave={(body) => save(body, "Saved what it counts.", "interval")}
                                             onCounter={(text) => { onSaid?.(text); setCounted((n) => n + 1); ops.reread?.(); }} />}
          {failed && <p className="field-error" role="alert">{failed}</p>}
          {twinCheck && twinCheck.taskId === t.id && (
            <TaskTwins key={`${twinCheck.interval}:${twinCheck.unit}`} {...twinCheck}
                       onDone={(said) => { setTwinCheck(null); if (said) onSaid?.(said); }} />
          )}
        </div>
      </section>
      {/* What the interval rests on, the calculation in place (Derryn, 23 Nov 2026). */}
      {basis && !eventOnly && (
        <section className="rw-sg" aria-label="Interval based on">
          <StepLabel>Interval based on</StepLabel>
          <div className="rw-sc rim-tcell">{basis}</div>
        </section>
      )}
      {found && (
        <section className="rw-sg" aria-label={then.replace(/:$/, "")}>
          <StepLabel>{then.replace(/:$/, "")}</StepLabel>
          <div className="rw-sc rim-tcell">
            <FoundLine key={`${r.key}:found`} label={then} value={found.text} can={!readOnly && !!ops?.decide && !!d} hideLabel
                       onSave={(text) => ops.decide(mode, { consequence: mode.ref.consequence || null, decision: decisionWithOnFound(d, found.at, text) })
                         .then(() => onSaid?.("Saved what's done when it's found."))} />
          </div>
        </section>
      )}
      {(outcome === "on_condition" || outcome === "failure_finding") && t.id && (
        <section className="rw-sg" aria-label="Outcome">
          <StepLabel>Outcome</StepLabel>
          <div className="rw-sc rim-tcell"><TaskReading task={t} can={can} onSaid={onSaid} toolsAt={toolsAt} onTools={onTools} /></div>
        </section>
      )}
      {canSupport(outcome) && t.id && mode?.ref.id && (
        <section className="rw-sg" aria-label="Keeps it on its life">
          <StepLabel saved={saved.support}>Keeps it on its life</StepLabel>
          <div className="rw-sc rim-tcell">
            <ModeSupport task={t} modeId={mode.ref.id} can={can} busy={busy}
                         onSave={(body, said) => save(body, said, "support")} />
          </div>
        </section>
      )}
      {outcome === "fixed_interval" && t.id && mode?.ref.id && !supportsMode(t.support, mode.ref.id) && (
        <section className="rw-sg" aria-label="Leaves it as">
          <StepLabel saved={saved.restore}>Leaves it as</StepLabel>
          <div className="rw-sc rim-tcell">
            <ModeRestoration key={`${t.id}:${mode.ref.id}:${JSON.stringify(t.restorations?.[mode.ref.id] || null)}`}
                             task={t} modeId={mode.ref.id} can={can} busy={busy}
                             onSave={(body, said) => save(body, said, "restore")} />
          </div>
        </section>
      )}
    </>
  );
}

// A check's outcome (Derryn, 23 Nov 2026): qualitative by default (pass or fail, found or not), or a
// reading of a measuring point, an optional extra: "Add a measurement…" picks the point, then one
// line, "Reads: Belt deflection, mm · Change…". Which instrument reads it is the LSA's (a tool line
// naming the point, TaskNeeds), so this is the same record, set from here: `onTools` says it changed, and
// `toolsAt` goes up when the tools were changed under Cost and needs.
function TaskReading({ task, can, onSaid, toolsAt = 0, onTools = null }) {
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(false);
  const [pick, setPick] = useState("");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let on = true;
    getTaskLsa(task.id).then((d) => on && setData(d), () => on && setData({ failed: true }));
    return () => { on = false; };
  }, [task.id, tick, toolsAt]);
  if (!data) return <Loading inline label="Reading…" />;
  if (data.failed) return null;
  const tools = data.task?.resources?.tools || [];
  const reading = tools.find((x) => x.point_id);
  const point = reading ? (data.points || []).find((p) => p.id === reading.point_id) : null;
  // A new one goes on what the task is on, and this check reads it straight away.
  const at = ["position", "item"].includes(data.task?.subject?.kind) ? data.task.subject : null;
  const save = async (pointId, made = null) => {
    setBusy(true);
    setFailed(null);
    try {
      const chosen = made || (data.points || []).find((p) => p.id === pointId);
      const now = (await getTaskLsa(task.id)).task?.resources?.tools || []; // a tool added since stays
      const kept = now.filter((x) => !x.point_id);
      const next = chosen ? [...kept, { name: chosen.name, qty: 1, note: "", point_id: chosen.id }] : kept;
      await updateMaintenanceTask(task.id, { resources: { tools: next } });
      setOpen(false);
      setTick((n) => n + 1);
      onTools?.();
      onSaid?.(chosen ? `It reads ${chosen.name}.` : "It's pass or fail again.");
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="rw-reading">
      <p className="rw-basis-line">
        <span className="rw-basis-text">
          {reading ? `Reads: ${point?.name || reading.name}${point?.unit ? `, ${point.unit}` : ""}` : "Pass or fail, found or not"}
        </span>
        {can && !open && (
          <button type="button" className="link rw-basis-go" onClick={() => { setPick(reading?.point_id || ""); setOpen(true); }}>
            {reading ? "Change…" : "Add a measurement…"}
          </button>
        )}
      </p>
      {open && (
        <div className="stack">
          <Field label="Measuring point it reads">
            <Select value={pick} disabled={busy} onChange={(e) => setPick(e.target.value)}>
              <option value="">{(data.points || []).length ? "None: pass or fail" : "No measuring points here yet"}</option>
              {(data.points || []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.unit ? ` (${p.unit})` : ""}{p.on ? ` · ${p.on}` : ""}</option>)}
            </Select>
          </Field>
          {at && <p className="m-0"><button type="button" className="link" disabled={busy} onClick={() => setAdding(true)}>New measuring point on {at.name}…</button></p>}
          <div className="cluster items-stretch justify-end">
            <button type="button" className="secondary sm" disabled={busy} onClick={() => setOpen(false)}>Cancel</button>
            <button type="button" className="sm" disabled={busy || pick === (reading?.point_id || "")} onClick={() => save(pick)}>{busy ? "Saving…" : "Save"}</button>
          </div>
        </div>
      )}
      {failed && <p className="field-error" role="alert">{failed}</p>}
      {adding && <PointModal target={at} onClose={() => setAdding(false)} onDone={(p) => { setAdding(false); return save(p.id, p); }} />}
    </div>
  );
}

// "Interval based on" (Derryn, 23 Nov 2026): what a task's interval rests on, one line, with its
// evidence's status and one action. The calculation is the evidence: it opens in place
// (IntervalCalculator, inline), started from the one saved with the task, and "Use" saves the
// interval with it (applyInterval). A kind with no calculator links other evidence (`onLink`).
//   mode     the failure mode's row        task, kind   the task and its kind
//   status   the evidence's status chip    saved        the saved evidence's link, kept under it
export function IntervalBasis({ mode, task, kind, ops, can, status = null, saved = null, evidence = null, onLink = null, onSaid }) {
  // ?basis=open (urlAsks.js): the task's saved calculation opens in place, worked out, as the page
  // opens on it (?fm=T:<mode>:<task>). Once: another task opens closed as before.
  const asked = useRef(urlAsk("basis") === "open");
  const [open, setOpen] = useState(asked.current);
  const [got, setGot] = useState(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (asked.current) { asked.current = false; return; }
    setOpen(false);
  }, [task?.id]);
  useEffect(() => {
    let on = true;
    if (!mode?.ref?.id || !task?.id) return undefined;
    getFailureModeIntervalInputs(mode.ref.id, task.id).then((x) => on && setGot(x), () => on && setGot({}));
    return () => { on = false; };
  }, [mode?.ref?.id, task?.id, tick, taskEvidence(mode?.ref?.decision, task?.id)?.id]);
  // This task's saved calculation's own answer ("Check every 60 hours"), read with it.
  const own = taskEvidence(mode?.ref?.decision, task?.id);
  const analysisId = own?.type === "strategy_analysis" ? own.id : null;
  const [headline, setHeadline] = useState(null);
  useEffect(() => {
    let on = true;
    setHeadline(null);
    if (analysisId) getStrategyAnalysis(analysisId).then((a) => on && setHeadline(a?.headline || null), () => {});
    return () => { on = false; };
  }, [analysisId]);
  const line = basisLine(task, got, evidence ? { ...evidence, headline } : null, kind);
  const calc = calculatorFor(kind);
  const action = !can ? null : calc && ops?.editTask && ops?.set ? (
    <button type="button" className="link rw-basis-go" aria-expanded={open} onClick={() => setOpen((o) => !o)}
            aria-label={`${basisAction(line).replace("…", "")}: how often to do “${task.name}”`}>{open ? "Close" : basisAction(line)}</button>
  ) : onLink ? <button type="button" className="link rw-basis-go" onClick={onLink}>{evidence?.artifact_name ? "Change…" : "Link…"}</button> : null;
  return (
    <div className="rw-basis" role="group" aria-label="Interval based on">
      <p className="rw-basis-line">
        <span className="rw-basis-text">{got ? line.text : "Reading…"}</span>
        {action}
        {status && <span className="rw-basis-status">{status}</span>}
      </p>
      {open && (
        <IntervalCalculator inline r={mode} task={task} kind={kind} onClose={() => setOpen(false)}
                            onUse={async (payload) => {
                              await applyInterval({ r: mode, ops, task, onSaid }, payload);
                              setOpen(false);
                              setTick((n) => n + 1);
                            }} />
      )}
      {saved && <p className="text-muted xs rw-basis-saved wrap-anywhere m-0">Saved as {saved}</p>}
    </div>
  );
}

// Servicing and lubrication (a supporting task, taskSupport.js): the task keeps the item on its life
// for this failure mode rather than renewing it. The switch saves at once; its impact if not done,
// reference interval and source are set on the task (Maintenance tab), shown here in words.
function ModeSupport({ task, modeId, can, busy, onSave }) {
  const location = useLocation();
  const s = task.support || null;
  const on = supportsMode(s, modeId);
  const where = explorerHere(location.pathname, location.search, { sel: task.position_id, tab: "maintenance", mtask: task.id });
  const toggle = (next) => {
    const body = modeSupportBody(task, modeId, next);
    if (!Object.keys(body).length) return;
    onSave(body, next ? "Marked as keeping it on its life for this failure mode." : "No longer marked as supporting this failure mode.");
  };
  return (
    <div className="rim-support stack items-start gap-1">
      {can ? (
        <Switch checked={on} disabled={busy} onChange={toggle} label={on ? "Supports this failure mode" : "No: it isn't servicing work for it"}
                ariaLabel="Keeps the item on its life for this failure mode (servicing or lubrication)" />
      ) : <span className="rim-tevery">{on ? "Supports this failure mode" : "No"}</span>}
      {on && (
        <p className="rw-fhelp text-muted xs">
          {impactWords(s?.impact)}
          {s?.impact ? <> <Chip tone={(s.source || "assumed") === "assumed" ? "warning" : "neutral"}>{SOURCE_WORD[s.source] || "Assumed"}</Chip></> : null}
          {s?.reference ? ` · its life assumes every ${s.reference.value} ${s.reference.unit}` : ""}.
          {" "}It reads “supports”, not “restores 0%”; its impact counts in what-ifs, and when its interval runs past the reference. {COMBINE_HELP}
          {" "}<Link to={where}>Set its impact on the task</Link>
        </p>
      )}
      {!on && <p className="rw-fhelp text-muted xs">For servicing or lubrication: it keeps the part on its life rather than renewing it.</p>}
    </div>
  );
}

// What a replace-or-restore task leaves the item as, for this failure mode only: as the task
// says (its own, set on the Maintenance tab), as new, or restored partly (Kijima I or II). A
// repairable RBD's plan reads it; where the modes a task serves disagree it takes the least
// restoring and says so.
function ModeRestoration({ task, modeId, can, busy, onSave }) {
  const [f, setF] = useState(() => modeRestorationForm(task, modeId));
  const [tried, setTried] = useState(false);
  const problem = modeRestorationProblem(f);
  const start = modeRestorationForm(task, modeId);
  const changed = f.kind !== start.kind || (f.kind.startsWith("kijima") && String(f.restores) !== String(start.restores));
  const taskWords = restorationWords(task.restoration);
  const submit = (e) => {
    e?.preventDefault();
    setTried(true);
    if (problem || busy || !changed) return;
    onSave(modeRestorationBody(task, modeId, f), f.kind === "task" ? "This failure mode follows the task again." : "Saved what it leaves the item as.");
  };
  if (!can) {
    const mine = task.restorations?.[modeId];
    return <span className="rim-tevery">{mine ? restorationWords(mine) : `${taskWords} (as the task says)`}</span>;
  }
  return (
    <form className="rim-restore cluster" onSubmit={submit} aria-label="What the task leaves the item as, for this failure mode">
      <Select value={f.kind} disabled={busy} aria-label="After the task, for this failure mode"
              onChange={(e) => setF((x) => ({ ...x, kind: e.target.value }))}>
        <option value="task">As the task says: {taskWords}</option>
        <option value="as_new">As new</option>
        <option value="kijima1">Restores part of the age gained since the last task (Kijima I)</option>
        <option value="kijima2">Restores part of its whole age (Kijima II)</option>
      </Select>
      {f.kind.startsWith("kijima") && (
        <InputGroup>
          <TextInput type="number" inputMode="decimal" min="0" max="100" step="any" value={f.restores} readOnly={busy}
                     className="interval-input" placeholder="e.g. 70" aria-label="Restores (% of the age)"
                     aria-invalid={tried && problem ? "true" : undefined}
                     onChange={(e) => setF((x) => ({ ...x, restores: e.target.value }))} />
          <span className="text-muted sm wrap-anywhere">% of the age</span>
        </InputGroup>
      )}
      {changed && <button type="submit" className="sm" disabled={busy}>{busy ? "Saving…" : "Save"}</button>}
      {tried && problem && <InlineError className="rim-why">{problem}</InlineError>}
      <p className="rw-fhelp text-muted xs">For this failure mode only. The task serves others too? Each can say its own; an RBD takes the least restoring.</p>
    </form>
  );
}

// "every [N] [unit]", edited where it's shown: kept when Enter is pressed, the unit changes or
// the focus leaves the two boxes; a value that can't be kept stays as typed with why.
function IntervalInline({ task, d, busy, onSave }) {
  const [interval, setInterval_] = useState(task?.interval != null ? String(task.interval) : "");
  const [unit, setUnit] = useState(task?.unit || startUnit(d || {}));
  const [why, setWhy] = useState(null);
  const commit = (u = unit) => {
    const same = String(interval) === String(task?.interval ?? "") && u === (task?.unit || u);
    if (same || busy) return;
    const bad = intervalWhy(interval);
    setWhy(bad || null);
    if (!bad) onSave(Number(interval), u);
  };
  return (
    <span className="rim-ivinline" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) commit(); }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); commit(); } }}>
      <EveryInputs interval={interval} unit={unit} busy={busy} invalid={!!why}
                   onInterval={(v) => { setInterval_(v); setWhy(null); }} onUnit={(u) => { setUnit(u); commit(u); }} />
      {why && <InlineError as="span" className="rim-why">{why}</InlineError>}
    </span>
  );
}

// A task by use (hours, cycles, km): what it counts, and changing it (TaskMeasurement.jsx);
// nothing for a calendar task. "Save what it counts" keeps a change.
// With nothing to count it, it offers a counter there (`onCounter`; CounterOffer.jsx).
function CountsField({ task, busy, onSave, onCounter, rows }) {
  const [meas, setMeas] = useState({ body: null, error: null });
  return (
    <div className="rim-counts">
      <TaskMeasurementField compact taskId={task.id} unit={task.unit} disabled={busy} onCounter={onCounter} rows={rows} onChange={(body, error) => setMeas({ body, error })} />
      {meas.error && <p className="field-error" role="alert">{meas.error}</p>}
      {meas.body && !meas.error && (
        <div className="cluster items-stretch justify-end">
          <button type="button" className="sm" disabled={busy} onClick={() => onSave(meas.body)}>{busy ? "Saving…" : "Save what it counts"}</button>
        </div>
      )}
    </div>
  );
}

