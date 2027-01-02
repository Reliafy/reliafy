import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { getDesignRollup, getMaintenanceTree, listFailureReports, listUnreportedFailures } from "../api.js";
import {
  ALL_STATUSES, CONSEQUENCES, DEFAULT_FILTERS, DESIGN_FILTERS, SORTS, STATUS_CHIPS, builtItemChoices, builtItemPlace, consequenceShort,
  countsSentence, filtering, filtersOn, isOpen, levelText, openFor, positionsInScope, positionsWithin, queryParams, reportsCsv, scopeOf, statusLabel, unreportedText,
} from "../failureReports.js";
import { closingText, positionPath, shortPath } from "../reportHandover.js";
import { isDesignRow } from "../explorerTabs.js";
import { PRODUCTS_GUIDE } from "../products.js";
import FailureReportDetail from "./FailureReportDetail.jsx";
import Panel from "./Panel.jsx";
import FailureRanking from "./FailureRanking.jsx";
import DowntimePanel from "./DowntimePanel.jsx";
import { VIEWS, viewAsked } from "../failureRanking.js";
import { choiceAsk } from "../urlAsks.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { Field, PositionPicker, fmtDate } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { usePanelMenu } from "../panelMenu.js";
import { csvFileName, downloadCsv, sheetCsv } from "../csv.js";
import "./FailureReports.css";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Loading from "./ui/Loading.jsx";
import { Select } from "./ui/Controls.jsx";
import { formatCount } from "../format.js";
import usePhone from "../usePhone.js";
import ListSearch from "./ListSearch.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import LoadFailed from "./LoadFailed.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Button from "./ui/Button.jsx";

// The Explorer's Failure reports tab: every report at the row picked and
// below it (a position and everything inside it; a location's positions; the
// reports an item was involved in), newest first, open ones unless asked
// otherwise. The counts in a line, chips for the stage, a search box, the
// consequence, failure mode, dates and order to narrow it, and "Show more"
// for a long list. A row opens the report in place of the list (?report= in
// the address, so a link opens on it). "New failure report…" (a position's row
// menu, and the panel heading's "…" menu, given through `onMenu`) files one at
// the position picked (a location or an item: which position, first).
//
// `reports` is the page's: {id (the report open), open(id | null), onNew
// (positionId, name, known: what the history says of the failure already), onChanged (the tree read again), viewOnly}.
//
// On a product's page (a design's position, the product's own row included) the
// list is the reports raised on the items built from the product, at the position
// implementing the row on each item and below it (the server rolls them up given
// the design position), every one, open first; each row says which item (serial).
// No report is filed on a design: "New failure report" asks which built item it was
// on and where on it (that item's position, or one inside it), then files it there.

const HELP = { guide: "failure-reports-on-your-asset-tree" };
const BUILD_HELP = { guide: PRODUCTS_GUIDE };
// A touch screen has no right-click: there, each row's ⋯ button opens its menu.
const touch = () => typeof window !== "undefined" && !!window.matchMedia?.("(hover: none)").matches;
const PAGE = 50;

function PickPositionModal({ positions, onClose, onPick }) {
  const [id, setId] = useState(positions[0]?.id || null);
  return (
    <FormModal title="Which position?" submitLabel="Next" canSubmit={!!id} missing={id ? null : "Pick the position it happened at."} onClose={onClose}
               onSubmit={async () => onPick(positions.find((p) => p.id === id))}>
      <p className="text-muted">A failure report sits at a position. Pick the one it happened at.</p>
      <Field label="Position">
        <PositionPicker positions={positions} value={id} onChange={setId} emptyLabel="Choose…" />
      </Field>
    </FormModal>
  );
}

