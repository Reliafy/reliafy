import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { planImpact, settleTask } from "../api.js";
import { asOneSave, inApproval } from "../approvalAsk.js";
import { saveErrorText } from "../confirm.js";
import { money } from "../lsaTab.js";
import {
  Cancelled, askWords, canComeOff, changeMissing, lawAsked, modesNote, openingAnswer, rowsNow, settleBodies, skippedVisit, startPicks, takesOff, taskFacts, toAsk, totalFacts,
  totalsNote, withFixes,
} from "../taskImpact.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import Callout from "./ui/Callout.jsx";
import { Checkbox, Radio } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import Section from "./ui/Section.jsx";
import "./TaskChange.css";

// The moment a task's timing changes, wherever it's changed: its own page, an RCM decision, Optimise, a
// proposal. The server is asked what the change touches (taskImpact.js). Nothing else: it's saved as it
// always was. A package that no longer suits the task, or an open work order left with a line for it: a
// dialog shows the task before and after, offers the fix, and saves the lot.
//
//   const change = useTaskChange();
//   await change({ change: { task_id, interval, unit }, run: () => updateMaintenanceTask(id, body) });
//
//   change   the change as the server takes it, or a list of them (null: it can't touch anything, so run it)
//   run      makes the real change; what it returns is what `change()` resolves to
//   ask      a confirm's options, for a change that asks first anyway (retiring a task): shown when there's
//            nothing to put right; else its words lead the dialog, so there's one question and not two
//
// Closed without saving, it rejects with `Cancelled`, which saveErrorText and useSendOnce say nothing about.
//
// The change and its follow-up are one save, so where a team's rule holds it all of it goes for approval at
// once, or none (approvalAsk.js): `change()` then rejects with `SentForApproval`, not as if it were saved.
const TaskChangeContext = createContext(null);

export function useTaskChange() {
  return useContext(TaskChangeContext) || runAlone;
}
const runAlone = ({ run }) => run();

export function TaskChangeProvider({ children }) {
  const confirm = useConfirm();
  const [asked, setAsked] = useState(null);
  const change = useCallback(async ({ change: what, run, ask = null }) => {
    let out = null;
    if (what) {
      // A refusal here is the one the real change gives, and an outage never stops a save: the real
      // change is made and says so itself.
      try { out = await planImpact([].concat(what)); } catch { out = null; }
    }
    if (toAsk(out).length) {
      const start = await openingAnswer(what, out, planImpact);
      return new Promise((resolve, reject) => setAsked({ what, run, ask, out, start, resolve, reject }));
    }
    if (!ask) return run();
    const done = await confirm({ ...ask, run: () => Promise.resolve(run()).then((value) => ({ value })) });
    if (!done) throw new Cancelled();
    return done.value;
  }, [confirm]);
  const value = useMemo(() => (asking) => asOneSave(() => change(asking)), [change]);
  const over = (how, v) => { asked[how](v); setAsked(null); };
  return (
    <TaskChangeContext.Provider value={value}>
      {children}
      {asked && <TaskChangeDialog key={JSON.stringify(asked.what)} {...asked} onClose={() => over("reject", new Cancelled())}
                                  onFail={(e) => over("reject", e)} onDone={(v) => over("resolve", v)} />}
    </TaskChangeContext.Provider>
  );
}

