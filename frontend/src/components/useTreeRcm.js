import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  addFailureMode, addFailureModeTask, applyRcm, addFunctionStandard, addFunctionalFailure, addPositionFunction, assignFailureMode,
  decideFailureMode, getFailureModeTasks, getWorkspaceRcm, linkFunctionalFailureCause,
  linkTaskFailureMode, removeFunctionStandard, removeFunctionalFailure, removeMaintenanceDocument, removePositionFunction,
  reorderFunctionStandards, retireFailureMode, retireMaintenanceTask, splitFunctionStandard, unlinkFunctionalFailureCause,
  unlinkTaskFailureMode, updateFailureMode, updateFunctionStandard, updateFunctionalFailure, updateMaintenanceTask,
  updatePositionFunction, uploadMaintenanceDocument,
} from "../api.js";
import { COLUMN, FUNCTION_MAX, FUNCTION_NUDGE, decisionBody, tasksOf } from "../rcmWorksheet.js";
import { itemWrites } from "../explorerRcm.js";
import { evidenceGone, goneLines, notesWith } from "../evidenceGone.js";
import { FIELDS as FMEA_FIELDS } from "../fmeaWorksheet.js";
import { formatCount } from "../format.js";
import { decisionTouches, timingChange } from "../taskImpact.js";
import { useTaskChange } from "./TaskChange.jsx";

// The RCM in the Explorer's tree (the RCM tab): every position's functions,
// functional failures and failure modes, read once when the tab opens and
// again after each change, and the changes themselves, each written at once as
// the graph's own events (a move, by drag and drop or Move to…, is one batch
// that can be undone). After a change the tree is read again too (its "not
// analysed" marks follow). With `prefetch` it's read once a
// moment early (the Summary tab), so opening the tab doesn't wait for it.

const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

const WORDS = {
  std: { title: "Add a performance standard", label: "One parameter and one limit, e.g. pH 7.2-7.8", confirmLabel: "Add performance standard" },
  fail: { title: "Add a functional failure", label: "How does it fail to do it?", confirmLabel: "Add functional failure" },
  mode: { title: "Add a failure mode", label: "What causes it?", confirmLabel: "Add failure mode" },
};
// A functional failure added from a standard's row: it breaches that standard.
const WORDS_UNDER_STANDARD = { ...WORDS.fail, label: "How does it fail to meet this performance standard?" };

