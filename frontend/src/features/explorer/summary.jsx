// The Explorer's Summary panel.
import TreeDetail, { HeaderTabs } from "../../components/TreeDetail.jsx";
import Tabs from "../../components/ui/Tabs.jsx";
import { EXPLORER_PANEL_TABS, explorerCmms, shownTab, tabsFor } from "../../explorerTabs.js";
import { summaryActions } from "../../treeRowMenu.js";
import { designActions } from "../../products.js";
import { classFields } from "../../positionClass.js";

// The Summary tab's panel for the row picked (TreeDetail), and the phone's tabs.
export function buildSummary(scope) {
  const {
    navigate, location, params, root, phone, tab, modelsOn, tableOn, data, mode, title, heading, setQuery_, pushQuery, version, setSelected, setReportFor,
    headingRef, setTabMenu, tabMenu, setLifeAdd, load, say, structure, whole, focus, setTab, reveal, detailKey, pick, openRedundancy, redundancyNext,
    crumbGo, above, viewOnly, designScope, kids, rowMenu, nothing, emptyDetail, treeRow, row, posRow, fullButton, headMenu,
  } = scope;
  // On a phone the tabs over the tree say which row they're for (the row
  // picked), so they don't read as tabs for the tree itself.
  const phoneTabs = phone && posRow && tabsFor(posRow).length > 1 && (
    <div className="tp-tabs-wrap">
      {/* Its name opens its details, as a tap on its row does. */}
      <p className="tp-tabs-for text-muted xs">For{" "}
        <button type="button" className="link tp-tabs-for-name" onClick={() => pick(posRow.key, { go: true })}
                title={`Open ${posRow.ref.name || "this row"}'s details`}>
          <strong>{posRow.ref.name || "(no name)"}</strong>
        </button>
      </p>
      {EXPLORER_PANEL_TABS
        ? <HeaderTabs row={posRow} tab={tab} onTab={setTab} label={`What to show for ${posRow.ref.name || "this row"}`} idPrefix="tp" className="tp-tabs" />
        : <Tabs tabs={tabsFor(posRow)} value={shownTab(tab, posRow)} onChange={setTab} label={`What to show for ${posRow.ref.name || "this row"}`} className="tp-tabs" wholeTabs />}
    </div>
  );
  // A row picked in the panel (a crumb, a row in "Directly inside").
  const selectFromPanel = (k) => {
    if (!phone) return reveal(k);
    setSelected((s) => ({ ...s, [mode]: k }));
    return navigate(location.pathname + location.search, { state: { ...location.state, treeDetail: k }, replace: true });
  };
  // Back to the tree, always: a step back when the tree is what's behind (the row was tapped there), else
  // the tree itself (opened from a link, or after a report, one step back is this page again or another).
  const toTree = () => {
    if (location.state?.fromTree) return navigate(-1);
    const q = new URLSearchParams(params);
    q.delete("report");
    return navigate(`${location.pathname}?${q}`, { state: null });
  };
  const back = phone && (
    <button type="button" className="secondary td-back" onClick={toTree}>‹ {title}</button>
  );
  // The Failure reports tab (in the same panel): the report open (?report=),
  // opening one, filing one at a position (from the tab's button: shown under
  // the row picked once filed), and the tree read again when one opens or closes.
  const reportsApi = {
    id: params.get("report"),
    // Opening one is a step the browser's Back goes back over, to the list.
    open: (id) => (id ? pushQuery((q) => q.set("report", id), location.state && { ...location.state, fromTree: false }) : setQuery_((q) => q.delete("report"))),
    onNew: (id, name, known) => setReportFor({ id, name, known, select: row?.key ?? id }),
    onChanged: load,
    viewOnly,
  };
  // The Summary tab's page about the row picked: beside the tree in the pane
  // (a wide screen, its heading and tabs over it in the slim rows), or its own
  // screen on a phone.
  // The row's own changes (the tree's row menu, less Pin and Isolate), for
  // the Summary's add row and footer.
  const summaryActionsOf = (r) => (r ? [...designActions(summaryActions(r, { mode, viewOnly, kidsOf: (k) => kids.get(k) || 0 }), designScope, { row: r, viewOnly })
    .map((a) => ({ ...a, onSelect: () => rowMenu.onAction(r, a.id) })),
    // After Replace, Remove or Fit in the Summary panel: the tree read again, and said.
    { id: "fit-done", onSelect: (text) => { load(); if (text) say(text, "ok", { fade: true }); } },
    // The Summary's Add a counter…: a position's, or an asset's that's a location (its counter ages
    // every part on it), its form in the panel.
    ...((r.type === "pos" || r.type === "loc") && !viewOnly ? [{ id: "counter-add" }] : []),
    // Redundancy… (#1013): offered under Directly inside when like parts sit there (on the Models tab,
    // the rest of Maintenance's).
    ...(r.type === "pos" && explorerCmms() ? [{ id: "redundancy-open", onSelect: () => {
      const position = { id: r.key, name: r.ref.name || "(no name)", type: r.type, ...classFields(r.ref) };
      if (modelsOn) openRedundancy(position);
      else { redundancyNext.current = position; setTab("models"); }
    } }] : []),
    // The Summary's Life model section (#1005): Add a life model… opens the parameters form beside the
    // Models tab's table on this position; Open in Models shows the tab.
    ...(r.type === "pos" ? [
      { id: "life-open", onSelect: () => setTab("models") },
      ...(viewOnly ? [] : [{ id: "life-add", onSelect: () => { setLifeAdd(r.key); setTab("models"); } }]),
    ] : [])] : []);
  const summary = !tableOn && (
    <section className="tx-detail" aria-label="Details"
             onKeyDown={(e) => {
               if (e.key === "Escape" && !phone && focus) document.getElementById(`tp-${focus}`)?.focus();
             }}>
      {(!phone || detailKey) && (
        <TreeDetail ref={headingRef} display={whole} row={data && !nothing ? row : null} today={data?.today || ""}
                    onSelect={selectFromPanel} onCrumb={(k) => crumbGo(k, selectFromPanel)} above={above}
                    back={back} version={version} empty={emptyDetail} headless={!phone} heading={heading}
                    tab={tab} onTab={setTab} fullScreenButton={fullButton} reports={reportsApi} within={root} structure={structure}
                    menu={headMenu(data && !nothing ? treeRow : null, tabMenu || [])} onMenu={setTabMenu}
                    actions={summaryActionsOf(data && !nothing ? treeRow : null)} />
      )}
    </section>
  );
  Object.assign(scope, { phoneTabs, summary });
}