function TaskChangeDialog({ what, run, ask, out: first, start, onClose, onFail, onDone }) {
  // The tasks to ask about are the first answer's: a fix picked puts a task right, and it stays listed.
  const rows = useMemo(() => toAsk(first), [first]);
  const [{ out, key: answered }, setAnswer] = useState(start); // the latest answer, and what it answers
  const [picked, setPicked] = useState(() => startPicks(rows));
  const [said, setSaid] = useState({}); // a work order's line, where the person chose for themselves
  const [checked, setChecked] = useState({}); // a task a law requires, and somebody said its visit may be skipped
  const [unread, setUnread] = useState(null); // what couldn't be read: the figures stay the last ones
  const words = { ...askWords(rows), ...(ask || {}) };

  const now = rowsNow(rows, out);
  const named = [].concat(what).some((x) => x?.failure_mode_id);

  // What's picked, worked out with the change: the next date, the times, the cost and what's still wanted on
  // each work order. A fix can change which lines come off, so it's read once more when it does.
  const changes = JSON.stringify(withFixes(what, now, picked, said));
  const reading = changes !== answered && changes !== unread;
  useEffect(() => {
    if (!reading) return undefined;
    let live = true;
    planImpact(JSON.parse(changes)).then((x) => live && setAnswer({ out: x, key: changes }), () => live && setUnread(changes));
    return () => { live = false; };
  }, [changes, reading]);

  // The change once, then its follow-up: trying again after a refusal does neither twice.
  const made = useRef(null);
  const settled = useRef(new Set());
  const save = async () => {
    const offline = () => navigator.onLine === false;
    try {
      if (!made.current) made.current = { value: await run() };
      for (const body of settleBodies(now, picked, said, checked)) {
        const key = JSON.stringify(body);
        if (settled.current.has(key)) continue;
        const { task_id, ...rest } = body;
        try {
          await settleTask(task_id, { ...rest, reason: "The plan changed" });
        } catch (e) {
          if (!e.sentForApproval) throw e; // only a visit it skips waits: the change itself is made
        }
        settled.current.add(key);
      }
    } catch (e) {
      // On its way for approval, a part refused stops all of it.
      if (inApproval()) return void onFail(new Error(saveErrorText(e, { offline: offline() })));
      if (!made.current) throw new Error(saveErrorText(e, { offline: offline() }));
      throw new Error(`The change is saved. ${saveErrorText(e, { what: "put the rest right", offline: offline() })}`);
    }
    return void onDone(made.current.value);
  };
  const missing = changeMissing(now, said, checked);
  const totals = totalFacts(out, money);
  return (
    <FormModal title={words.title} submitLabel={words.confirmLabel} pendingLabel={ask?.pendingLabel || "Saving…"} className="task-change"
               canSubmit={!missing} missing={missing} danger={!!ask && ask.destructive !== false} onClose={() => (made.current ? onDone(made.current.value) : onClose())} onSubmit={save}>
      {({ busy }) => (
        <>
          {ask?.body && <p className="m-0">{ask.withFigures || ask.body}</p>}
          {now.map((row) => (
            <ChangedTask key={row.task.id} row={row} months={out.months} named={now.length > 1} modes={modesNote(row, named)} busy={busy} totals={now.length === 1 ? totals : []}
                         fix={picked[row.task.id]} onFix={(v) => setPicked((p) => ({ ...p, [row.task.id]: v }))}
                         said={said} onSaid={(id, on) => setSaid((s) => ({ ...s, [id]: on }))}
                         checked={!!checked[row.task.id]} onChecked={(on) => setChecked((c) => ({ ...c, [row.task.id]: on }))} />
          ))}
          {now.length > 1 && totals.length > 0 && <Facts caption={`Work in the next ${out.months} months`} rows={totals} />}
          <p className="field-help m-0" role="status">{reading ? "Working out the figures…" : totals.length > 0 ? totalsNote(out) : ""}</p>
        </>
      )}
    </FormModal>
  );
}

function Facts({ rows, caption }) {
  return (
    <table className="table table-compact">
      <caption className="sr-only">{caption}</caption>
      <thead><tr><th><span className="sr-only">What</span></th><th>Now</th><th>After</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.label}>
            <th scope="row">{r.label}</th>
            <td>{r.now}</td>
            <td>{r.after}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// One task: before and after, how it sits in its package, and the open work orders with a line for it.
function ChangedTask({ row, months, named, modes, totals, busy, fix, onFix, said, onSaid, checked, onChecked }) {
  const jobs = row.jobs || [];
  const { choices } = row;
  const Wrap = named ? Section : "div";
  return (
    <Wrap {...(named ? { title: row.task.name } : { role: "group", "aria-label": row.task.name })} className="tc-task">
      <Facts caption={`“${row.task.name}”, now and after the change`} rows={[...taskFacts(row, months), ...totals]} />
      {modes && <p className="field-help m-0">{modes}</p>}
      {choices.length > 0 && (
        <>
          <Callout tone="warning" role={null} className="m-0">{row.fit.text}</Callout>
          <Field label="Its package" as="fieldset">
            {choices.map((c) => (
              <Radio key={c.value || "leave"} name={`fix-${row.task.id}`} value={c.value} checked={fix === c.value} disabled={busy}
                     onChange={() => onFix(c.value)} label={<>{c.label}{c.hint && <span className="text-muted sm"> · {c.hint}</span>}</>} />
            ))}
          </Field>
        </>
      )}
      {jobs.length > 0 && (
        <Field label={jobs.length === 1 ? "Open work order" : "Open work orders"} as="fieldset">
          {jobs.map((j) => (
            <div key={j.id} className="tc-job">
              <p className="m-0 wrap-anywhere">{j.text}</p>
              {canComeOff(j) && (
                <Checkbox checked={takesOff(j, said)} disabled={busy} onChange={(e) => onSaid(j.id, e.target.checked)}
                          label={j.alone ? `Cancel work order #${j.number}: this task is all it's for` : `Take the task off work order #${j.number}`} />
              )}
              {skippedVisit(j, said) && <p className="field-help m-0">{skippedVisit(j, said)}</p>}
            </div>
          ))}
        </Field>
      )}
      {lawAsked(row, said) && (
        <Callout tone="warning" role={null} className="m-0" title="A law, a regulation or a standard requires this">
          <Checkbox checked={checked} disabled={busy} onChange={(e) => onChecked(e.target.checked)} label="I've checked that it may be skipped" />
        </Callout>
      )}
    </Wrap>
  );
}