// A report filed from a product's design: which item built from it (by serial),
// then where on it (the item's position for this row, or any position inside it:
// the coupling on pump set 1), so a report needn't start from the right tree row.
function PickItemModal({ items, onClose, onPick }) {
  const [id, setId] = useState(items[0]?.id || "");
  const [where, setWhere] = useState(null);
  const [inside, setInside] = useState(null);
  useEffect(() => {
    setWhere(id || null);
    setInside(null);
    if (!id) return undefined;
    let live = true;
    getMaintenanceTree({ within: id })
      .then((d) => live && setInside(positionsWithin(d.positions, id)))
      .catch(() => live && setInside([]));
    return () => { live = false; };
  }, [id]);
  const pick = () => {
    const it = items.find((x) => x.id === id);
    const at = where && where !== id ? (inside || []).find((p) => p.id === where) : null;
    onPick(at ? { ...it, id: at.id, name: at.name } : it);
  };
  return (
    <FormModal title="Which item?" submitLabel="Next" canSubmit={!!id} missing={id ? null : "Pick the item it happened on."} onClose={onClose} onSubmit={async () => pick()}>
      <p className="text-muted">A failure report is about one item built from this product. Pick the one it happened on, then where on it.</p>
      <Field label="Item (serial)">
        <Select value={id} autoFocus onChange={(e) => setId(e.target.value)}>
          {items.map((it) => <option key={it.id} value={it.id}>{it.label}</option>)}
        </Select>
      </Field>
      {inside && inside.length > 1 && (
        <Field label="Where on it">
          <PositionPicker positions={inside.map((p) => (p.id === id ? { ...p, name: `${p.name} (the whole item)` } : p))}
                          value={where} onChange={(v) => setWhere(v || id)} emptyLabel={null} aria-label="Where on it" />
        </Field>
      )}
    </FormModal>
  );
}

function Row({ r, scopeKind, today, onOpen }) {
  const level = levelText(r.level);
  const where = level || (scopeKind === "pos" ? "" : r.position?.name || "");
  const unit = r.unit && (r.unit.serial ? `Serial ${r.unit.serial}` : "(no serial)");
  // A part named after its position is said once.
  const item = r.item?.name && r.item.name !== r.position?.name ? r.item.name : null;
  const sub = [unit, where, item, r.failure_mode?.text, r.consequence && consequenceShort(r.consequence), r.with && isOpen(r.status) && `with ${r.with.name}`,
    isOpen(r.status) && openFor(r.filed_on, today)]
    .filter(Boolean).join(" · ");
  const status = r.duplicate_of ? `The same as ${r.duplicate_of.label}` : r.to_look_at && r.status === "closed" ? "Closed, not a failure" : statusLabel(r.status);
  return (
    <li>
      <button type="button" className="plain fr-row" onClick={() => onOpen(r.id)}>
        <span className="fr-label">{r.label}</span>
        <span className="fr-title">{r.title}</span>
        <span className="fr-sub text-muted sm">{sub || "At this position"}</span>
        <span className="fr-when text-muted sm">{fmtDate(r.occurred_on)}</span>
        <span className="fr-pills">
          {r.open_actions > 0 && <span className="text-muted sm fr-open-actions">{r.open_actions} open {r.open_actions === 1 ? "action" : "actions"}</span>}
          {r.to_look_at && isOpen(r.status) && <span className="td-pill">To look at</span>}
          <span className={`td-pill st-${r.status}`}>{status}</span>
        </span>
      </button>
    </li>
  );
}

// Failures in the history here that nobody filed a report for (a part removed for a failure, a
// repair that found one): a reader of the list would otherwise take them for never having happened.
// "Report it…" opens the form on that position, with what the history says already: the day, how it failed and who
// recorded it.
function Unreported({ data, rootId, onReport }) {
  if (data?.error) return <InlineError>Couldn't check for failures with no report: {data.error}</InlineError>;
  if (!data?.total) return null;
  const left = data.total - data.failures.length;
  return (
    <Panel.Section title="Failed, with no report" count={data.total} fold={false}>
      <ul className="fr-links">
        {data.failures.map((x, i) => (
          <li key={i} className="cluster flex-nowrap items-baseline justify-between gap-3">
            <div className="fr-ref">
              {[x.position.id !== rootId && shortPath(x.position), x.failure_mode || "Failure mode not said"].filter(Boolean).join(" · ")}
              <div className="text-muted sm">{[fmtDate(x.on), x.item && (x.serial ? `${x.item}, serial ${x.serial}` : x.item), x.how, x.by && `recorded by ${x.by}`].filter(Boolean).join(" · ")}</div>
            </div>
            {onReport && <button type="button" className="link quiet sm" onClick={() => onReport(x)}>Report it…</button>}
          </li>
        ))}
      </ul>
      {left > 0 && <p className="text-muted sm m-0">And {formatCount(left)} earlier.</p>}
    </Panel.Section>
  );
}

