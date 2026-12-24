// What the Explorer does after a dialog changes the tree.
import { markFresh } from "../../freshRows.js";
import { getProduct } from "../../api.js";
import { filterOpen, withNewRow } from "../../assetTree.js";
import { builtText } from "../../products.js";
import { moveTargets } from "../../treeRowMenu.js";

// After a change made in a dialog (a new row, a rename, a move, an item built, an event logged, a report filed): what's read again and said.
export function treeChanges(scope) {
  const {
    tabKey, workOrders, navigate, location, params, phone, setData, data, mode, setOpenBy, setFopen, setModal, setNewParent, setNewAt, setRowModal,
    reportFor, setReportFor, setEventFor, setBuildFor, pending, load, say, whole, filter, defaultOpen,
  } = scope;

  // A position or place created from the dialog: the row in the tree and picked at once, with a
  // few words to say so, then the tree read again (its counts and roll-up).
  // A position added inside another (New position inside, or the Summary's add row): the parent
  // stays picked, opened, with the new row marked under it (fresh), so the next New position inside
  // adds a sibling, never a position inside the one just made (record SYS-J02). One at the top level,
  // or a location, is picked itself, as before.
  const created = (kind, made, sent) => {
    setModal(null);
    setNewParent(null);
    setNewAt(null);
    const parent = kind === "position" && sent?.parentId ? sent.parentId : null;
    pending.current = parent || made.id;
    if (parent) {
      if (filter) setFopen((x) => new Set([...(x || filterOpen(filter)), parent]));
      else setOpenBy((o) => ({ ...o, [mode]: new Set([...(o[mode] || defaultOpen), parent]) }));
    }
    if (kind === "position") markFresh([made.id]);
    setData((d) => withNewRow(d, kind, made, sent));
    const inside = parent ? whole.rows.get(parent)?.ref?.name : null;
    say(`Added ${made.name || (kind === "location" ? "the location" : "the position")}${inside ? ` inside ${inside}` : ""}.`, "ok", { fade: true });
    load();
  };
  const closeModal = () => {
    setModal(null);
    setNewParent(null);
    setNewAt(null);
  };
  // The FME(C)A print view; its "Back" returns here (a product's structure
  // tab included: a design isn't in the Explorer's own tree).
  const openPrint = (id) => navigate(`/asset-register/positions/${id}/fmea`,
    { state: { back: `${location.pathname}${location.search}` } });
  scope.openPrint = openPrint;
  // After a rename, move or retire from the row menu: the tree read again,
  // the row kept picked (moved: shown in its new place; retired: the row it
  // was inside picked instead), and a few words to say so.
  const rowChanged = (row, { select = row.key, text }) => {
    setRowModal(null);
    if (select != null) pending.current = select;
    load();
    say(text, "ok", { fade: true });
    if (select != null) setTimeout(() => document.getElementById(`tp-${select}`)?.focus({ preventScroll: true }), 300);
  };
  // After a failure report is filed (the row menu's New failure report…, or
  // the Failure reports tab's button): the tree read again (its roll-up), the
  // report open in the Failure reports tab under the row it was filed from
  // (?tab=reports&sel=&report=), and a few words to say so. On a phone the
  // panel is its own screen, opened on that row.
  // The product row's menu's Build an item…: the product read, then the same
  // dialog as its Summary's; once built, the tree read again and a few words.
  const buildFrom = (id) => {
    getProduct(id).then(setBuildFor, (e) => say(`The product didn't load: ${e.message}`, "error"));
  };
  scope.buildFrom = buildFrom;
  const built = (out) => {
    setBuildFor(null);
    load();
    say(builtText(out), "ok");
  };
  // An event logged: the tree read again (its work), and what it raised said.
  const eventLogged = (out) => {
    setEventFor(null);
    load();
    const raised = out.work_orders_raised || [];
    say(raised.length
      ? `Logged ${out.event.event_type}: raised ${raised.map((w) => `#${w.number}`).join(", ")}.`
      : workOrders ? `Logged ${out.event.event_type}. No task here is waiting for it, or its work order is open already.`
        : `Logged ${out.event.event_type}. It's kept in the history, as data.`, "ok", { fade: !raised.length });
  };
  const reportFiled = (view, said, at = null) => { // `at`: the position to open it on, not the row it was begun from
    const select = at || reportFor?.select || view.position?.id;
    setReportFor(null);
    if (select != null) pending.current = select;
    load();
    const q = new URLSearchParams(params);
    q.set(tabKey, "reports");
    if (select != null) q.set("sel", select);
    q.set("report", view.id);
    navigate(`${location.pathname}?${q}${location.hash}`, { replace: true, state: phone ? { treeDetail: select } : location.state });
    say(said || `Reported ${view.label}.`, "ok", { fade: true });
  };
  // Where a row can move to: its kind's tree, without it and what's inside it.
  const targetsFor = (row) => moveTargets(row.type === "loc" ? data?.locations : data?.positions, row.key);
  Object.assign(scope, { created, closeModal, rowChanged, built, eventLogged, reportFiled, targetsFor });
}
