import { Suspense, forwardRef, lazy, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { getMaintenancePosition } from "../api.js";
import Tabs from "./ui/Tabs.jsx";
import FailureReportsPanel from "./FailureReportsPanel.jsx";
import SignalsPanel from "./SignalsPanel.jsx";
import RowMenu from "./RowMenu.jsx";
import { ancestorsOf, structuralRow } from "../assetTree.js";
import {
  EXPLORER_PANEL_TABS, branchOf, classesInBranch, hasTabBar, isDesignRow, isProductRow, panelTabsFor, panelView, rowKind,
  shownTab, tabsFor, viewTarget,
} from "../explorerTabs.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { useAppConfig } from "../ConfigProvider.jsx";
import { useRoles } from "../RolesProvider.jsx";
import TreeSummary from "./TreeSummary.jsx";
import ProductSummary, { ProductPartsList } from "./ProductSummary.jsx";
import "./TreeSummary.css";
import { createRecent } from "../recentCache.js";
import { withFullPage } from "../panelMenu.js";
import Loading from "./ui/Loading.jsx";
import Panel from "./Panel.jsx";
import Breadcrumbs from "./ui/Breadcrumbs.jsx";
import useFoldedCrumbs from "./useFoldedCrumbs.js";
import "./TreeDetail.css";
import IconButton from "./ui/IconButton.jsx";

// The Parts and stock and Classes tabs' bodies (the pages they were, with their
// charts): loaded when one of the tabs is first opened.
const PartsPanel = lazy(() => import("../views/MaintenanceLists.jsx").then((m) => ({ default: m.PartsPanel })));
// The LSA tab's body (what each task needs, and the work packages: tasks done together on one visit).
const LsaPanel = lazy(() => import("./LsaPanel.jsx"));
const ClassFleet = lazy(() => import("./ClassFleet.jsx"));
const ClassForecastTab = lazy(() => import("./ClassForecastTab.jsx").then((m) => ({ default: m.ClassForecastTab })));
const ClassSparesTab = lazy(() => import("./ClassForecastTab.jsx").then((m) => ({ default: m.ClassSparesTab })));
const PositionRisk = lazy(() => import("./PositionRisk.jsx"));
// Maintenance › Strategy: the packages on the asset and how their visits meet (operators only).
const ExplorerStrategy = lazy(() => import("./ExplorerStrategy.jsx"));
const ClassesPanel = lazy(() => import("../views/MaintenanceLists.jsx").then((m) => ({ default: m.ClassesPanel })));

// The panel beside the asset tree: what the selected row is, in a glance. A
// position: where it sits, what's fitted, its status in words, its work
// (overdue first), its class and location, and what's directly inside it. An
// item: its serial, class, make and model, and where it is (the position it's
// fitted to, or the place it's kept). "Open the full page" (in the heading's
// "…" menu) goes to the row's own page, where it's edited (an item's history
// and fitments are there).
//
// The panel has tabs (explorerTabs.js): Summary (the above) for every row,
// RCM for a position, and Failure reports (FailureReportsPanel: what has
// failed at the row and below it, and what was done about it; `reports` is
// the page's: the report open, how to open one, file one, and the tree read
// again); Measurements (drawn by the Explorer as a tree-table: every measuring point at the row
// and inside it, ?point= its details); Parts and stock and Classes (the row's branch, or everything with
// ?scope=all; ?class= opens a class, ?show=structure the parts as structures).
// A product's design has no maintenance: its positions' Summary leaves out
// what's fitted, located, due and measured, and the product's own row shows
// the product (ProductSummary). On a wide screen the heading and the tabs (SlimHeader and
// HeaderTabs) sit in the two slim rows over the tree on both tabs, so they stay
// put when the tab changes; the panel itself is then `headless`. On the RCM tab
// the tree and the RCM are one table (TreePane with its columns).

export function fullPagePath(r) {
  if (r.type === "pos") return `/asset-register/positions/${r.key}`;
  if (r.type === "loc") return `/asset-register/locations/${r.key}`;
  if (r.type === "item") return `/asset-register/items/${r.key}`;
  return null;
}

// What a position page fetch gives the panel (tasks, work orders, since when
// fitted): fetched a moment after the selection settles, so arrowing down the
// tree doesn't fetch every row on the way. The last few are kept (until the
// tree is read again), so coming back to a row, or to the Summary tab, shows
// them at once instead of "Loading…" while they're fetched again.
const SEEN = createRecent(30);
const seenKey = (id, version) => `${version}:${id}`;
// Each time the tree is read again (a change, or the page opened afresh).
export function forgetPositions() {
  SEEN.clear();
}
function fetchPosition(id, version) {
  return getMaintenancePosition(id).then((data) => {
    const got = { id, data, error: null };
    SEEN.set(seenKey(id, version), got);
    return got;
  });
}
// A change saved from the panel, kept in its copy too (so switching tabs and
// back shows it, not the text from before).
export function rememberChange(id, version, change) {
  const key = seenKey(id, version);
  const seen = SEEN.get(key);
  if (seen?.data) SEEN.set(key, { ...seen, data: { ...seen.data, ...change } });
}
// Read ahead (the RCM tab, for the position picked), so switching to Summary
// shows its work at once.
export function prefetchPosition(id, version) {
  if (!id || SEEN.has(seenKey(id, version))) return;
  fetchPosition(id, version).catch(() => {});
}
export function usePosition(id, version) {
  const [state, setState] = useState(() => SEEN.get(seenKey(id, version)) || { id: null, data: null, error: null });
  useEffect(() => {
    if (!id) return undefined;
    const key = seenKey(id, version);
    const seen = SEEN.get(key);
    if (seen) {
      setState(seen);
      return undefined;
    }
    let live = true;
    const t = setTimeout(() => {
      fetchPosition(id, version)
        .then((got) => live && setState(got))
        .catch((e) => live && setState({ id, data: null, error: e.message }));
    }, 180);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [id, version]);
  if (state.id === id) return state;
  return SEEN.get(seenKey(id, version)) || { id, data: null, error: null };
}

function Summary({ row: picked, display: shownIn, structure, today, onSelect, version, actions }) {
  // By Classes, a position's facts and counts come from its place in the Positions tree.
  const { row, display } = structuralRow(structure, picked, shownIn);
  const position = usePosition(row.type === "pos" ? row.key : null, version);
  const props = {
    row, display, today, onSelect, position, fullPage: fullPagePath(row), actions, version,
    onContextSaved: (text) => rememberChange(row.key, version, { operating_context: text }),
  };
  if (isProductRow(row)) return <ProductSummary {...props} />;
  return <TreeSummary {...props} design={isDesignRow(row)} />;
}

// ?scope=all (Show all …), ?show= and ?class=: the Parts and stock and
// Classes tabs' own, kept in the address so a link (and the old pages'
// addresses, redirects.js) opens them as they were.
// The address changes in place, keeping its state (on a phone, the panel open
// as its own screen).
function useTabQuery() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const set = (key, value) => {
    const next = new URLSearchParams(location.search);
    if (value) next.set(key, value);
    else next.delete(key);
    navigate(`${location.pathname}?${next}${location.hash}`, { replace: true, state: location.state });
  };
  return {
    all: params.get("scope") === "all", setAll: (on) => set("scope", on ? "all" : null),
    show: params.get("show") || "list", setShow: (v) => set("show", v === "list" ? null : v),
    open: params.get("class") || null, setOpen: (name) => set("class", name),
  };
}

const loading = <Loading card />;

// Whether a position has positions below it in the tree on show (at any depth: the display's sums),
// so its Condition monitoring tab lists them with it rather than its own risk alone.
export function hasPositionsBelow(row, display) {
  const r = display?.rows?.get(row.key) || row;
  return (r.sum?.positions || 0) > 0;
}

function PartsTab({ row, display }) {
  const q = useTabQuery();
  const branch = useMemo(() => branchOf(display, row.key), [display, row.key]);
  const design = isDesignRow(row);
  return (
    <Suspense fallback={loading}>
      {isProductRow(row) && <ProductPartsList productId={row.key} />}
      <PartsPanel branch={branch} scopeName={row.ref.name} design={design} all={q.all} onAll={q.setAll}
                  show={q.show} onShow={q.setShow} />
    </Suspense>
  );
}

function ClassesTab({ row, display }) {
  const q = useTabQuery();
  const here = useMemo(() => classesInBranch(display, branchOf(display, row.key)), [display, row.key]);
  return (
    <Suspense fallback={loading}>
      <ClassesPanel here={here} scopeName={row.ref.name} all={q.all} onAll={q.setAll} open={q.open} onOpen={q.setOpen} />
    </Suspense>
  );
}

// The panel's heading, the same on every tab: two slim rows. The first: the
// way up (and the last thing done) as small text over the row's name, its
// kind, tag and checks, with two controls on the right, the same on every tab:
// the "…" menu (HeaderMenu: the tab's own items, then Open the full page) and
// Full screen. Adding, pinning and the rest of a row's changes are in the
// tree's row menu (right-click, its ⋯, Shift+F10), not here. The second row,
// under the way up and the name: the tabs. On a wide screen the two rows sit
// beside the tree's own two over the tree, on every tab (TreePane's head and
// headTabs); on a phone they head the panel.
//
// With a branch of the tree pinned, the way up still shows the whole path:
// `above(key)` says which crumbs are above the pinned row (a click there moves
// the pin up, `onCrumb` decides). `menu`: the tab's items (panelMenu.js).
// `popover`: something the menu opened that hangs under the controls (the
// RCM's column chooser).
// `heading`: the name's heading level, 1 on the Explorer's own page; 2 where
// the tree sits inside a page with its own h1 (a product's).
export function SlimHeader({
  display, row, onSelect, onCrumb = onSelect, above = null, fullScreenButton, headingRef, meta, menu = [], popover = null, message,
  heading = 1, actions = null,
}) {
  const crumbs = ancestorsOf(display, row.key).map((k) => ({ key: k, label: display.rows.get(k).ref.name, above: !!above?.(k) }));
  // The way up on one line: names whole, the upper steps behind "…" when they don't all fit (a message
  // beside it takes its room first).
  const { ref: way, skip } = useFoldedCrumbs(crumbs.map((c) => c.key).join("/") + (message ? "+" : ""), crumbs.length);
  const behind = crumbs[skip - 1];
  const p = row.ref;
  const H = heading === 2 ? "h2" : "h1";
  return (
    <div className="tt-bar-head">
      <div className="tt-name">
        {(crumbs.length > 0 || message) && (
          <div className="tt-sub">
            {crumbs.length > 0 && (
              <Breadcrumbs ref={way} size="sm" fit="fold" items={[
                behind && { key: "…", label: "…", onClick: () => onCrumb(behind.key), ariaLabel: `Up to ${behind.label}`,
                  title: crumbs.slice(0, skip).map((c) => c.label).join(" / ") },
                ...crumbs.slice(skip).map((c) => ({
                  key: c.key, label: c.label, onClick: () => onCrumb(c.key),
                  title: c.above ? `${c.label}: pin this branch instead` : c.label,
                })),
              ]} />
            )}
            {message}
          </div>
        )}
        <div className="tt-name-row">
          <H className="tt-h1"><span ref={headingRef} tabIndex={-1} className="td-title">{p.name || "(no name)"}</span></H>
          {p.tag && <code className="tt-tag text-muted xs">{p.tag}</code>}
          {meta}
        </div>
      </div>
      <div className="tt-actions">
        {/* A tab's own visible actions (Operations: Forecast ›), before the "…". */}
        {actions}
        <HeaderMenu items={withFullPage(menu, fullPagePath(row))} />
        {fullScreenButton}
        {popover}
      </div>
    </div>
  );
}

// The heading's "…": the tab's items (a link for Open the full page), greyed
// where a row has none (a group), so the heading looks the same on every row.
export function HeaderMenu({ items }) {
  // The row menu (RowMenu: arrows, type-to-jump, reasons shown), the same as the row's own: one
  // renderer for every menu. With nothing for this row (a group), the button stays, greyed.
  if (!items.length) {
    return (
      <IconButton variant="secondary" className="ovm-trigger" label="More actions" title="Nothing more for this row" disabled>
        <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
          <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
        </svg>
      </IconButton>
    );
  }
  return <GroupedHeaderMenu items={items} />;
}

// The heading's "…" with groups (the Modelling tab's: Life model ›, RBD ›, Prediction ›): the
// row menu's two levels, opened under the button; → opens a group, at 400 px it opens in place.
function GroupedHeaderMenu({ items }) {
  const [at, setAt] = useState(null);
  const btn = useRef(null);
  const navigate = useNavigate();
  const find = (list, id) => {
    for (const it of list) {
      if (it.id === id) return it;
      const got = it.items && find(it.items, id);
      if (got) return got;
    }
    return null;
  };
  // No line at either end (a group with nothing after it on a phone).
  const trim = (list) => list.filter((it, i) => !(it.separator && (i === 0 || i === list.length - 1)));
  const strip = (list) => trim(list).map((it) => (it.separator ? it : {
    id: it.id, label: it.label, disabled: !!it.disabled, reason: it.disabled ? it.reason || it.title : undefined, note: it.note, danger: it.danger || undefined, to: it.to,
    ...(it.items ? { items: strip(it.items) } : {}),
  }));
  return (
    <div className="ovm">
      <IconButton ref={btn} variant="secondary" className="ovm-trigger" label="More actions" aria-haspopup="menu"
              aria-expanded={!!at}
              onClick={() => {
                if (at) { setAt(null); return; }
                const r = btn.current.getBoundingClientRect();
                setAt({ x: Math.max(8, r.right - 260), y: r.bottom + 4 });
              }}>
        <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
          <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
        </svg>
      </IconButton>
      {at && (
        <RowMenu items={strip(items)} at={at} label="More actions"
                 onClose={() => { setAt(null); btn.current?.focus(); }}
                 onChoose={(id) => {
                   const it = find(items, id);
                   if (it?.to) navigate(it.to);
                   else it?.onSelect?.();
                 }} />
      )}
    </div>
  );
}

// The panel's tabs (Summary, RCM), under its heading. A row with Summary alone has none; an item
// class has its one tab, Condition monitoring (a position on an asset has that tab too).
//
// With EXPLORER_PANEL_TABS (explorerTabs.js), the flat row ordered by use (Summary · Maintenance ·
// Monitoring · RCM · FME(C)A · Models · History), the tabs that don't fit folded into "⋯ N" (the
// shared Tabs with `overflow`), and a tab's inner views (Maintenance: Tasks · What it needs ·
// Packages) as a SegmentedControl under the row. `onTab(tab, {view})` then also names the ?mview=
// of the inner view picked (Packages, Forecast), null for none. `idPrefix`: "td" for the panel's
// own row.
export function HeaderTabs({ row, tab, onTab, label = "What to show for this row", idPrefix = "td", className = "tt-tabs" }) {
  const { menu_preview: preview } = useAppConfig();
  // Reliafy Maintenance's operators: Maintenance › Strategy is theirs.
  const operators = !!useRoles()?.has?.maintenance;
  const [params] = useSearchParams();
  if (!hasTabBar(row)) return null;
  if (EXPLORER_PANEL_TABS) {
    const opts = { preview: !!preview, operators };
    const tabs = panelTabsFor(row, opts);
    const at = panelView(tab, row, { ...opts, mview: params.get("mview") });
    const here = tabs.find((t) => t.id === at?.tab);
    const go = (tabId, view = null) => {
      const to = viewTarget(row, tabId, view, opts);
      if (to) onTab(to.tab, { view: to.mview });
    };
    return (
      <div className="ptabs">
        <Tabs tabs={tabs} value={at?.tab} onChange={(id) => { if (id !== at?.tab || params.get("report")) go(id); }} label={label} idPrefix={idPrefix}
              className={className} overflow />
        {here && here.views.length > 1 && (
          <SegmentedControl size="sm" className="ptabs-views" label={`${here.label}: what to show`} value={at.view}
                            onChange={(v) => go(here.id, v)}
                            options={here.views.map((v) => ({ value: v.id, label: v.label, title: v.title }))} />
        )}
      </div>
    );
  }
  return <Tabs tabs={tabsFor(row)} value={shownTab(tab, row)} onChange={onTab} label={label} idPrefix={idPrefix} className={className} wholeTabs />;
}

// The id of the tab that names the panel (its aria-labelledby): the tab shown (with the panel
// tabs, the one its view is in; never folded into "⋯").
function panelLabelId(tab, row, mview, preview, operators) {
  if (!EXPLORER_PANEL_TABS) return `td-tab-${shownTab(tab, row)}`;
  return `td-tab-${panelView(tab, row, { mview, preview, operators })?.tab || "summary"}`;
}

// `menu`: the "…" items the tab's body gave (through `onMenu`, panelMenu.js),
// for the heading here on a phone; on a wide screen the page draws the heading.
const TreeDetail = forwardRef(function TreeDetail({
  display, row, today, onSelect, onCrumb, above, back, version, empty, tab, onTab, fullScreenButton, headless = false, actions = [],
  reports = null, heading = 1, menu = [], onMenu = null, within = null, structure = null,
}, headingRef) {
  const { menu_preview: preview } = useAppConfig();
  const operators = !!useRoles()?.has?.maintenance;
  const [params] = useSearchParams();
  // The panel beside the tree is a wide Panel (Panel.jsx), bare: its head is the slim rows (drawn over
  // the tree on a wide screen, here on a phone) and its body the tab's. Opening and closing it are the
  // page's, as before, so it has no × of its own.
  const frame = { mode: "wide", bare: true, legacyClass: "", className: "td", ariaLabel: row?.ref?.name ? `${row.ref.name}: details` : "Details" };
  if (!row) return <Panel {...frame}>{back}{empty}</Panel>;
  const tabbed = hasTabBar(row);
  // Maintenance › Strategy is offered to operators only: anyone else sees the row's Summary (and
  // its read is never asked for).
  const asked = shownTab(tab, row);
  const shown = asked === "strategy" && !operators ? "summary" : asked;
  const labelledBy = tabbed ? panelLabelId(tab, row, params.get("mview"), !!preview, operators) : undefined;
  return (
    <Panel {...frame}>
      {back}
      {!headless && (
        <div className="td-head">
          <SlimHeader display={display} row={row} onSelect={onSelect} onCrumb={onCrumb || onSelect} above={above}
                      fullScreenButton={fullScreenButton} headingRef={headingRef} heading={heading} menu={menu}
                      meta={rowKind(row) ? <span className="tt-kind text-muted xs">{rowKind(row)}</span> : null} />
          <HeaderTabs row={row} tab={tab} onTab={onTab} />
        </div>
      )}
      <div className="td-body" role={tabbed ? "tabpanel" : undefined} id={tabbed ? "td-panel" : undefined}
           aria-labelledby={labelledBy}>
        {shown === "reports" && reports
          ? <FailureReportsPanel row={row} display={display} today={today} version={version} reports={reports} onMenu={onMenu} onSelect={onSelect} />
          // The Measurements tab is the tree-table (AssetExplorer, MeasurementTable.jsx), not a panel.
          // So is the Modelling tab (AssetExplorer, ModelTable.jsx).
          : shown === "measurements" || shown === "models"
          ? null
          : shown === "lsa"
          ? <Suspense fallback={loading}><LsaPanel row={row} today={today} onMenu={onMenu} /></Suspense>
          // The Maintenance tab: the same table of tasks, every task on the row (LsaPanel's "maintenance" variant).
          : shown === "maintenance"
          ? <Suspense fallback={loading}><LsaPanel key="maintenance" row={row} today={today} onMenu={onMenu} variant="maintenance" /></Suspense>
          : shown === "strategy"
          ? <Suspense fallback={loading}><ExplorerStrategy row={row} version={version} /></Suspense>
          : shown === "signals"
          ? <SignalsPanel row={row} onMenu={onMenu} />
          : shown === "parts"
          ? <PartsTab row={row} display={display} />
          : shown === "classes"
          ? <ClassesTab row={row} display={display} />
          // The Condition monitoring tab. A position's (any arrangement): its own risk now, in words
          // then its two charts, or why there is none and how to get one (the Modelling tab).
          // With positions below it (a position with positions inside, or a place), the table of every
          // position there and below with condition monitoring, its own first (ClassFleet `below`).
          : shown === "condition" && (row.type === "loc" || (row.type === "pos" && hasPositionsBelow(row, display)))
          ? <Suspense fallback={loading}><ClassFleet row={row} version={version} onSelect={onSelect} within={within} below /></Suspense>
          : shown === "condition" && row.type === "pos"
          ? <Suspense fallback={loading}><PositionRisk positionId={row.key} version={version} detail onModelling={() => onTab("models")} /></Suspense>
          // By Classes, a class's row: the fleet (every position under it, with risk now; `within`:
          // the one asset on show, its top position's id: only the positions inside it).
          // By Classes, a class's Forecast and Spares (through its positions' position classes).
          : shown === "forecast" && row.type === "cls"
          ? <Suspense fallback={loading}><ClassForecastTab row={row} display={display} onSelect={onSelect} within={within} /></Suspense>
          : shown === "spares" && row.type === "cls"
          ? <Suspense fallback={loading}><ClassSparesTab row={row} display={display} within={within} /></Suspense>
          : shown === "condition"
          ? <Suspense fallback={loading}><ClassFleet row={row} version={version} onSelect={onSelect} within={within} /></Suspense>
          : <Summary row={row} display={display} structure={structure} today={today} onSelect={onSelect} version={version} actions={actions} />}
      </div>
    </Panel>
  );
});

export default TreeDetail;
