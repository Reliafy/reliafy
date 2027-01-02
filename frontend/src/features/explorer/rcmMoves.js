// Moving rows on the Explorer's RCM tab, and Undo.
import { useCallback, useEffect } from "react";
import { restoreRcm, restoreTree } from "../../api.js";
import { withMeasurement } from "../../taskMeasurement.js";
import useRcmDrag from "../../components/useRcmDrag.js";
import { answerNotes, dragSource, planDrop, refusalText, shownAfter, stepTarget, undoBatch } from "../../rcmDrag.js";
import { positionOf } from "../../explorerRcm.js";
import { saveErrorText } from "../../confirm.js";
import { hasOpenLayer } from "../../fullScreen.js";
import { undoneText } from "../../treeDelete.js";
import { rcmUndoneText } from "../../rcmDelete.js";

// Moving RCM rows (drag and drop, Move to…, Move up / down), the toast's Undo, and the failure modes picked together.
export function useRcmMoves(scope) {
  const {
    phone, fmeaOn, rcmOn, mode, setSelected, pending, load, loadRcm, ops, rcm, setRcmFocus, say, picked, setPicked, setToast, toast, setMeasuring,
    announce, whole, index, list, focusRow,
  } = scope;

  // A row's menu (TreePane's rowMenu): what it offers, and doing it. On the
  // RCM tab, adding inside the row and its other actions; on the Summary tab,
  // changing the tree (new inside, rename, move, retire: treeRowMenu.js); and
  // on any row that can be pinned, Pin this branch.
  // ---- moving things in the RCM tree (drag and drop, Move to…, Move up / down) ----
  // Every move is one batch, checked by the server first and all or nothing;
  // the toast says what moved and offers Undo (also Ctrl+Z / Cmd+Z while it
  // shows), which sends the batch's undo back as one batch.
  const offline = () => navigator.onLine === false;
  const checkMove = useCallback((operations) => ops.arrange(operations, { dryRun: true }).then(
    (a) => ({ ok: true, notes: answerNotes(a) }),
    // Not a refusal (no connection, a server error): the drop goes ahead and the server checks it then.
    // A move that needs a choice goes ahead too: the drop asks what its tasks count there.
    (e) => (e.status === 409 && e.data?.needs_choice ? { ok: true, notes: ["It will ask what its tasks count there."] }
      : e.status === 422 ? { ok: false, reason: refusalText(e) } : { ok: true, notes: [] }),
  ), [ops]);
  // What a move's tasks by use should count at the new position, asked in a
  // dialog: resolves with the measurement choices, or rejects (cancelled) when
  // the user leaves it where it is.
  const askMeasurement = (need) => new Promise((resolve, reject) => {
    setMeasuring({
      need,
      choose: (measurement) => { setMeasuring(null); resolve(measurement); },
      cancel: () => { setMeasuring(null); reject(Object.assign(new Error("Not moved: nothing was changed."), { cancelled: true })); },
    });
  });
  const applyMove = async (src, plan, key) => {
    // A task's row dropped on another failure mode (or linked from its menu): a copy, never a move.
    // It joins the target's decision (the decide route) or is linked to it (the link route).
    if (plan.copy) {
      const target = whole.rows.get(plan.copy.target);
      if (!target) throw new Error("That failure mode isn't on the tree any more.");
      try {
        if (plan.copy.decision) await ops.decide(target, { consequence: target.ref.consequence || null, decision: plan.copy.decision });
        else await ops.linkTask(target, src.task.id);
      } catch (e) {
        throw new Error(e.status === 422 ? refusalText(e) : saveErrorText(e, { offline: offline() }));
      }
      pending.current = shownAfter(src, plan.copy.target);
      setToast({ text: plan.done, undo: null, at: Date.now() });
      announce(plan.done);
      return null;
    }
    let answer;
    try {
      answer = await ops.arrange(plan.ops);
    } catch (e) {
      if (e.status === 409 && e.data?.needs_choice) {
        const need = e.data.needs_choice;
        announce(`${e.message} Choose what it should count.`);
        const measurement = await askMeasurement(need);
        return applyMove(src, { ...plan, ops: withMeasurement(plan.ops, need.op_index ?? 0, measurement) }, key);
      }
      throw new Error(e.status === 422 ? refusalText(e) : saveErrorText(e, { offline: offline() }));
    }
    const notes = answerNotes(answer);
    const text = [plan.done, ...notes].join(" ");
    const show = shownAfter(src, key);
    pending.current = show;
    setPicked(new Set());
    setToast({ text, undo: undoBatch(answer), extra: plan.extraUndo || [], show, at: Date.now() });
    announce(`${text} Press Control Z to undo.`);
    return answer;
  };
  const dropMove = (src, plan, key) => {
    // A task's row dropped where it can't be linked: the drop cue said so; nothing more.
    if (plan.refuse && plan.quiet) {
      announce(`Not linked: ${plan.refuse}`);
      return;
    }
    if (plan.refuse) {
      say(`Not moved: ${plan.refuse}`, "error");
      announce(`Not moved: ${plan.refuse}`);
      return;
    }
    applyMove(src, plan, key).catch((e) => {
      if (e.cancelled) {
        say(e.message);
        announce(e.message);
        return;
      }
      say(`Not moved: ${e.message}`, "error");
      announce(`Not moved: ${e.message}`);
    });
  };
  const undoDelete = async (t) => {
    setToast({ ...t, busy: true });
    try {
      // An RCM row's delete (restoreRcm), or a position's or location's.
      const rcmRow = !!t.restore.rcm;
      const answer = rcmRow ? await restoreRcm(t.restore.id) : await restoreTree(t.restore.kind, t.restore.id);
      if (rcmRow) setRcmFocus(t.restore.focus ?? null);
      else pending.current = t.restore.id;
      if (rcmOn) await loadRcm();
      load();
      const text = rcmRow ? rcmUndoneText({ ...answer, name: t.restore.name }) : undoneText({ ...answer, name: t.restore.name });
      setToast({ text, undo: null, at: Date.now() });
      announce(text);
    } catch (e) {
      const why = e.status === 422 ? refusalText(e) : saveErrorText(e, { offline: offline() });
      setToast({ text: `Couldn't undo it: ${why}`, undo: null, tone: "error", at: Date.now() });
      announce(`Couldn't undo it: ${why}`);
    }
  };
  // An undo of its own (Add a backup…): `undoFn` runs it and the tree is read again.
  const undoOwn = async (t) => {
    setToast({ ...t, busy: true });
    try {
      await t.undoFn();
      if (t.show) pending.current = t.show;
      load();
      setToast({ text: "Undone.", undo: null, at: Date.now() });
      announce("Undone.");
    } catch (e) {
      const why = e.status === 422 ? refusalText(e) : saveErrorText(e, { offline: offline() });
      setToast({ text: `Couldn't undo it: ${why}`, undo: null, tone: "error", at: Date.now() });
      announce(`Couldn't undo it: ${why}`);
    }
  };
  const undoMove = async () => {
    const t = toast;
    if (t?.undoFn && !t.busy) return undoOwn(t);
    if (t?.restore && !t.busy) return undoDelete(t);
    if (!t?.undo?.length || t.busy) return;
    setToast({ ...t, busy: true });
    try {
      try {
        await ops.arrange([...t.undo, ...t.extra]);
      } catch (e) {
        // The places it came from have changed meanwhile: put it back, anywhere among them.
        if (e.status !== 422 || !t.extra.length) throw e;
        await ops.arrange(t.undo);
      }
      pending.current = t.show;
      setToast({ text: "Undone: everything is back where it was.", undo: null, at: Date.now() });
      announce("Undone.");
    } catch (e) {
      const why = e.status === 422 ? refusalText(e) : saveErrorText(e, { offline: offline() });
      setToast({ text: `Couldn't undo it: ${why}`, undo: null, tone: "error", at: Date.now() });
      announce(`Couldn't undo it: ${why}`);
    }
  };
  useEffect(() => {
    if (!toast?.undo?.length && !toast?.restore && !toast?.undoFn) return undefined;
    const onKey = (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "z") return;
      if (e.target.closest?.("input, textarea, select, [contenteditable='true']") || hasOpenLayer(document)) return;
      e.preventDefault();
      undoMove();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // eslint-disable-line react-hooks/exhaustive-deps
  // Shift / Ctrl / Cmd-click on failure modes: picked, to drag or move together
  // (Ctrl / Cmd adds or takes one; Shift picks the run from the last one
  // picked). A plain click clears them (null).
  const pickMany = (key, e) => {
    if (key == null) return setPicked(new Set());
    const r = whole.rows.get(key);
    if (r?.type !== "mode") return null;
    setRcmFocus(key);
    setSelected((x) => ({ ...x, [mode]: positionOf(r) }));
    setPicked((was) => {
      const next = new Set(was);
      const anchorKey = [...was].pop() || (focusRow?.type === "mode" ? focusRow.key : null);
      if (e.shiftKey && anchorKey && index.has(anchorKey) && index.has(key)) {
        const [a, b] = [index.get(anchorKey), index.get(key)].sort((x, y) => x - y);
        for (let i = a; i <= b; i += 1) if (whole.rows.get(list[i].key)?.type === "mode") next.add(list[i].key);
      } else {
        if (!was.size && anchorKey && anchorKey !== key) next.add(anchorKey);
        if (next.has(key)) next.delete(key);
        else next.add(key);
      }
      announce(`${next.size} failure mode${next.size === 1 ? "" : "s"} picked.`);
      return next;
    });
    return null;
  };
  // Drag and drop is the RCM tab's (its tree has the levels a drop lands on).
  const { drag, begin: beginDrag } = useRcmDrag({
    whole, picked, enabled: rcmOn && !fmeaOn && !phone && !!rcm, check: checkMove, drop: dropMove, say: announce,
  });
  // A row menu's Move up / Move down: the drop before the one above, or after the one below.
  const stepMove = (r, by) => {
    const to = stepTarget(whole, r.key, by);
    const src = dragSource(whole, r.key);
    if (!to || !src) return;
    dropMove(src, planDrop(whole, src, to.key, to.zone), to.key);
  };
  Object.assign(scope, { checkMove, applyMove, undoMove, pickMany, beginDrag, drag, stepMove });
}
