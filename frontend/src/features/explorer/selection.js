// The Explorer's selection: the row in focus and the address's ?sel=.
import { useEffect, useMemo, useRef } from "react";
import { VIEW_PARAMS } from "../../measurementsTab.js";
import { isMeasRow } from "../../explorerMeasurements.js";
import { isMissionRow } from "../../explorerMissions.js";
import { isMaintRow } from "../../explorerTasks.js";
import { keepPaneFor } from "../../tablePane.js";
import { isModelRow } from "../../explorerModels.js";
import { graftRcm, isRcmRow, positionOf, treeBeside } from "../../explorerRcm.js";
import { tabCarried } from "../../explorerTabs.js";
import { PANE, scopedArrangeQuery, fitTreeWidth, treeColumnWidth, flatten, levelSet } from "../../assetTree.js";
import { pinDisplay } from "../../treePin.js";

// The tree column's width, the row in focus, and the address following the row picked.
export function useSelection(scope) {
  const {
    rootProp, tabKey, rcmOn, fmeaOn, panel, expanded, frame, navigate, location, params, root, phone, tab, tableOn, arrangeLock, data, mode, setQuery_, openBy, selected, width, widthSet,
    pending, rcm, rcmFocus, base, pinKey, display, list,
  } = scope;
  // The tree column (a wide screen): fitted to the names on show until the user drags it (the
  // review, Nov 2026: at 1600 px names were cut to a few letters). The same width on every tab,
  // so switching tabs moves nothing: worked out from the tree with its RCM in it (read with the
  // tree, whatever the tab) and the rows open in this arrangement, not from the tab's own rows.
  // (A product's page doesn't fit: it opens at the usual width, treeColumnWidth.)
  const fitTree = useMemo(() => (!phone && !widthSet && !rootProp && data ? (rcm ? graftRcm(base, rcm) : base) : null),
    [phone, widthSet, rootProp, data, rcm, base]);
  const fitWidth = useMemo(() => {
    if (!fitTree) return null;
    const shown = pinKey && fitTree.rows.has(pinKey) ? pinDisplay(fitTree, pinKey) : fitTree;
    const { list: rows } = flatten(shown, openBy[mode] || levelSet(fitTree, 2));
    return fitTreeWidth(rows.map((v) => {
      const r = shown.rows.get(v.key);
      // A reference row's "on <position>" after its name counts too.
      const on = r?.type === "cause" && r.ref?.on ? `   on ${r.ref.on}` : "";
      return { depth: v.depth, text: ((isRcmRow(r) ? r?.ref?.text : r?.ref?.name) || "") + on };
    }), window.innerWidth);
  }, [fitTree, pinKey, openBy, mode]);
  const usualWidth = treeColumnWidth({ width, widthSet, fit: fitWidth, product: !!rootProp });
  // A row's details open beside the RCM's table: the tree gives the columns the room they need (a width
  // somebody dragged is kept).
  const shownWidth = rcmOn && !fmeaOn && panel && !expanded && !phone && !widthSet
    ? treeBeside({ width: usualWidth, frame: frame.current?.clientWidth, win: window.innerWidth, least: PANE.initial }) : usualWidth;
  // A row asked for (?sel=, a link, a new row) that's in the tree is the one
  // shown, even before the effect below reveals it: else the first row is shown
  // for a render and its panels ask for the wrong row's data.
  const want = pending.current != null && display.rows.has(pending.current) ? pending.current : null;
  const focus = tableOn && rcmFocus && display.rows.has(rcmFocus) ? rcmFocus
    : want ?? (display.rows.has(selected[mode]) ? selected[mode] : list[0]?.key ?? null);
  const focusRow = focus != null ? display.rows.get(focus) : null;
  // The position the selection is on (a function, failure or mode: its position).
  const selPos = isRcmRow(focusRow) || isMeasRow(focusRow) || isModelRow(focusRow) || isMissionRow(focusRow) || isMaintRow(focusRow) ? positionOf(focusRow) : focus;

  // A link on the page that names another row (?sel=: a task's row from the LSA tab's
  // Serves, a task's package): that row is revealed once it's in the tree, before the
  // address is set back to the position picked (the effect below).
  const selParam = params.get("sel");
  // A place asset asked for by Positions with itself picked (an old link, a bookmark): it's the
  // tree's heading there, not a row, so the first position would be shown in its place (planning
  // #1012). It opens by Locations, where it's a row.
  const placeAsked = !!root && !arrangeLock && mode === "positions" && selParam === root
    && data?.scope?.kind === "place" && data.scope.id === root && !display.rows.has(root);
  useEffect(() => {
    if (!placeAsked) return;
    const q = scopedArrangeQuery(params, "locations", { ownPage: !!rootProp });
    navigate(`${location.pathname}?${q}${location.hash}`, { replace: true, state: location.state });
  }, [placeAsked]); // eslint-disable-line react-hooks/exhaustive-deps
  const lastSel = useRef(selParam);
  useEffect(() => {
    if (selParam === lastSel.current) return;
    lastSel.current = selParam;
    if (!selParam || selParam === selPos || selParam === focus) return;
    pending.current = selParam;
    if (display.rows.has(selParam)) scope.reveal(selParam);
  }, [selParam, pending]); // eslint-disable-line react-hooks/exhaustive-deps
  // On a phone, a link that names a row (?sel=: from Home, Orders, a work order) opens that row's
  // details, as a tap on it does, once its asset's tree is in: not the bare tree with the row
  // highlighted. Once per visit, as a new entry, so Back still comes to the tree. Not the asset's
  // own top row (opening an asset from the Assets list names it): that opens on its tree.
  const arrivedDetail = useRef(false);
  useEffect(() => {
    if (arrivedDetail.current || !phone || !data || !selParam || selParam === root) return;
    if (location.state?.treeDetail) arrivedDetail.current = true; // the link opened them itself
    if (arrivedDetail.current || tableOn || !display.rows.has(selParam)) return;
    arrivedDetail.current = true;
    navigate(location.pathname + location.search, { state: { ...(location.state || {}), treeDetail: selParam, fromTree: true } });
  }, [phone, data, display, selParam, tableOn]); // eslint-disable-line react-hooks/exhaustive-deps

  // With a tab open beyond Summary, the address follows the row picked
  // (?sel=), once the tree is in, so a link opens on it with that tab. A class
  // shows its one tab without the address naming it: walking on from the class
  // to a position names it there, so Condition monitoring stays picked
  // (explorerTabs.js tabCarried). The row walked to is the one whose details are
  // on show: on a phone that's the row the address's state names, which arrives
  // a render after the row is picked, so the walk is read from it (and the
  // address is changed with that state, not the one before it). Back at the
  // tree on a phone nothing is on show, so the next row opens as any row does
  // there: on the tab its address names.
  const walkedFrom = useRef(null);
  useEffect(() => {
    const at = phone ? location.state?.treeDetail : focus;
    const shown = at != null ? display.rows.get(at) ?? null : null;
    const from = walkedFrom.current;
    if (data) walkedFrom.current = shown;
    if (!data || selPos == null || pending.current) return;
    const carried = shown && from !== shown && shown.key === selPos ? tabCarried(from, shown, { named: params.has(tabKey) }) : null;
    if (!carried && (tab === "summary" || params.get("sel") === selPos)) return;
    // Another row: a report open in the Failure reports tab was the last row's.
    // A point or channel open in full in the Measurements tab was the last row's too, and so was
    // a fit or a prediction open in the Modelling tab's table area.
    setQuery_((q) => {
      if (carried) q.set(tabKey, carried);
      q.set("sel", selPos);
      q.delete("report");
      // The packaging open in the LSA tab was the last row's as well.
      if (q.get("packaging") !== selPos) q.delete("packaging");
      for (const k of VIEW_PARAMS) q.delete(k);
      keepPaneFor(q, selPos);
    });
  }, [data, selPos, params, setQuery_, tab, pending]);
  Object.assign(scope, { shownWidth, focus, focusRow, selPos });
}
