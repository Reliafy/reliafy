// The Explorer's question about a position just added, and the tree's add row.
import { useEffect, useMemo } from "react";
import TreeAsk from "../../components/TreeAsk.jsx";
import { askBody, treeAsk } from "../../treeAsk.js";
import { forgetFresh } from "../../freshRows.js";
import { setWords as redundancyWords } from "../../redundancy.js";
import { createRedundancyGroup } from "../../api.js";
import { requestFitting } from "../../fittingRequest.js";
import { saveErrorText } from "../../confirm.js";
import { showsAddRow } from "../../treeRowMenu.js";
import { explorerCmms } from "../../explorerTabs.js";
import { TOP } from "./pieces.js";

// The question under a position just added (treeAsk.js), and the tree's add row.
export function useTreeAsk(scope) {
  const {
    root, tab, modelsOn, tableOn, data, mode, setSelected, setModal, setNewParent, setNewAt, fresh, askDismissed, setAskDismissed, askBusy,
    setAskBusy, load, setSheetFor, sheetFor, setPanel, say, whole, pinKey, filter, selPos, setTab, openRedundancy, redundancyNext, viewOnly, nothing,
    importOn,
  } = scope;
  useEffect(() => { if (sheetFor && !importOn) setSheetFor(null); }, [importOn, setSheetFor]); // eslint-disable-line react-hooks/exhaustive-deps

  // The tree's quiet last row: a new position (or location) at the top level.
  // Inside a pinned branch, or one tree on show (a product's structure, an
  // item's tree), it goes inside that branch's top instead.
  // Look-alike positions just added (record SYS-J02): the newest one with a sibling that looks alike,
  // neither in a redundancy set, is asked about in a line under its row ("Backs up Controller?"),
  // and the answer saved as a set (treeAsk.js). The Summary tab's plain tree only; never view only,
  // nor with the tree and failure reports alone (explorerTabs.js): the sets are the rest of Maintenance's.
  const posById = useMemo(() => new Map((data?.positions || []).map((p) => [p.id, p])), [data]);
  const posInfo = (id) => {
    const p = posById.get(id);
    return p ? { id, name: p.name, position_class: p.position_class, part_id: p.item?.part_id, redundancy: p.redundancy,
      parent: p.parent_id || null } : null;
  };
  const siblingsOf = (row) => (data?.positions || []).filter((p) => p.parent_id === row.parent).map((p) => posInfo(p.id));
  const askNow = explorerCmms() && !tableOn && tab === "summary" && !viewOnly && !filter ? treeAsk(fresh, askDismissed, posInfo, siblingsOf) : null;
  const answerAsk = async (how) => {
    if (!askNow || askBusy) return;
    const ids = [...askNow.others.map((o) => o.id), askNow.key]; // the older first: "Controller / Controller 2"
    setAskBusy(true);
    try {
      const g = await createRedundancyGroup(askBody(how, ids));
      forgetFresh(ids);
      say(`Marked ${g.name}: ${redundancyWords(g)}.`, "ok", { fade: true });
      load();
    } catch (e) {
      say(saveErrorText(e, { offline: navigator.onLine === false }), "error");
    } finally {
      setAskBusy(false);
    }
  };
  const askMore = () => {
    const parent = posInfo(askNow.key)?.parent;
    const p = parent ? posById.get(parent) : null;
    if (!p) return;
    const position = { id: p.id, name: p.name || "(no name)", type: "pos" };
    if (modelsOn) openRedundancy(position);
    else { redundancyNext.current = position; setTab("models"); }
  };
  const treeAskLine = askNow ? {
    key: askNow.key,
    node: <TreeAsk name={posById.get(askNow.key)?.name || "(no name)"} others={askNow.others} busy={askBusy}
                   onAnswer={answerAsk} onMore={askMore}
                   onDismiss={() => setAskDismissed((x) => new Set([...x, askNow.key, ...askNow.others.map((o) => o.id)]))} />,
  } : null;
  // The rows just added under the row picked: marked, so a run of adds shows where they went.
  const freshHere = useMemo(() => new Set(fresh.filter((id) => selPos && posById.get(id)?.parent_id === selPos)), [fresh, posById, selPos]);

  const addRow = (() => {
    if (!data || nothing || !showsAddRow(tab)) return null; // the Summary tab only, as New … inside in a row's menu
    if (mode === "classes") return null; // a class's rows come from what's fitted: positions are added by Positions
    const kind = mode === "locations" ? "location" : "position";
    const top = pinKey || root;
    let parent = TOP;
    let label = `New ${kind}`;
    if (!pinKey && kind === "location" && data.scope?.kind === "design") {
      // A product's page, by Locations: a new location at the top of its layout.
      label = `New location inside ${data.scope.name || "(no name)"}`;
    } else if (root && !pinKey && kind === "location" && data.scope?.kind !== "place") {
      return null; // an item's tree: its locations come from its product (add inside one of them)
    } else if (!pinKey && kind === "position" && data.scope?.kind === "place") {
      // One place open on its own: a new top position is at that place (so it's in this asset).
      return {
        label: `New position at ${data.scope.name || "(no name)"}`, disabled: !!viewOnly, reason: viewOnly,
        onAdd: () => { setNewParent(TOP); setNewAt(data.scope.id); setModal("position"); },
      };
    } else if (top) {
      const r = whole.rows.get(top);
      if (!r || r.type !== (kind === "location" ? "loc" : "pos")) return null;
      parent = top;
      label = `New ${kind} inside ${r.ref.name || "(no name)"}`;
    }
    // Add several… beside it (#1011): like positions at once inside the same parent (a product's
    // eight motors), its form under the parent's Summary, as the row's own Add several… opens it.
    const several = kind === "position" && parent !== TOP ? {
      label: "Add several…",
      onAdd: () => {
        setSelected((s) => ({ ...s, [mode]: parent }));
        setPanel(true);
        if (tab !== "summary") setTab("summary");
        requestFitting(parent, "several");
      },
    } : null;
    return {
      label, disabled: !!viewOnly, reason: viewOnly, several,
      onAdd: () => { setNewParent(parent); setModal(kind); },
    };
  })();
  Object.assign(scope, { treeAskLine, freshHere, addRow });
}