// within: one asset (the Explorer opened on it, ?root=): its RCM alone, read so at the source.
export default function useTreeRcm({ on, prefetch = false, onTreeChanged, askText, within = null }) {
  const [rcm, setRcm] = useState(null);
  const [error, setError] = useState(null);
  // Each read is numbered and only the latest read's answer is shown, except
  // before any answer is in: then an earlier read's answer shows too. So the
  // read a moment early (prefetch) still shows when the tab opens and reads
  // again while it's on its way, instead of the tab waiting for the second
  // read with no RCM rows. (After a change, an older read never shows.)
  const latest = useRef(0);
  const landed = useRef(0);
  const load = useCallback(() => {
    const n = ++latest.current;
    return getWorkspaceRcm({ within })
      .then((d) => { if (n === latest.current || landed.current === 0) { landed.current = n; setRcm(d); setError(null); } return d; })
      .catch((e) => { if (n === latest.current) setError(e.message); });
  }, [within]);
  useEffect(() => {
    if (on) load();
  }, [on, load]);
  const fetched = useRef(false);
  useEffect(() => {
    if (on) fetched.current = true;
    if (!prefetch || on || fetched.current) return undefined;
    const t = setTimeout(() => {
      fetched.current = true;
      load();
    }, 600);
    return () => clearTimeout(t);
  }, [prefetch, on, load]);

  const after = useCallback(async (p) => {
    const out = await p;
    await load();
    onTreeChanged?.();
    return out;
  }, [load, onTreeChanged]);

  // Something new inside a row, written, then the RCM read again: its id.
  const make = useCallback(async (kind, { positionId, functionId = null, failureId = null, standardId = null }, text) => {
    let made;
    if (kind === "fn") made = await addPositionFunction(positionId, { text });
    else if (kind === "std") made = await addFunctionStandard(functionId, { text });
    else if (kind === "fail") made = await addFunctionalFailure(functionId, { text, ...(standardId ? { standard_id: standardId } : {}) });
    else {
      // Under a functional failure; or, with a function and no failure (the
      // FME(C)A tab), directly under that function; else under none.
      made = await addFailureMode(positionId, {
        text, ...(failureId ? { functional_failure_id: failureId } : functionId ? { function_id: functionId } : { functional_failure_id: null }),
      });
    }
    await after(Promise.resolve());
    return made.id;
  }, [after]);

  // A decision, or a task's timing, first asked about when it touches a package or an open work order
  // (TaskChange.jsx); `ask`: a confirm's options, for one that asks first anyway.
  const change = useTaskChange();
  // The note of the evidence it takes off is part of the same save, so both are held for approval or neither.
  const decideWith = useCallback((r, body, { ask = null, noted = true } = {}) => {
    const save = async () => {
      const out = await decideFailureMode(r.ref.id, body);
      const gone = noted || body.decision === undefined ? [] : evidenceGone(r.ref.decision, body.decision);
      if (!gone.length) return out;
      const notes = notesWith(out.notes ?? r.ref.notes, goneLines(gone));
      await updateFailureMode(r.ref.id, { notes }); // its answer has no notes: what adds to them next needs these
      return { ...out, notes };
    };
    return change({
      change: decisionTouches(r.ref, body.decision) ? { failure_mode_id: r.ref.id, ...body } : null,
      run: () => after(save()), ask,
    });
  }, [change, after]);

  const ops = useMemo(() => ({
    // Several of a failure mode's FME(C)A fields at once ({field: value}): a row pasted from a sheet.
    setMany: (r, values) => after(updateFailureMode(r.ref.id, values)),
    // One cell changed (the value checked as the server checks it).
    set(r, col, value) {
      const id = r.ref.id;
      if (col === "name") {
        if (r.type === "fn") return after(updatePositionFunction(id, { text: value }));
        // A standard's text; the one text's row (legacy) edits the function's text.
        if (r.type === "std") {
          return after(r.ref.legacy ? updatePositionFunction(r.ref.function_id, { standard: value })
            : updateFunctionStandard(r.ref.standard_id, { text: value }));
        }
        if (r.type === "fail") return after(updateFunctionalFailure(id, { text: value }));
        return after(updateFailureMode(id, { text: value }));
      }
      if (col === "standard") return after(updatePositionFunction(id, { standard: value }));
      // Notes and rationale on a function, a standard of the list or a functional failure.
      if (col === "notes" && r.type === "fn") return after(updatePositionFunction(id, { notes: value }));
      if (col === "notes" && r.type === "std") return after(updateFunctionStandard(r.ref.standard_id, { notes: value }));
      if (col === "notes" && r.type === "fail") return after(updateFunctionalFailure(id, { notes: value }));
      // The FME(C)A's fields (scores, effects, action, criticality) and the
      // mode's notes: one PATCH each, null clearing the field.
      if (col === "notes" || FMEA_FIELDS.has(col)) return after(updateFailureMode(id, { [col]: value }));
      // The table's Decision notes column: the failure mode's notes (one place since Nov 2026).
      if (col === "dnotes") return after(updateFailureMode(id, { notes: value }));
      if (col === "consequence") return after(decideFailureMode(id, { consequence: value || null }));
      if (col === "hidden") return after(decideFailureMode(id, { hidden: value ?? null }));
      return decideWith(r, { decision: decisionBody(r.ref.decision, { [COLUMN[col].field]: value }) });
    },
    // A row's fields saved from its details (values checked by checkValue):
    // its writes in order, then the RCM and the tree read again once, also
    // when one is refused (so what was saved shows); the refusal goes back to
    // the field.
    async saveItem(r, values) {
      const id = r.ref.id;
      const send = {
        function: (body) => updatePositionFunction(id, body),
        standard: (body) => updateFunctionStandard(r.ref.standard_id, body),
        "function-standard": (body) => updatePositionFunction(r.ref.function_id, body),
        failure: (body) => updateFunctionalFailure(id, body),
        mode: (body) => updateFailureMode(id, body),
        decide: (body) => decideFailureMode(id, body),
      };
      try {
        for (const w of itemWrites(r, values)) await send[w.api](w.body);
      } finally {
        await after(Promise.resolve());
      }
    },
    // Something new inside a row (a function has its own dialog, addFunction): a standard on a
    // function, a functional failure on a function (breaching one of its
    // standards, `standardId`, or none), a failure mode on a functional failure
    // (or under none). Asks for its words and adds it from the dialog, which
    // stays open (its button saying "Adding…") until the RCM is read again, so
    // a second click or Enter adds nothing more, and a refusal shows there with
    // the words kept. Returns the new row's id (null when cancelled).
    async add(kind, where) {
      const id = await askText({
        ...(kind === "fail" && where.standardId ? WORDS_UNDER_STANDARD : WORDS[kind]),
        pendingLabel: "Adding…",
        run: (text) => make(kind, where, text),
      });
      return id || null;
    },
    // A function with what else was typed with it (AddFunctionModal): its standard, a functional failure
    // that breaches it, and that failure's mode; `take`: the position's failure modes under none yet, put
    // under it. Resolves the row to go on from: the failure mode to decide on (typed here, or the one
    // taken), else the functional failure (to link to its causes), else the function.
    async addFunction(positionId, { text, standard, failure, mode, take = [] }, made = {}) {
      try {
        if (!made.fn) made.fn = (await addPositionFunction(positionId, { text })).id;
        if (standard && !made.std) made.std = (await addFunctionStandard(made.fn, { text: standard })).id;
        if (failure && !made.fail) made.fail = (await addFunctionalFailure(made.fn, { text: failure, ...(made.std ? { standard_id: made.std } : {}) })).id;
        if (made.fail) for (const id of take) await assignFailureMode(id, made.fail);
        if (made.fail && mode && !made.mode) made.mode = (await addFailureMode(positionId, { text: mode, functional_failure_id: made.fail })).id;
      } finally {
        if (made.fn) await after(Promise.resolve());
      }
      return made.mode || (take.length === 1 ? take[0] : null) || made.fail || made.fn;
    },
    // The same, with its words already typed (the details' lists add in
    // place, with no dialog): written, then the RCM read again. Resolves the
    // new row's id; a refusal rejects.
    create(kind, where, text) {
      return make(kind, where, text);
    },
    // A standard moved up or down its function's list (the row menu).
    moveStandard(r, by) {
      const ids = [...(r.ref.standard_ids || [])];
      const i = ids.indexOf(r.ref.standard_id);
      const j = i + by;
      if (i < 0 || j < 0 || j >= ids.length) return Promise.resolve(false);
      [ids[i], ids[j]] = [ids[j], ids[i]];
      return after(reorderFunctionStandards(r.ref.function_id, ids)).then(() => true);
    },
    // A function's description, in a dialog with its counter (the row menu's
    // Edit description): the text saved before, however long, to edit; saved
    // from the dialog, which stays open until it's done (or says why not).
    // Resolves true once saved, null when cancelled or unchanged.
    async editFunction(r) {
      const before = r.ref.text || "";
      const out = await askText({
        title: "Edit the function", label: "What must this position do?", confirmLabel: "Save",
        value: before, pendingLabel: "Saving…",
        limit: { max: FUNCTION_MAX, nudge: FUNCTION_NUDGE, before },
        run: async (text) => {
          if (text === before.trim()) return "same";
          await after(updatePositionFunction(r.ref.id, { text }));
          return "saved";
        },
      });
      return out === "saved" ? true : null;
    },
    removeText(r) {
      const name = `“${(r.ref.text || "").slice(0, 80)}”`;
      const modes = r.rsum?.modes || 0;
      const stay = modes ? `Its ${plural(modes, "failure mode")} stay on the position, not under a functional failure, with their tasks.` : "";
      if (r.type === "fn") {
        const fails = Array.isArray(r.ref.failures) ? r.ref.failures.length : r.kids.length;
        return `${name} and its ${plural(fails, "functional failure")} go. ${stay}`;
      }
      if (r.type === "std") {
        // The one text's row: the function's text is cleared, nothing else moves.
        if (r.ref.legacy) return `The performance standard ${name} is cleared from this function. Its functional failures stay on the function, with their failure modes.`;
        const fails = r.kids.length;
        const moved = fails
          ? ` Its ${plural(fails, "functional failure")} move${fails === 1 ? "s" : ""} to the function with no performance standard (${fails === 1 ? "it breaches" : "they breach"} the whole function), with ${fails === 1 ? "its" : "their"} failure modes.`
          : "";
        return `${name} comes off this function.${moved}`;
      }
      if (r.type === "fail") return `${name} goes. ${stay}`;
      // Its tasks: one serving it alone is retired; one serving other modes too stays with them.
      const tasks = tasksOf(r.ref).filter((t) => t.id);
      const sole = tasks.filter((t) => !t.shared_with);
      const shared = tasks.length - sole.length;
      const bits = [];
      if (sole.length === 1) bits.push(`its task “${(sole[0].name || "").slice(0, 60)}” is retired too`);
      else if (sole.length) bits.push(`its ${plural(sole.length, "task")} are retired too`);
      if (shared) bits.push(`${shared === 1 ? "a task" : `${shared} tasks`} shared with other failure modes ${shared === 1 ? "stays" : "stay"} with them`);
      const task = bits.length ? ` ${bits.join("; ")[0].toUpperCase()}${bits.join("; ").slice(1)}.` : "";
      return `${name} goes from this position's RCM.${task} Failures already recorded against it keep it in their history.`;
    },
    remove(r) {
      const id = r.ref.id;
      if (r.type === "fn") return after(removePositionFunction(id));
      if (r.type === "std") {
        return after(r.ref.legacy ? updatePositionFunction(r.ref.function_id, { standard: "" }) : removeFunctionStandard(r.ref.standard_id));
      }
      if (r.type === "fail") return after(removeFunctionalFailure(id));
      return after(retireFailureMode(id));
    },
    // PDFs on a function (the working behind its standard, as files; its
    // notes and rationale hold the text): attached or removed. A refusal goes
    // to the caller, who shows it under the list.
    functionPdfs: {
      attach: (functionId, file, title = "") => after(uploadMaintenanceDocument({ target_id: functionId }, file, { title, kind: "other" })),
      detach: (documentId) => after(removeMaintenanceDocument(documentId)),
    },
    // A refusal goes to the caller (it says so beside the panel). With a
    // function and no functional failure: directly under that function.
    assign(r, ffId, fnId = null) {
      return after(assignFailureMode(r.ref.id, ffId, fnId));
    },
    // Several failure modes (a "No functional failure yet" row's) under one
    // functional failure, written in order, the RCM read again once at the
    // end (even when one is refused, so what moved shows).
    async assignMany(ids, ffId) {
      try {
        for (const id of ids) await assignFailureMode(id, ffId);
      } finally {
        await after(Promise.resolve());
      }
    },
    // A functional failure results from a lower one (the same link from either
    // end), or no longer does. The tree and the RCM are read again after.
    link(effectId, causeId) {
      return after(linkFunctionalFailureCause(effectId, causeId));
    },
    unlink(effectId, causeId) {
      return after(unlinkFunctionalFailureCause(effectId, causeId));
    },
    // Several links in one go, written in order, the RCM read again once at the
    // end (even when one is refused, so what was linked shows). Each item is
    // {effect, cause}, or, for a failure not written yet, {id, make, effect}
    // or {id, make, cause}: make is {position_id, function_id | function_text,
    // text, take, mode}, and the failure is written (its function and a first
    // failure mode, `mode`, too) and fills the end
    // left out. `made` ({id: failure id}) remembers what was written, so trying
    // again after a refusal writes nothing twice. Returns how many were linked.
    async linkMany(items, made = {}) {
      let n = 0;
      try {
        for (const it of items) {
          let { effect, cause } = it;
          if (it.make) {
            if (!made[it.id]) {
              // A new function is written once, however many new failures go under it.
              const fnKey = `fn:${it.make.position_id}:${it.make.function_text}`;
              if (!it.make.function_id && !made[fnKey]) {
                made[fnKey] = (await addPositionFunction(it.make.position_id, { text: it.make.function_text })).id;
              }
              const fnId = it.make.function_id || made[fnKey];
              made[it.id] = (await addFunctionalFailure(fnId, { text: it.make.text })).id;
              // The position's failure modes under none yet, put under it when asked.
              for (const mode of it.make.take || []) await assignFailureMode(mode, made[it.id]);
              if (it.make.mode) await addFailureMode(it.make.position_id, { text: it.make.mode, functional_failure_id: made[it.id] });
            }
            effect = effect || made[it.id];
            cause = cause || made[it.id];
          }
          await linkFunctionalFailureCause(effect, cause);
          n += 1;
        }
      } finally {
        await after(Promise.resolve());
      }
      return n;
    },
    // Evidence the change takes off the decision (it holds one) is named in the notes; `noted`: the
    // caller writes the notes itself. Resolves the failure mode as saved.
    decide(r, { hidden, consequence, decision }, { ask = null, noted = false } = {}) {
      return decideWith(r, { ...(hidden !== undefined ? { hidden } : {}), consequence: consequence || null, decision }, { ask, noted });
    },
    // A failure mode's tasks (the dialog's Tasks section): the tasks it has and
    // the ones on its position, or above it, that could serve it; another task
    // added; one changed (a shared task changes for every mode it serves); one
    // taken off (a task serving other modes too is unlinked and stays; one
    // serving this mode alone is retired); an existing task linked.
    modeTasks(r) {
      return getFailureModeTasks(r.ref.id);
    },
    addTask(r, body) {
      return after(addFailureModeTask(r.ref.id, body));
    },
    // Something the RCM reads changed elsewhere (a counter added): read again.
    reread() {
      return after(Promise.resolve());
    },
    // `first`: what's saved before it, once it's agreed (the calculation behind a new interval).
    // `mode`: the failure mode it's changed from.
    editTask(taskId, body, { first = null, mode = null } = {}) {
      return change({ change: timingChange(taskId, body, null, mode),
        run: async () => { await first?.(); return after(updateMaintenanceTask(taskId, body)); } });
    },
    removeTask(r, task, { ask = null } = {}) {
      return change({ change: task.shared_with ? null : { task_id: task.id, retire: true }, ask,
        run: () => after(task.shared_with
          ? unlinkTaskFailureMode(task.id, r.ref.id)
          : retireMaintenanceTask(task.id, "Taken off its failure mode.")) });
    },
    linkTask(r, taskId) {
      return after(linkTaskFailureMode(taskId, r.ref.id));
    },
    // A function's performance standards, as a list (RcmFunctionStandards):
    // each change written at once; split writes the user's edited lines.
    standards: {
      add: (r, body) => after(addFunctionStandard(r.ref.id, body)),
      update: (standardId, body) => after(updateFunctionStandard(standardId, body)),
      remove: (standardId) => after(removeFunctionStandard(standardId)),
      reorder: (r, ids) => after(reorderFunctionStandards(r.ref.id, ids)),
      split: (r, standards) => after(splitFunctionStandard(r.ref.id, { standards, dry_run: false })),
    },
    // A drop (or a Move to…): one batch, all or nothing; the RCM and the
    // tree read again after it's written. dryRun: only checked, nothing read.
    arrange(operations, { dryRun = false } = {}) {
      if (dryRun) return applyRcm(operations, { dryRun: true });
      return after(applyRcm(operations));
    },
  }), [after, askText, make, change, decideWith]);

  return { rcm, error, setError, load, ops };
}
