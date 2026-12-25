// The Explorer's tree controls: levels, the arrangement, Reset view.
import { useCallback, useEffect, useLayoutEffect, useRef } from "react";
import { madeTask } from "../../taskStart.js";
import { rpnLabel } from "../../fmeaWorksheet.js";
import { tabForArrangement } from "../../explorerTabs.js";
import { DEFAULT_LEVEL, changedFromUsual, levelShown } from "../../treeControls.js";
import {
  CHIPS, ancestorsOf, assetOf, scopedArrangeQuery, carryOver, explorerPath, filterOpen, flatten, levelSet, saveTreeState,
} from "../../assetTree.js";
import { keepLevel, levelUnder } from "../../outlineTree.js";
import { levelMatches, pinCoversAll } from "../../treePin.js";
import { evidenceGone, goneSaid } from "../../evidenceGone.js";

// The decision saved, a row opened or closed, the level the tree is open to, the arrangement switched, and the view reset.
export function useTreeLevels(scope) {
  const {
    rootProp, tabKey, navigate, location, params, root, workspace, tab, tableOn, arrangeLock, data, mode, openBy, setOpenBy, selected, setSelected,
    setCollapsed, chips, setChips, setRpnRaw, levelBy, setLevelBy, setFopen, setScrollTo, pending, ops, deciding, setDeciding, say, whole, pinKey,
    display, rpnMin, filter, levelsOnly, defaultOpen, open, focus, latest, setOpenSet, unpin, dropFocus,
  } = scope;
  // The dialog stays open (Apply saying "Saving…") until the server has it;
  // a refusal shows in the dialog, with everything as it was typed.
  // A cost typed for a new task goes on the task the decision made (where the Maintenance
  // tab and the RCM's worth-doing test read it).
  const saveDecision = async ({ cost, ...answer }) => {
    const before = [...(deciding.ref.tasks || []), ...(deciding.ref.decision?.tasks || [])].map((t) => t.id);
    const out = await ops.decide(deciding, answer);
    const made = cost != null ? madeTask(before, out, answer.decision?.task) : null;
    if (made) await ops.editTask(made.id, { cost });
    // Once the save is over, so "Saved" isn't said of one sent for approval (useSendOnce.js).
    return () => {
      setDeciding(null);
      say(cost != null && !made ? "Saved the decision. No task was made, so the cost wasn't kept." : `Saved the decision.${goneSaid(evidenceGone(deciding.ref.decision, answer.decision))}`);
    };
  };
  const loadDecisionTasks = useCallback(() => (deciding ? ops.modeTasks(deciding) : Promise.resolve({ available: [] })), [deciding]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (key, force) => {
    setLevelBy((l) => ({ ...l, [mode]: null }));
    const next = new Set(open);
    const want = force ?? !next.has(key);
    if (want) next.add(key);
    else next.delete(key);
    setOpenSet(next);
  };

  // A level chosen in the ⋯ menu stays chosen until a row is opened or closed by hand
  // (levelBy is null then): rows that arrive after it was chosen (the RCM read after the
  // tree, a read again after a write) open to it too (keepLevel), nothing is closed.
  // In the same step as they're drawn (useLayoutEffect): a row closed by hand between the two
  // would open again.
  const chosenLevel = Object.prototype.hasOwnProperty.call(levelBy, mode) ? levelBy[mode] : null;
  useLayoutEffect(() => {
    if (filter || typeof chosenLevel !== "number" || !(chosenLevel > 0)) return;
    setOpenBy((o) => {
      const cur = o[mode] || defaultOpen;
      const kept = keepLevel(display, cur, chosenLevel);
      const next = kept === cur ? cur : levelsOnly(display, kept);
      return next === cur || (next.size === cur.size && [...next].every((k) => cur.has(k))) ? o : { ...o, [mode]: next };
    });
  }, [display, chosenLevel, filter, mode, setOpenBy]); // eslint-disable-line react-hooks/exhaustive-deps

  // The levels: after closing, the pick moves up to the row it's hidden in.
  const setLevel = (n) => {
    dropFocus(); // a level chosen for the whole tree: no focus any more
    setLevelBy((l) => ({ ...l, [mode]: n }));
    const next = levelsOnly(display, levelUnder(display, n, filter));
    setOpenSet(next);
    if (focus != null) {
      const { index: shown } = flatten(display, next, filter);
      let k = focus;
      while (k != null && !shown.has(k)) k = display.rows.get(k).parent;
      if (k != null && k !== focus) setSelected((s) => ({ ...s, [mode]: k }));
      if (k != null) setScrollTo({ key: k, at: Date.now() });
    }
  };

  const onMode = (m) => {
    if (m === mode || arrangeLock) return;
    if (pinKey) skipPinOpen.current = true; // the pin stays with the arrangement it was made in
    const keep = carryOver(focus != null ? display.rows.get(focus) : null, m);
    const nextSelected = keep ? { ...selected, [m]: keep } : selected;
    setSelected(nextSelected);
    pending.current = keep;
    // A tab only a class has would stay behind off Classes; Condition monitoring is a position's
    // too, so it comes along (explorerTabs.js tabForArrangement).
    const nextTab = tabForArrangement(tab, m);
    if (root) {
      // One tree on show: its own address, the arrangement in it (a product's page
      // says only Locations: Positions is how it opens).
      const q = scopedArrangeQuery(params, m, { ownPage: !!rootProp, sel: keep });
      if (nextTab !== tab) q.delete(tabKey);
      navigate(`${location.pathname}?${q}${location.hash}`, { replace: true, state: location.state });
      return;
    }
    // Classes covers one asset, the one the picked row is in (Derryn, 11 Nov 2026: "an asset
    // should be self contained"). Only the positions at no place (?place=none) get here unrooted.
    const asset = m === "classes" ? assetOf(data, focus != null ? display.rows.get(focus) : null) : null;
    if (asset) {
      navigate(explorerPath(m, { root: asset, sel: keep, tab: nextTab === "summary" ? null : nextTab }));
      return;
    }
    latest.current = { ...latest.current, mode: m, selected: nextSelected };
    saveTreeState(workspace, latest.current);
    // The tab comes along.
    navigate(explorerPath(m, { tab: nextTab === "summary" ? null : nextTab }),
             { state: keep ? { treeReveal: keep } : undefined });
  };

  // What isn't as usual in the tree's ⋯ menu, and putting it back: the usual
  // level, no Show only filters, no pinned branch (the search box and the
  // Positions / Locations switch are on show, so they stay as they are).
  const level = levelShown(levelBy, mode);
  const chipsOn = CHIPS.filter((c) => chips.includes(c.id) && (!c.rcmOnly || tableOn));
  // A pin on the whole tree's one top row shows everything: not a change.
  // The RPN floor counts as one more filter on (the ⋯ badge, Reset, the status line).
  const floorOn = rpnMin != null ? [{ id: "rpn", label: rpnLabel(rpnMin) }] : [];
  const changed = changedFromUsual({
    level, chips: [...chipsOn, ...floorOn], pinned: !!pinKey && !pinCoversAll(whole, pinKey),
  });
  const resetView = () => {
    setChips([]);
    setRpnRaw("");
    if (pinKey || (level !== DEFAULT_LEVEL && typeof level === "number")) {
      dropFocus();
      setLevelBy((l) => ({ ...l, [mode]: DEFAULT_LEVEL }));
      setOpenBy((o) => ({ ...o, [mode]: levelSet(whole, DEFAULT_LEVEL) }));
    }
    if (pinKey) {
      skipPinOpen.current = true;
      unpin();
    }
  };

  // When the pin changes (pinned, moved up, un-pinned, or Back): the pinned
  // row opens, and the way down to the row picked (and to the branch just
  // left), so it's in view. The ⋯ menu ticks a level only while what's open
  // still is one, counted from the tree's top.
  const seenPin = useRef(undefined);
  const skipPinOpen = useRef(false);
  useEffect(() => {
    if (!data || seenPin.current === pinKey) return;
    const was = seenPin.current;
    seenPin.current = pinKey;
    if (skipPinOpen.current) {
      skipPinOpen.current = false;
      return;
    }
    if (was === undefined && pinKey == null) return;
    const keys = [];
    if (pinKey) keys.push(pinKey);
    if (focus != null) keys.push(...ancestorsOf(whole, focus));
    if (was) keys.push(was, ...ancestorsOf(whole, was));
    if (filter) setFopen((s) => new Set([...(s || filterOpen(filter)), ...keys]));
    else {
      const next = new Set([...(openBy[mode] || defaultOpen), ...keys]);
      setOpenBy((o) => ({ ...o, [mode]: next }));
      if (typeof level === "number" && !levelMatches(display, next, level)) setLevelBy((l) => ({ ...l, [mode]: null }));
    }
    if (focus != null) setScrollTo({ key: focus, at: Date.now() });
  }); // eslint-disable-line react-hooks/exhaustive-deps

  // Ctrl+\ folds the pane away and back.
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "\\" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        setCollapsed((c) => !c);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setCollapsed]);
  Object.assign(scope, { saveDecision, loadDecisionTasks, toggle, setLevel, onMode, level, chipsOn, floorOn, changed, resetView });
}