export default function FailureReportsPanel({ row, display, today, version, reports, onMenu = null, onSelect = null }) {
  const scope = scopeOf(row);
  const scopeKey = scope ? `${row.type}:${row.key}` : "";
  const design = isDesignRow(row);
  const defaults = design ? DESIGN_FILTERS : DEFAULT_FILTERS;
  // ?status=<chip> (urlAsks.js): the reports a link asks for, e.g. all of them.
  const askedStatus = useRef(choiceAsk("status", STATUS_CHIPS.map((c) => c.id)));
  const [filters, setFilters] = useState(() => (askedStatus.current ? { ...defaults, status: askedStatus.current } : defaults));
  const [q, setQ] = useState("");
  // On a phone the search, the pick-lists and the dates took the screen above a single report: a button opens them.
  const phone = usePhone();
  const [showFilters, setShowFilters] = useState(false);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [more, setMore] = useState(false);
  const [picking, setPicking] = useState(false);
  // A design: the items built from the product (where a report can be filed), null while read.
  const [built, setBuilt] = useState(null);
  const [builtError, setBuiltError] = useState(null);
  // The failure modes seen in this scope's reports, for the filter.
  const [modes, setModes] = useState(new Map());
  const seq = useRef(0);
  // Reports (the list), Ranking (FRACAS: the failures below, ranked) or Downtime (when it was stopped), on a
  // position's row.
  const navigate = useNavigate();
  const location = useLocation();
  const [view, setView] = useState(() => viewAsked(typeof window !== "undefined" ? window.location.search : ""));
  const [partLabel, setPartLabel] = useState("");
  const canRank = row?.type === "pos";

  // The search box waits for typing to settle; the rest filters at once.
  useEffect(() => {
    const t = setTimeout(() => setFilters((f) => (f.q === q ? f : { ...f, q })), 250);
    return () => clearTimeout(t);
  }, [q]);
  // Another row: back to the usual filters, its list read afresh (the last
  // row's isn't shown meanwhile).
  useEffect(() => {
    // The first row's filters are the ones its address asked for (?status=), once.
    if (askedStatus.current) askedStatus.current = null;
    else setFilters((f) => (f === defaults ? f : defaults));
    setQ("");
    setModes(new Map());
    setData(null);
    setPartLabel("");
  }, [scopeKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setBuilt(null);
    setBuiltError(null);
    if (!design || row?.type !== "pos") return undefined;
    let live = true;
    getDesignRollup(row.key)
      .then((d) => live && setBuilt(builtItemChoices(d.items)))
      .catch((e) => live && setBuiltError(e.message));
    return () => { live = false; };
  }, [scopeKey, design, version]); // eslint-disable-line react-hooks/exhaustive-deps

  const fetchList = useCallback((offset = 0) => {
    if (!scope) return;
    const n = ++seq.current;
    if (offset) setMore(true);
    else setLoading(true);
    setError(null);
    listFailureReports(queryParams(filters, scope, { limit: PAGE, offset }))
      .then((d) => {
        if (n !== seq.current) return;
        setData((old) => (offset && old ? { ...d, reports: [...old.reports, ...(d.reports || [])] } : d));
        setModes((m) => {
          const next = new Map(m);
          for (const r of d.reports || []) if (r.failure_mode?.id) next.set(r.failure_mode.id, r.failure_mode.text);
          return next;
        });
      })
      .catch((e) => n === seq.current && setError(e.message))
      .finally(() => {
        if (n !== seq.current) return;
        setLoading(false);
        setMore(false);
      });
  }, [filters, scope?.position_id, scope?.location_id, scope?.item_id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { fetchList(0); }, [fetchList, version]);
  // Back from a report: the list again, with what was changed in it.
  const wasOpen = useRef(reports.id);
  useEffect(() => {
    if (wasOpen.current && !reports.id) fetchList(0);
    wasOpen.current = reports.id;
  }, [reports.id]); // eslint-disable-line react-hooks/exhaustive-deps
  // Between the same dates as the list.
  const [unreported, setUnreported] = useState(null);
  const around = !design && row?.type === "pos" ? row.key : null;
  useEffect(() => {
    setUnreported(null);
    if (!around) return undefined;
    let live = true;
    listUnreportedFailures(around, { since: filters.since, until: filters.until })
      .then((d) => live && setUnreported(d)).catch((e) => live && setUnreported({ error: e.message }));
    return () => { live = false; };
  }, [around, filters.since, filters.until, version]);

  const set = (k, v) => setFilters((f) => ({ ...f, [k]: v }));
  // Which is shown is in the address, as a link asks for it (urlAsks.js), so Back comes to it.
  const showView = (v) => {
    setView(v);
    const q = new URLSearchParams(window.location.search);
    if (v !== "ranking") for (const k of ["fview", "group", "rank", "window", "since", "until"]) q.delete(k);
    if (v !== "reports") q.set("fview", v);
    navigate({ pathname: location.pathname, search: `?${q}`, hash: location.hash }, { replace: true, state: location.state });
  };
  // Every report the filters leave, not just the page shown, then the failures nobody reported.
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const saveList = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const all = [];
      for (;;) {
        const d = await listFailureReports(queryParams(filters, scope, { limit: 500, offset: all.length }));
        all.push(...d.reports);
        if (!d.reports.length || all.length >= d.total) break;
      }
      // A failure with no report has no stage, words or consequence to match.
      const every = filters.status === "all" && !filters.consequence && !filters.failure_mode_id && !filters.part_id && !filters.q.trim();
      const alone = every ? unreported?.failures : [];
      downloadCsv(reportsCsv(all, alone, today), csvFileName(row.ref?.name || "Failures", ["failure reports", filters.since && `from ${filters.since}`, filters.until && `to ${filters.until}`].filter(Boolean).join(" ")), sheetCsv);
    } catch (e) {
      setSaveError(e.message);
    } finally {
      setSaving(false);
    }
  };
  const positions = useMemo(() => positionsInScope(display, row), [display, row]);
  const fileOn = (choice) => reports.onNew(choice.id, builtItemPlace(choice));
  const addHere = () => {
    if (reports.viewOnly) return;
    if (design) {
      // Even with one item built: which position on it comes next.
      if (built?.length) setPicking(true);
    } else if (row.type === "pos") reports.onNew(row.key, row.ref.name);
    else setPicking(true);
  };
  const canAdd = !reports.viewOnly && (design ? !!built?.length : row.type === "pos" || positions.length > 0);
  const addTitle = reports.viewOnly || (design
    ? (built && !built.length ? "No items have been built from this product yet." : undefined)
    : row.type !== "pos" && !positions.length
      ? (row.type === "item" ? "This item isn't fitted to a position; a report sits at a position." : "No positions here to report a failure at.") : undefined);
  usePanelMenu(onMenu, [{ id: "report-new", label: "New failure report…", onSelect: addHere, disabled: !canAdd, title: addTitle }]);

  const openReports = (filter, name) => {
    if (filter.failure_mode_id) setModes((m) => new Map(m).set(filter.failure_mode_id, name));
    setPartLabel(filter.part_id ? name : "");
    setFilters({ ...defaults, ...filter });
    setView("reports");
  };
  const switcher = canRank && (
    <SegmentedControl options={design ? VIEWS.filter((v) => v.value !== "downtime") : VIEWS} value={view} onChange={showView} label="Failure reports or ranking" size="sm" />
  );

  if (reports.id) {
    return (
      <FailureReportDetail id={reports.id} today={today} viewOnly={reports.viewOnly}
                           onBack={() => reports.open(null)} onStatusChanged={reports.onChanged} />
    );
  }

  const counts = data?.counts || {};
  const total = ALL_STATUSES.reduce((t, k) => t + (counts[k] || 0), 0);
  const chipCount = (id) => (id === "all" ? total : id === "open" ? counts.open || 0 : counts[id] || 0);
  const narrowed = filtering(filters, defaults);
  const list = data?.reports || [];
  // Nothing here at all (and nothing narrowing it): the stage chips, search
  // and filters would only be a row of zeros, so they wait for a first report.
  const none = !!data && !error && total === 0 && !list.length && !narrowed;

  let body;
  if (error) {
    body = <LoadFailed error={error} what="Couldn't load the failure reports." onRetry={() => fetchList(0)} />;
  } else if (!data && loading) {
    body = <Loading />;
  } else if (!list.length && !narrowed && design) {
    body = (
      <EmptyState card={false} body="No failure reports on the items built from this product here yet." />
    );
  } else if (!list.length && !narrowed && total > 0) {
    body = (
      <EmptyState inline>None open.{" "}
        <button type="button" className="link" onClick={() => setFilters({ ...defaults, status: "all" })}>
          {total === 1 ? "Show the 1 report" : `Show all ${formatCount(total)}`}
        </button>
      </EmptyState>
    );
  } else if (!list.length && !narrowed) {
    body = (
      <EmptyState card={false} help={HELP} guideLabel="How failure reports work"
                  body={`No failure reports here yet.${canAdd
                    ? " File one (above) when something here fails, is found failed or needs looking at."
                    : ` To add one, ${touch() ? "tap ⋯ on a position in the tree" : "right-click a position in the tree"} and choose New failure report….`}`} />
    );
  } else if (!list.length) {
    body = (
      <EmptyState inline>Nothing matches these filters.{" "}
        <button type="button" className="link" onClick={() => { setFilters(defaults); setQ(""); }}>{design ? "Show every report" : "Show open reports"}</button>
      </EmptyState>
    );
  } else {
    body = (
      <>
        <ul className="fr-list" aria-label="Failure reports" aria-busy={loading || undefined}>
          {list.map((r) => <Row key={r.id} r={r} scopeKind={row.type} today={today} onOpen={reports.open} />)}
        </ul>
        {data.total > list.length && (
          <p className="fr-more">
            <button type="button" className="secondary sm" disabled={more} onClick={() => fetchList(list.length)}>
              {more ? "Loading…" : `Show more (${formatCount(data.total - list.length)} left)`}
            </button>
          </p>
        )}
      </>
    );
  }

  if (canRank && view === "ranking") {
    return (
      <div className="fr-panel stack">
        <div className="cluster justify-between">{switcher}</div>
        <FailureRanking positionId={row.key} version={version} onOpenReports={openReports} onSelect={onSelect}
                        onAdd={canAdd ? addHere : null} />
      </div>
    );
  }

  if (canRank && !design && view === "downtime") {
    return (
      <div className="fr-panel stack">
        <div className="cluster justify-between">{switcher}</div>
        <DowntimePanel row={row} today={today} version={version} viewOnly={reports.viewOnly} onSelect={onSelect} />
      </div>
    );
  }

  // A design with nothing built from it: one line, and how to build an item.
  if (design && built && !built.length && !error && (!data || total === 0)) {
    return (
      <div className="fr-panel stack">
        <EmptyState card={false} help={BUILD_HELP} guideLabel="How to build an item"
                    body="No items have been built from this product yet, so there are no failure reports to show or file." />
      </div>
    );
  }
  // A design: "New failure report" (once the items built are read).
  let designAdd = null;
  if (design && !reports.viewOnly) {
    designAdd = builtError
      ? <InlineError>Couldn't read the items built from this product: {builtError}</InlineError>
      : <button type="button" className="secondary sm" onClick={addHere} disabled={!built?.length}>New failure report</button>;
  } else if (!design && !reports.viewOnly && canAdd) {
    // The same button on a position, a place or an item (a place or an item: which position, first).
    designAdd = <button type="button" className="secondary sm" onClick={addHere}>New failure report</button>;
  }

  return (
    <div className="fr-panel stack">
      <div className="cluster justify-between">
        {switcher || <span />}
        <div className="actions">
          {!none && list.length > 0 && <Button variant="secondary" size="sm" disabled={saving} onClick={saveList}>{saving ? "Saving…" : "Export CSV"}</Button>}
          {designAdd}
        </div>
      </div>
      <p className="fr-counts text-muted sm">{data ? [countsSentence(counts, data.scope, { kind: row.type, notFailures: data.not_failures, undecided: data.undecided }), closingText(data.closing), unreportedText(unreported?.total)].filter(Boolean).join(" · ") : " "}</p>
      {!none && (
      <div className="stack">
        <div className="cluster justify-between">
          <div className="fr-chips cluster items-stretch gap-1-5" role="group" aria-label="Stage">
            {/* A stage nothing is at isn't offered: nine chips, most of them 0, hid the ones that matter. */}
            {STATUS_CHIPS.filter((c) => ["open", "all", filters.status].includes(c.id) || !data || chipCount(c.id) > 0).map((c) => {
              const on = filters.status === c.id;
              return (
                <button key={c.id} type="button" className={`chip ${on ? "chip-accent" : "chip-neutral"}`} aria-pressed={on}
                        onClick={() => set("status", c.id)}>
                  {c.label}{data ? <span className="fr-chip-n">{chipCount(c.id)}</span> : null}
                </button>
              );
            })}
          </div>
          {phone && (
            <Button variant="secondary" size="sm" aria-expanded={showFilters} onClick={() => setShowFilters(!showFilters)}>
              Search and filter{filtersOn(filters, q, defaults) ? ` (${filtersOn(filters, q, defaults)} on)` : ""}
            </Button>
          )}
        </div>
        {(!phone || showFilters) && (
          <div className="fr-controls cluster gap-1-5">
            <ListSearch value={q} onChange={setQ} placeholder="Search reports" label="Search failure reports" className="fr-search" />
            <Select value={filters.consequence} aria-label="Consequence" onChange={(e) => set("consequence", e.target.value)}>
              <option value="">Any consequence</option>
              {CONSEQUENCES.filter((c) => c.id).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
            </Select>
            <Select value={filters.failure_mode_id} aria-label="Failure mode" onChange={(e) => set("failure_mode_id", e.target.value)}>
              <option value="">Any failure mode</option>
              {[...modes.entries()].sort((a, b) => a[1].localeCompare(b[1])).map(([id, text]) => <option key={id} value={id}>{text}</option>)}
            </Select>
            <Select value={filters.sort} aria-label="Order" onChange={(e) => set("sort", e.target.value)}>
              {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </Select>
            <span className="fr-dates cluster gap-1-5">
              <label className="fr-date"><span>Since</span><DateInput value={filters.since} max={filters.until || undefined} onChange={(e) => set("since", e.target.value)} /></label>
              <label className="fr-date"><span>Until</span><DateInput value={filters.until} min={filters.since || undefined} onChange={(e) => set("until", e.target.value)} /></label>
            </span>
            {filters.part_id && (
              <button type="button" className="chip chip-accent" aria-label={`Part ${partLabel}: clear`}
                      onClick={() => { set("part_id", ""); setPartLabel(""); }}>Part: {partLabel || "chosen"} ✕</button>
            )}
          </div>
        )}
        {saveError && <InlineError error={saveError} />}
      </div>
      )}
      {body}
      {!error && <Unreported data={unreported} rootId={row.key} onReport={reports.viewOnly ? null : (x) => reports.onNew(x.position.id, positionPath(x.position), x)} />}
      {picking && design && (
        <PickItemModal items={built || []} onClose={() => setPicking(false)}
                       onPick={(it) => { setPicking(false); fileOn(it); }} />
      )}
      {picking && !design && (
        <PickPositionModal positions={positions} onClose={() => setPicking(false)}
                           onPick={(p) => { setPicking(false); reports.onNew(p.id, p.name); }} />
      )}
    </div>
  );
}
