import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import Chip from "./ui/Chip.jsx";
import WhereItLives from "./ui/WhereItLives.jsx";
import Section, { AddRow } from "./ui/Section.jsx";
import ClampLines from "./ui/ClampLines.jsx";
import { fmtDate, fmtDated } from "./MaintenanceParts.jsx";
import { RowIcon } from "./TreePane.jsx";
import { FailedLine, OpenReports } from "./ReportedFailure.jsx";
import { TreeFullLine, useCapReached } from "./StorageCap.jsx";
import OperatingContextCard from "./OperatingContextCard.jsx";
import ForecastLinks from "./ForecastLinks.jsx";
import { byName, insideWords, positionClassesIn, summaryStatus } from "../assetTree.js";
import { safeHref } from "../maintenanceFields.js";
import { positionClassPath } from "../redirects.js";
import { dueBasisText, taskDueText } from "../taskTrigger.js";
import { annualLsa, annualText, nextVisit } from "../lsaTab.js";
import { explorerHere } from "../products.js";
import { explorerCmms, tabPlace, tabsFor } from "../explorerTabs.js";
import { rollupChips } from "../summaryRollup.js";
import { getMaintenanceLocation, getOperatingPlan, getPositionCondition, getRollup, listMeasurementPoints, listPositionModels } from "../api.js";
import { headline, inUseWords } from "../explorerModels.js";
import { builtAsTitle, carriedAsTitle, classLabel, isDesignClass } from "../positionClass.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { bookedRuns, dutyWords, hoursWords, onlyByUse } from "../operatingPlan.js";
import { meterDutyText } from "../explorerOperations.js";
import Loading from "./ui/Loading.jsx";
import { formatCount, formatDecimals } from "../format.js";
import { Select } from "./ui/Controls.jsx";
import FittedChange, { fittedActions } from "./FittedChange.jsx";
import { onFitting, takeFitting } from "../fittingRequest.js";
import ClassCosts from "./ClassCosts.jsx";
import { pastFitments } from "../fittedHistory.js";
import { AddSeveral, FitEveryEmpty } from "./BulkSetup.jsx";
import AddCounter from "./AddCounter.jsx";
import CounterReadings from "./CounterReadings.jsx";
import { unlinkModel } from "./ModelTable.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { offersFitAll } from "../bulkSetup.js";
import { likeParts, likePartsText } from "../likeParts.js";
import { ageText, countedFrom } from "../ageNow.js";
import EmptyState from "./ui/EmptyState.jsx";
import Reason from "./ui/Reason.jsx";

// The Explorer's Summary tab (#UI, the RCM details panel's patterns): one
// column, a readable width at most. Status chips and the description first,
// then sections 16 px apart: Facts (a label/value card), Work (rows with
// chips), Operating context (edited in place), Directly inside (rows, sorted
// as you choose, ending in "+ New position inside"), Measurements and
// Documents when there are any, then a footer with the row's own changes
// (Delete… in red). Everything links on: an item, a work order, a row inside.
//
// A product's design (`design`) has no maintenance done to it: no status
// chips, nothing fitted or located, no work, measurements or due dates, only
// its class, where it's placed in the product's layout, operating context,
// what's inside, its documents and the positions built from it ("Built as …",
// links only: fleet views stay on Assets); a design location (the layout's rows)
// says what it is, what's placed there and the copies built items carry. A
// position built from a product shows its design position as its class, and a
// location a built item carries its design location (positionClass.js). A product's
// own row passes its facts (`facts`) and its sections (`children`: the items
// built, their failure reports, its analyses) in their place.

const OPEN = new Set(["open", "planned", "in_progress", "waiting"]);
const STATUS = { open: "Open", planned: "Planned", in_progress: "In progress", waiting: "Waiting" };
const n = (k, one, many = `${one}s`) => `${formatCount(k)} ${k === 1 ? one : many}`;
const quiet = (text) => <span className="text-muted sm">{text}</span>;

// A position's risk now, the numbers its Condition monitoring tab shows (without the
// curves): undefined while it's read, null when it couldn't be, else the read.
function useRiskNow(positionId, version) {
  const [state, setState] = useState({ key: null, read: undefined });
  useEffect(() => {
    if (!positionId) return undefined;
    let live = true;
    // A read that fails is tried once more (one right after a fit can), then, before saying it
    // couldn't be read, whether there's any model to read a risk from (#1013): a position with none
    // says to add one rather than sounding broken.
    const read = () => getPositionCondition(positionId, { curves: false });
    read()
      .catch(() => new Promise((ok) => setTimeout(ok, 1500)).then(read))
      .then((d) => live && setState({ key: positionId, read: d }), () => listPositionModels([positionId])
        .then((d) => ((d.links || []).some((l) => l.position_id === positionId) ? null : { no_model: true }), () => null)
        .then((x) => live && setState({ key: positionId, read: x })));
    return () => { live = false; };
  }, [positionId, version]);
  return state.key === positionId ? state.read : undefined;
}

const TONE = { open: "accent", risk: "warning", unscheduled: "warning" };
// Where a word's chip goes: the tab that explains it (and is where it's dealt with).
const TAB = { risk: "condition", unscheduled: "measurements" };

// The status badge: what's overdue, open, past an alarm, can't be scheduled
// and at risk now (summaryStatus). The green "nothing…" only once every part
// has answered and none applies.
function StatusChips({ r, position, version }) {
  const { pathname, search } = useLocation();
  const asked = r.type === "pos";
  const risk = useRiskNow(asked ? r.key : null, version);
  const tasks = position?.data ? [...(position.data.tasks || []), ...(position.data.item_tasks || [])] : null;
  const { words, clear, failed } = summaryStatus(r, { risk, riskAsked: asked, tasks });
  // Work management off (workManagement.js): nothing is overdue or open, so only alarms are said.
  const workManagement = useWorkManagementOn();
  const chip = (w, i) => {
    const tone = TONE[w.kind] || "danger";
    const text = tone === "warning" ? `! ${w.text}` : w.text;
    const tab = !w.inside && TAB[w.kind];
    if (!tab) return <Chip key={i} tone={tone}>{text}</Chip>;
    return (
      <Link key={i} className="td-status-go" to={explorerHere(pathname, search, { sel: r.key, tab })}
            title={w.kind === "risk" ? `Its risk now, on ${tabPlace("condition")}` : `Its counters and readings, on ${tabPlace("measurements")}`}>
        <Chip tone={tone}>{text}</Chip>
      </Link>
    );
  };
  return (
    <div className="chip-row td-status">
      {words.map(chip)}
      {clear && <Chip tone="success">{workManagement ? "✓ Nothing overdue, no open work and no alarms" : "✓ No alarms"}{r.kids.length ? ", here or inside" : ""}</Chip>}
      {!words.length && failed && <Chip>Its risk now couldn't be read: open {tabPlace("condition")} to try again</Chip>}
      {risk?.no_model && <Chip>Add a life model to see its risk</Chip>}
    </div>
  );
}

// The counts here and below (GET /rollup), read once for the row: the Here and below chips and the
// Measurements list (the points below it, each with where it lives) both use them. `version`: counted again
// when the tree is read again (five parts added under it); the last counts stand until then.
function useRollup(r, on = true, version = null) {
  const { search } = useLocation();
  const root = new URLSearchParams(search).get("root");
  const wanted = on && (r.type === "pos" || r.type === "loc");
  const [state, setState] = useState({ key: null, data: null, error: null });
  const key = `${r.key}:${root || ""}`;
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    getRollup(r.key, root).then((d) => live && setState({ key, data: d, error: null }),
      (e) => live && setState({ key, data: null, error: e.message }));
    return () => { live = false; };
  }, [key, wanted, version]); // eslint-disable-line react-hooks/exhaustive-deps
  return wanted && state.key === key ? state : null;
}

// Everything here and below (summaryRollup.js), each a chip that opens the tab listing them.
function Rollup({ r, design, state }) {
  const { pathname, search } = useLocation();
  if (!state) return null;
  if (state.error) return <p className="text-muted sm m-0">The counts below this row didn't load: {state.error} Choose it again to retry.</p>;
  const chips = rollupChips(state.data, { design: design || state.data?.design });
  if (!chips.length) return null;
  const has = new Set(tabsFor(r).map((t) => t.id));
  return (
    <Section title="Here and below" tip="Counted at every level below this row, inside the asset open. Pick one to see the list.">
      <div className="chip-row td-rollup">
        {chips.map((c) => (c.tab && has.has(c.tab) ? (
          <Link key={c.id} className="td-status-go" to={explorerHere(pathname, search, { sel: r.key, tab: c.tab })}
                title={`${c.title}. Open ${tabPlace(c.tab)}`}>
            <Chip>{c.text}</Chip>
          </Link>
        ) : <span key={c.id} title={c.title}><Chip>{c.text}</Chip></span>))}
      </div>
    </Section>
  );
}

function Facts({ r, display, fittedFrom, fitments = null, lives = null, reports = null, design = false, onFitting: openFitting = null, fitting = null }) {
  const p = r.ref;
  const rows = [];
  // The item fitted now, when a failure report says it has failed (it stays fitted until it's replaced).
  const failure = (lives || []).find((x) => !x.to && x.report);
  if (r.type === "pos" && design) {
    // A design position is itself the class of every position built from it
    // ("Built as …" below), so its own free-text class isn't shown.
    // Where it sits in the product's layout (its design locations), set here or from what it's inside.
    rows.push(["Placed at", p.location ? (
      <>{p.location.name}{p.location.inherited && <span className="text-muted xs td-sub">From what it's inside</span>}</>
    ) : quiet("Not placed in the layout")]);
  }
  if (r.type === "loc" && design) {
    rows.push(["What", "Part of the product's physical layout: where its positions sit. Items built from it carry a copy."]);
  }
  if (r.type === "pos" && !design) {
    // Built from a product's design: its design position is its class (by product and path).
    rows.push(["Position class", isDesignClass(p) ? (
      <>{classLabel(p)}<span className="text-muted xs td-sub">
        {/* The class typed on the design is only its text: like positions go by the design's own place, so it's said beside it. */}
        From its product&apos;s design{p.position_class?.trim() ? `, where its class reads ${p.position_class.trim()}` : ""}</span></>
    ) : p.position_class && !explorerCmms() ? p.position_class : p.position_class ? (
      <Link to={positionClassPath(p.position_class)} title="Its class: the class's forecast, spares and how many to hold">{p.position_class}</Link>
    ) : quiet("None")]);
    rows.push(["Fitted", p.item ? (
      <>
        <Link to={`/asset-register/items/${p.item.id}`}>{p.item.name}</Link>
        {(p.item.serial || fittedFrom?.from) && (
          <span className="text-muted xs td-sub">
            {[p.item.serial && `Serial ${p.item.serial}`,
              fittedFrom?.from && `fitted since ${fmtDated(fittedFrom.from, fittedFrom.from_precision)}`,
              fittedFrom?.recorded_by && `recorded by ${fittedFrom.recorded_by}`].filter(Boolean).join(" · ")}
          </span>
        )}
        {failure && <span className="td-sub maint-overdue"><FailedLine row={failure} positionId={r.key} capital /></span>}
      </>
    ) : quiet(p.position_class ? "Nothing fitted (an empty slot)" : "Nothing fitted")]);
    if (reports?.open_failure_reports?.length) {
      const open = reports.failure_reports.open;
      rows.push([open === 1 ? "Open failure report" : "Open failure reports",
        <OpenReports reports={reports.open_failure_reports} open={open} positionId={r.key} />]);
    }
    // What was here before (a replacement's swap: the part that came out, and how it ended).
    const before = pastFitments(fitments);
    if (before.rows.length) {
      rows.push([before.rows.length === 1 && !before.more ? "Before it" : "Before", (
        <ul className="td-before">
          {before.rows.map((f) => (
            <li key={f.id}>
              {f.item_id ? <Link to={`/asset-register/items/${f.item_id}`}>{f.item}</Link> : f.item}
              <span className="text-muted xs td-sub">
                {[f.serial && `Serial ${f.serial}`, `${fmtDated(f.from, f.from_precision)} to ${fmtDated(f.to, f.to_precision)}`, f.ended].filter(Boolean).join(" · ")}
              </span>
            </li>
          ))}
          {before.more > 0 && <li className="text-muted sm">and {formatCount(before.more)} earlier (History tab)</li>}
        </ul>
      )]);
    }
    // Replace… and Remove… (or Fit an item…), each opening its form under Facts (#989).
    if (openFitting && fitting?.length) {
      rows.push(["", (
        <span className="cluster items-stretch">
          {fitting.map((a) => (
            <button key={a.kind} type="button" className="secondary sm" disabled={!!a.why} onClick={() => openFitting(a.kind)}>{a.label}</button>
          ))}
          {fitting.some((a) => a.why) && <Reason under>{fitting.find((a) => a.why).why}</Reason>}
        </span>
      )]);
    }
    if (p.carried_by) {
      rows.push(["Carried by", <><Link to={`/asset-register/items/${p.carried_by.id}`}>{p.carried_by.name}</Link><span className="text-muted xs td-sub">It moves with the item</span></>]);
    }
    rows.push(["Location", p.location ? (
      <><Link to={`/asset-register/locations/${p.location.id}`}>{p.location.name}</Link>
        {p.location.inherited && <span className="text-muted xs td-sub">From what it's inside</span>}</>
    ) : quiet("Not at a location yet")]);
  }
  if (r.type === "item") {
    const atRow = p.location_id && display.rows.get(p.location_id);
    const at = p.place || (atRow && { id: atRow.key, name: atRow.ref.name });
    rows.push(["Serial", p.serial || quiet("None")]);
    if (p.item_class) rows.push(["Item class", p.item_class.name]);
    const make = [p.manufacturer, p.model].filter(Boolean).join(" ");
    if (make) rows.push(["Make and model", make]);
    if (p.fitted_to) {
      rows.push(["Fitted to", <Link to={`/asset-register/positions/${p.fitted_to.id}`}>{p.fitted_to.name}</Link>]);
      if (at) rows.push(["Location", <><Link to={`/asset-register/locations/${at.id}`}>{at.name}</Link><span className="text-muted xs td-sub">Where its position is</span></>]);
    } else {
      rows.push(["Where", at ? <>Placed at <Link to={`/asset-register/locations/${at.id}`}>{at.name}</Link></>
        : quiet("Not fitted and not placed anywhere")]);
    }
  }
  // Marked as never failing (the Models tab): no life model is wanted.
  if (r.type === "pos" && p.never_fails) rows.push(["Life", "Doesn't fail (always works)"]);
  if (r.type === "group" && p.note) rows.push(["What", p.note]);
  const own = r.type === "group" ? positionClassesIn(r, display.rows) : [];
  if (own.length) {
    rows.push(["Position classes", (
      <ul className="td-before">
        {own.slice(0, 6).map((c) => (
          <li key={c.name}><Link to={positionClassPath(c.name)}>{c.name}</Link> <span className="text-muted sm">{formatCount(c.n)} here</span></li>
        ))}
        {own.length > 6 && <li className="text-muted sm">and {formatCount(own.length - 6)} more</li>}
      </ul>
    )]);
  }
  if (r.kids.length) rows.push(["Inside", insideWords(r) || quiet("No positions")]);
  if (!rows.length) return null;
  return (
    <Section title="Facts">
      <dl className="td-kv">
        {rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </Section>
  );
}

// A design position on its product's page: the positions built from it (its class's
// members), each a link to it on its item. Fleet views of them stay on Assets.
function BuiltAs({ state }) {
  const built = state.data?.built_as;
  if (!built) return null;
  return (
    <Section title={builtAsTitle(built.length)} count={null}
             tip="Every position built from this one is of its class: fleet views group them on Assets.">
      {built.length === 0 ? <p className="text-muted sm m-0">Build an item from the product and its copy of this position shows here.</p> : (
        <ul className="td-rows">
          {built.map((b) => (
            <Row key={b.id} title={<Link to={`/asset-register/positions/${b.id}`}>{b.serial ? `Serial ${b.serial}` : b.name}</Link>}
                 meta={b.path} />
          ))}
        </ul>
      )}
    </Section>
  );
}

// A location's class, read from the location: on a design location, the copies the
// built units carry ("Carried as 2 locations", each a link); on a carried location,
// the design location it was copied from.
function LocationClass({ r, design }) {
  const [state, setState] = useState({ key: null, data: null });
  const wanted = r.type === "loc" && (design || !!r.ref.carried_by);
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    getMaintenanceLocation(r.key).then((d) => live && setState({ key: r.key, data: d }), () => live && setState({ key: r.key, data: null }));
    return () => { live = false; };
  }, [r.key, wanted]);
  const data = wanted && state.key === r.key ? state.data : null;
  if (!data) return null;
  if (design && data.carried_as) {
    const rows = data.carried_as;
    return (
      <Section title={carriedAsTitle(rows.length)}>
        {rows.length === 0 ? <p className="text-muted sm m-0">Build an item from the product and its copy of this location shows here.</p> : (
          <ul className="td-rows">
            {rows.map((c) => (
              <Row key={c.id} title={<Link to={`/asset-register/locations/${c.id}`}>{c.serial ? `Serial ${c.serial}` : c.unit.name}</Link>}
                   meta={[c.unit.name, n(c.positions, "position"), c.items ? n(c.items, "item") : null].filter(Boolean).join(" · ")} />
            ))}
          </ul>
        )}
      </Section>
    );
  }
  if (!design && data.location_class) {
    return (
      <Section title="Location class">
        <ul className="td-rows">
          <Row title={data.location_class.label} meta="From its product's design: the same place on every item built from it" />
        </ul>
      </Section>
    );
  }
  return null;
}

// A row of a list: an icon or nothing, the title, a meta line, chips at the right.
// `act`: one small button at the row's end ({label, ariaLabel, onClick, expanded}); `after`: what it
// opened, under the row.
function Row({ lead = null, title, meta, chips, onClick, className = "", act = null, after = null }) {
  return (
    <li className={"td-row" + (onClick ? " is-go" : "") + (after ? " has-after" : "") + (className ? ` ${className}` : "")} onClick={onClick}>
      {lead}
      <span className="td-row-main">
        <span className="td-row-title">{title}</span>
        {meta && <span className="td-row-meta text-muted xs">{meta}</span>}
      </span>
      {chips && <span className="chip-row td-row-chips">{chips}</span>}
      {act && (
        <button type="button" className="secondary sm td-row-act" aria-label={act.ariaLabel} aria-expanded={act.expanded}
                onClick={(e) => { e.stopPropagation(); act.onClick(); }}>
          {act.label}
        </button>
      )}
      {after && <div className="td-row-after">{after}</div>}
    </li>
  );
}

const SHOWN_TASKS = 8;

// "Log an event…" (the row's action, when it has one) sits at the foot of Work:
// tasks waiting for an event are raised from here.
// A task's line in a hypothetical plan (work management off): its next planned date and
// when it was last done, if set; never "due" or "overdue".
function planText(t, fmt, note = null) {
  const last = t.last_done ? ` · last done ${fmt(t.last_done)}` : "";
  if (t.next_due) return `Next planned ${fmt(t.next_due)}${last}`;
  if (t.on_event) return `On an event${t.trigger?.text ? `: ${t.trigger.text}` : ""}`;
  return note || "No planned date";
}

function Work({ r, state, today, fullPage, logEvent = null }) {
  // Work management off (workManagement.js): the maintenance plan, hypothetical: its tasks
  // and their next planned dates, no open work orders, nothing overdue.
  const workOrders = useWorkManagementOn();
  // The LSA links stay in the tree on show (one asset open on its own stays so).
  const { pathname, search } = useLocation();
  const { data, error } = state;
  let body;
  let count = null;
  if (error) body = <p className="field-error" role="alert">Couldn't load its work: {error} Try again in a moment.</p>;
  else if (!data) body = <Loading inline as="p" />;
  else {
    const tasks = [...(data.tasks || []), ...(data.item_tasks || []).map((t) => ({ ...t, onItem: true }))]
      .sort((a, b) => (b.overdue - a.overdue) || (a.next_due || "9999").localeCompare(b.next_due || "9999"));
    const wos = (workOrders ? data.work_orders || [] : []).filter((w) => OPEN.has(w.status))
      .sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999"));
    count = tasks.length + wos.length;
    // In a work package: the next visit that does any of its tasks.
    const visit = nextVisit(data.tasks || []);
    // Its tasks' LSA over a year (hours × 365.25 ÷ interval; event and by-use tasks left out, and said).
    const annual = annualText(annualLsa(tasks));
    if (!count) {
      body = <p className="text-muted sm m-0">{workOrders ? "No tasks or open work on this position itself." : "No planned tasks on this position itself."}{r.kids.length ? " What's inside it has its own: see Directly inside." : ""}</p>;
    } else {
      body = (
        <>
          {wos.length > 0 && (
            <Section className="td-group" headingLevel={4} title="Open work orders">
              <ul className="td-rows">
                {wos.map((w) => {
                  const late = w.due && today && w.due < today;
                  return (
                    <Row key={w.id}
                         title={<Link to={`/maintenance/work-orders/${w.id}`}>#{w.number} {w.title}</Link>}
                         meta={w.due ? `Due ${fmtDate(w.due)}` : "No due date"}
                         chips={<>
                           {late && <Chip tone="danger">Overdue</Chip>}
                           <Chip tone={w.status === "in_progress" ? "accent" : "neutral"}>{STATUS[w.status] || w.status}</Chip>
                         </>} />
                  );
                })}
              </ul>
            </Section>
          )}
          {visit && (
            <p className="text-muted sm td-next-visit m-0">
              {workOrders ? "Next visit" : "Next planned visit"}: <Link to={explorerHere(pathname, search, { sel: r.key, tab: "maintenance", mpkg: visit.id })}>{visit.name}</Link> on {fmtDate(visit.on)}
            </p>
          )}
          {annual && (
            <p className="text-muted sm td-annual m-0" title="Each task's labour hours × 365.25 ÷ its interval in days, added up. Tasks raised by an event or counted by use have no yearly count.">
              <Link to={explorerHere(pathname, search, { sel: r.key, tab: "maintenance" })}>{annual}</Link>
            </p>
          )}
          {tasks.length > 0 && (
            <Section className="td-group" headingLevel={4} title="Tasks">
              <ul className="td-rows">
                {tasks.slice(0, SHOWN_TASKS).map((t) => {
                  const note = (t.limits || []).map((l) => l.note).find(Boolean);
                  return (
                    <Row key={`${t.onItem ? "i" : "p"}${t.id}`} title={t.name}
                         meta={[workOrders ? taskDueText(t, fmtDate, note) : planText(t, fmtDate, note), dueBasisText(t)].filter(Boolean).join(" · ")}
                         chips={((t.overdue && workOrders) || t.onItem || t.on_event) ? <>
                           {t.overdue && workOrders && <Chip tone="danger">Overdue</Chip>}
                           {t.on_event && <Chip>On event</Chip>}
                           {t.onItem && <Chip>On the item</Chip>}
                         </> : null} />
                  );
                })}
              </ul>
              {tasks.length > SHOWN_TASKS && fullPage && (
                <Link className="td-more" to={fullPage}>{n(tasks.length - SHOWN_TASKS, "more task")} on its page</Link>
              )}
            </Section>
          )}
        </>
      );
    }
  }
  return (
    <Section title={workOrders ? "Work" : "Maintenance plan"} count={count || null}>
      {body}
      {logEvent && (
        <button type="button" className="link quiet td-more" disabled={logEvent.disabled}
                onClick={logEvent.onSelect}>
          {logEvent.label}
        </button>
      )}
      {logEvent?.disabled && (
        <Reason under>{logEvent.reason}</Reason>
      )}
    </Section>
  );
}


// What's directly inside, as rows: the counts (overdue, open work, alarms)
// take in everything inside each row. Sorted as the tree has them, or by
// what needs attention.
const SORTS = [
  { id: "tree", label: "As in the tree" },
  { id: "name", label: "Name" },
  { id: "overdue", label: "Most overdue", get: (r) => r.sum.overdue, desc: true, work: true },
  { id: "open", label: "Most open work", get: (r) => r.sum.open_work, desc: true, work: true },
  { id: "alarms", label: "Most alarms", get: (r) => r.sum.alarms, desc: true },
  { id: "due", label: "Next due first", planLabel: "Next planned first", get: (r) => r.sum.next_due || "￿" },
  { id: "inside", label: "Most positions inside", get: (r) => r.sum.positions, desc: true, positionsOnly: true },
];
const SHOWN_INSIDE = 500;
const where = (r) => r.ref.fitted_to?.name || (r.ref.place ? `At ${r.ref.place.name}` : "");

function insideChips(k) {
  const s = k.sum;
  if (!s.overdue && !s.open_work && !s.alarms && !s.open_reports) return null;
  return (
    <>
      {s.overdue > 0 && <Chip tone="danger">{formatCount(s.overdue)} overdue</Chip>}
      {s.open_work > 0 && <Chip tone="accent">{formatCount(s.open_work)} open</Chip>}
      {s.alarms > 0 && <Chip tone="danger">{n(s.alarms, "alarm")}</Chip>}
      {s.open_reports > 0 && <Chip tone="warning">{n(s.open_reports, "open failure report")}</Chip>}
    </>
  );
}

function Inside({ r, display, onSelect, add, here = null, design = false, more = [], redundancy = null, full = null }) {
  const [sort, setSort] = useState("tree");
  // Work management off (workManagement.js): no sort by overdue or open work.
  const workOrders = useWorkManagementOn();
  const ofItems = r.kids.length > 0 && r.kids.every((k) => display.rows.get(k).type === "item");
  const sorts = SORTS.filter((s) => !(ofItems && s.positionsOnly) && !(design && s.get && !s.positionsOnly)
    && (workOrders || !s.work)).map((s) => (!workOrders && s.planLabel ? { ...s, label: s.planLabel } : s));
  const kids = useMemo(() => {
    const rows = r.kids.map((k) => display.rows.get(k));
    const s = SORTS.find((x) => x.id === sort);
    if (!s || s.id === "tree") return rows;
    if (s.id === "name") return [...rows].sort(byName);
    const cmp = s.desc ? (a, b) => s.get(b) - s.get(a) : (a, b) => String(s.get(a)).localeCompare(String(s.get(b)));
    return [...rows].sort((a, b) => cmp(a, b) || byName(a, b));
  }, [r, display, sort]);
  if (!r.kids.length && !add && !here) return null;
  // Like parts inside (Motor 1–8): Redundancy… says which back each other up (#1013).
  const like = redundancy && r.type === "pos" && !ofItems
    ? likeParts(r.kids.map((k) => display.rows.get(k)).filter((k) => k?.type === "pos").map((k) => ({ name: k.ref.name, position_class: k.ref.position_class })))
    : null;
  const metaOf = (k) => {
    if (ofItems) return [k.ref.serial && `Serial ${k.ref.serial}`, where(k) || "No home yet"].filter(Boolean).join(" · ");
    const s = k.sum;
    if (design) return [k.ref.position_class, s.positions ? `${n(s.positions, "position")} inside` : null].filter(Boolean).join(" · ");
    return [
      k.ref.tag,
      k.ref.item?.name || (k.type === "pos" && k.ref.position_class ? "Nothing fitted" : null),
      s.positions ? `${n(s.positions, "position")} inside` : null,
      s.next_due ? `next due ${fmtDate(s.next_due)}` : null,
    ].filter(Boolean).join(" · ");
  };
  return (
    <Section title="Directly inside" count={r.kids.length ? formatCount(r.kids.length) : null}
             tip={ofItems || !r.kids.length ? null : "Each row's counts take in everything inside it. Pick a row to go to it."}
             aside={r.kids.length > 1 && (
               <label className="td-sort">
                 <span className="sr-only">Sort what's inside</span>
                 <Select className="td-sort-sel" value={sort} onChange={(e) => setSort(e.target.value)}>
                   {sorts.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                 </Select>
               </label>
             )}>
      {r.kids.length === 0 && <EmptyState inline>Nothing inside yet.</EmptyState>}
      {r.kids.length > 0 && (
        <ul className="td-rows">
          {kids.slice(0, SHOWN_INSIDE).map((k) => (
            <Row key={k.key} lead={<RowIcon r={k} />} onClick={() => onSelect(k.key)}
                 title={(
                   <button type="button" className="link td-go" onClick={(e) => { e.stopPropagation(); onSelect(k.key); }}>
                     {k.ref.name || "(no name)"}
                   </button>
                 )}
                 meta={metaOf(k)} chips={design ? null : insideChips(k)} />
          ))}
        </ul>
      )}
      {like && (
        <p className="text-muted sm mt-2 mb-0">
          {likePartsText(like)}{" "}
          <button type="button" className="link" onClick={redundancy.onSelect}>Redundancy…</button>
        </p>
      )}
      {kids.length > SHOWN_INSIDE && (
        <p className="text-muted sm m-0">Showing the first {SHOWN_INSIDE} of {formatCount(kids.length)}. Filter the tree to find the rest.</p>
      )}
      {/* All the plan's lines used: one line in place of the add rows, which would all be greyed. */}
      {(add || here) && full && <TreeFullLine hit={full} />}
      {here && !full && (
        <AddRow onClick={here.onSelect} disabled={here.disabled}>
          {here.label}{here.disabled && here.reason ? <span className="sr-only">: {here.reason}</span> : null}
        </AddRow>
      )}
      {!full && [add, ...more].filter(Boolean).map((a) => (
        <AddRow key={a.label} onClick={a.onSelect} disabled={a.disabled}>
          {a.label}{a.disabled && a.reason ? <span className="sr-only">: {a.reason}</span> : null}
        </AddRow>
      ))}
    </Section>
  );
}

// Life model (#1005): what this position's life is modelled as, with Add a life model… when it has
// none (Add another… beside the one it has: a second failure mode), so the way to add one is visible where a first-timer looks (it opens the parameters form
// beside the Models tab's table). `add` is the page's {onSelect, disabled, reason}; `open` shows the
// Models tab. A position with several shows the one in use.
//   `onChanged(text)`: after Unlink… (#1013: a model attached to the wrong position comes off from
//   here too, as the Models tab's row menu does it; the model stays in Models).
// `ages`: the position's ages now (get position's ages), so the life's age shows with it, read on the
// counter that counts it (its own, one above it, or the asset's).
function LifeModel({ r, add, open, version, onChanged = null, ages = null }) {
  const confirm = useConfirm();
  const [links, setLinks] = useState(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    let alive = true;
    setLinks(null);
    listPositionModels([r.key]).then((d) => alive && setLinks((d.links || []).filter((l) => l.position_id === r.key)))
      .catch(() => alive && setLinks([]));
    return () => { alive = false; };
  }, [r.key, version, n]);
  if (links == null) return null;
  const link = links.find((l) => l.in_use) || links[0] || null;
  const unlink = () => unlinkModel(confirm, link, (text) => { setN((x) => x + 1); onChanged?.(text); });
  const name = link ? (link.model?.name || link.name || "a model that's gone") : "";
  const numbers = link?.model ? headline(link.model) : "";
  const age = link ? ageText((ages || []).find((a) => a.link_id === link.id), r.key) : "";
  return (
    <Section title="Life model" tip="How this position fails over time: what its forecasts, missions and RBDs use."
             action={!link && add ? { label: "Add a life model…", onClick: add.onSelect, disabled: add.disabled } : null}>
      {link ? (
        <p className="td-life">
          <strong>{name}</strong>{" · "}{inUseWords(link)}{numbers ? ` · ${numbers}` : ""}
          {links.length > 1 ? ` (${formatCount(links.length)} attached, this one in use)` : ""}
          {open && <> · <button type="button" className="link quiet" onClick={open}>Open in Models</button></>}
          {add && !add.disabled && <> · <button type="button" className="link quiet" onClick={add.onSelect}>Add another…</button></>}
          {add && !add.disabled && <> · <button type="button" className="link quiet" onClick={unlink}>Unlink…</button></>}
        </p>
      ) : null}
      {link && age ? <p className="text-muted sm m-0">Age now: {age}</p> : null}
      {!link ? (
        <p className="text-muted sm m-0">None yet. Add one: a saved model, or numbers you have (a data sheet, an MTBF). Or fit one from its failure history.</p>
      ) : null}
    </Section>
  );
}

// Forecast: the left menu's forecast tool filled in from this position and everything below it.
// Visible here (the persona runs, Dec 2026: the row menu's Open in › on the Maintenance tab went
// unfound), the tool itself stays in the left menu.
function Forecast({ r }) {
  const { search } = useLocation();
  const root = new URLSearchParams(search).get("root");
  return (
    <Section title="Forecast" tip="Failures, spares, labour hours and costs to expect, from the models, ages, operating plan and costs recorded here and below. Opens the forecast tool filled in; nothing here changes.">
      <ForecastLinks row={r} root={root} lead={false} tab="summary" />
    </Section>
  );
}

// One line: how it runs (its duty, or the one above it it runs to), linking to the Operations tab,
// where the duty, its shutdowns and its time zone are kept (Derryn, 23 Nov 2026: the duty moved out
// of Summary). An item runs as the position it's fitted to: said, and linked to that tab too.
function OperatingPlanLine({ r }) {
  const { pathname, search } = useLocation();
  const [state, setState] = useState({ key: null, data: null });
  const kind = r.type === "item" ? "item" : "position";
  const root = new URLSearchParams(search).get("root");
  useEffect(() => {
    let live = true;
    getOperatingPlan(kind, r.key, root).then((d) => live && setState({ key: r.key, data: d }), () => live && setState({ key: r.key, data: null }));
    return () => { live = false; };
  }, [r.key, kind, root]);
  const data = state.key === r.key ? state.data : null;
  if (!data) return null;
  const plan = data.plan;
  const q = new URLSearchParams(search);
  q.set("tab", "operations");
  q.set("arrange", "positions");
  q.set("sel", r.key);
  if (kind === "position") q.set("plan", r.key);
  const words = plan ? `${dutyWords(plan.plan, { runs: false })}${plan.hours_per_week != null && !onlyByUse(plan.plan) ? ` · ${hoursWords(plan.hours_per_week)}` : ""}` : null;
  const meter = data.meter;
  // No duty, but readings with a rate: dates by use come from that rate, so say it (a duty-less
  // position isn't treated as running all day when its readings say otherwise).
  const rate = !plan ? meterDutyText(meter?.rate_per_day) : "";
  const booked = plan ? bookedRuns(plan.plan) : null;
  return (
    <Section title="Operations">
      <ul className="td-rows">
        <Row title={words || (rate || quiet("All the time (no duty set)"))}
             meta={kind === "item" ? (plan ? `Runs as the position it's fitted to${data.inherited_from ? ` (from ${data.inherited_from.name})` : ""}` : data.note)
               : plan ? (data.inherited_from ? `From ${data.inherited_from.name}` : "Its own duty")
               : rate ? "Dates by use and forecasts run at that rate. Set a duty in Operations to use one instead"
               : "Set its duty, shutdowns and time zone in Operations"}
             chips={<Link to={`${pathname}?${q}`} className="td-more">Open in Operations</Link>} />
        {booked && (
          <Row title={`${formatCount(booked.count)} booked run${booked.count === 1 ? "" : "s"}, ${booked.from === booked.to ? fmtDate(booked.from) : `${fmtDate(booked.from)} to ${fmtDate(booked.to)}`}`}
               meta={`${formatDecimals(booked.hours, { max: 1 })} h in all · set times that replace the duty on those days`} />
        )}
        {meter && (
          <Row title={meter.reading != null ? `Hours meter: ${formatDecimals(meter.reading, { max: 1 })} h` : "Hours meter: no reading yet"}
               meta={[meter.read_on ? `read ${fmtDate(meter.read_on)}` : null, meter.on ? `on ${meter.on.name}` : null,
                 "forecasts count its age on from this reading"].filter(Boolean).join(" · ")} />
        )}
      </ul>
    </Section>
  );
}

const SHOWN_POINTS = 6;
// A point's latest reading in words: "2,610 hours · read 1 Dec 2026", or that it has none.
const pointMeta = (m) => (m.reading != null
  ? `${formatDecimals(m.reading)} ${m.unit || ""}`.trim() + (m.read_at ? ` · read ${fmtDated(m.read_when || m.read_at, m.read_precision)}` : "")
  : "No reading yet");
const ALARM = { low: "Below its alarm limit", high: "Above its alarm limit" };

// `onAddCounter`: Add a counter…, shown even with nothing measured yet. `added`: counters just added
// here, shown at once while the page reads them again (so the list never says "Nothing measured"
// after the add said it was done). A hand-read counter's Readings… opens Add a reading and its
// history under its row. `place`: an asset that's a location (its counters age every part on it).
// `here`: the position's id; counters elsewhere that count its use (the asset's) are named when it has none.
// `below`: the rollup's points_below (counters and readings on the parts below, each with `subject`,
// where it lives) and `belowCount` how many there are in all: listed after its own, as every tab
// rolls up.
function Measurements({ data, fullPage, onAddCounter = null, added = [], place = false, onChanged = null, here = null,
  below = [], belowCount = 0 }) {
  const [open, setOpen] = useState(null); // the counter whose readings are open
  const [fresh, setFresh] = useState({}); // a counter as read again after a reading here
  const listed = data?.measurements || [];
  const known = new Set(listed.map((m) => m.id));
  const points = [...listed, ...added.filter((m) => !known.has(m.id))]
    .map((m) => (fresh[m.id] ? { ...m, ...fresh[m.id] } : m)).filter((m) => !m.retired);
  const under = (below || []).filter((m) => !m.retired && !known.has(m.id));
  if (!points.length && !under.length && !onAddCounter) return null;
  const readable = (m) => m.kind === "counter" && m.source !== "automated" && !m.derived;
  const changed = (m) => (p) => {
    if (p?.id) setFresh((f) => ({ ...f, [m.id]: p }));
    onChanged?.();
  };
  const sorted = [...points].sort((a, b) => ((b.status !== "ok") - (a.status !== "ok")));
  const alarms = points.filter((m) => m.status && m.status !== "ok").length;
  return (
    <Section title={place ? "Counters" : "Measurements"} count={points.length + (belowCount || under.length) || null}
             action={onAddCounter ? { label: "Add a counter…", onClick: onAddCounter } : null}>
      {!points.length && !under.length && (place
        ? <EmptyState inline>No counter on this asset yet. One counter here (run hours, landings, starts) ages every part on it with a life in its unit: no need for one on each part.</EmptyState>
        : countedFrom(data?.ages, here).length
          ? <p className="text-muted sm m-0">Nothing measured here. Its use is counted on {countedFrom(data?.ages, here).map((c) => `${c.name} (on ${c.on.name})`).join(" and ")}, which gives it its age.</p>
          : <p className="text-muted sm m-0">Nothing measured here yet. A counter (hour meter, landings, starts) gives the parts here and below their ages.</p>)}
      {!points.length && under.length > 0 && !place && (
        <p className="text-muted sm m-0">Nothing measured on this position itself. Below it:</p>
      )}
      <ul className="td-rows">
        {sorted.slice(0, SHOWN_POINTS).map((m) => (
          <Row key={m.id} title={m.name}
               meta={pointMeta(m)}
               chips={m.status && m.status !== "ok" ? <Chip tone="danger">{ALARM[m.status] || m.status}</Chip> : null}
               act={readable(m) ? { label: open === m.id ? "Close" : "Readings…", expanded: open === m.id,
                                    ariaLabel: open === m.id ? `Close ${m.name}'s readings` : `Add a reading to ${m.name}, or see its history`,
                                    onClick: () => setOpen((o) => (o === m.id ? null : m.id)) } : null}
               after={open === m.id ? <CounterReadings point={m} onChanged={changed(m)} /> : null} />
        ))}
        {under.map((m) => (
          <Row key={m.id} title={m.name} meta={pointMeta(m)}
               chips={<>
                 {m.status && m.status !== "ok" ? <Chip tone="danger">{ALARM[m.status] || m.status}</Chip> : null}
                 <WhereItLives rec={m} here={here} className="td-where" />
               </>} />
        ))}
      </ul>
      {belowCount > under.length && (
        <p className="text-muted sm m-0">{n(belowCount - under.length, "more measurement")} below: see {tabPlace("measurements")}.</p>
      )}
      {(points.length > SHOWN_POINTS || alarms > 0) && fullPage && (
        <Link className="td-more" to={fullPage}>
          {points.length > SHOWN_POINTS ? `${n(points.length - SHOWN_POINTS, "more measurement")} on its page` : "Readings and trends on its page"}
        </Link>
      )}
    </Section>
  );
}

// An asset that's a location: its own counters (each ages every part there), read here, since a
// location has no position page to carry them. `version`: read again when the tree is.
function PlaceCounters({ r, version, adding, onAddCounter, onChanged, added }) {
  const [data, setData] = useState(null);
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    let live = true;
    listMeasurementPoints({ locationIds: [r.key] })
      .then((d) => live && setData({ measurements: d.points || [] }))
      .catch(() => live && setData({ measurements: [] }));
    return () => { live = false; };
  }, [r.key, version, asked]);
  return (
    <Measurements data={data} place added={added} onAddCounter={adding ? null : onAddCounter}
                  onChanged={() => { setAsked((n) => n + 1); onChanged?.(); }} />
  );
}

function Documents({ data, fullPage }) {
  const docs = data?.documents || [];
  const photos = data?.photos || [];
  if (!docs.length && !photos.length) return null;
  return (
    <Section title="Documents and photos" count={docs.length + photos.length}>
      {docs.length > 0 && (
        <ul className="td-rows">
          {docs.slice(0, 5).map((d) => {
            const href = d.stored ? null : safeHref(d.url);
            return (
              <Row key={d.id}
                   title={href ? <a href={href} target="_blank" rel="noopener noreferrer">{d.title}</a>
                     : fullPage ? <Link to={fullPage}>{d.title}</Link> : d.title}
                   meta={[d.kind && d.kind[0].toUpperCase() + d.kind.slice(1), d.stored ? "PDF" : "Link"].filter(Boolean).join(" · ")} />
            );
          })}
        </ul>
      )}
      {(docs.length > 5 || photos.length > 0) && fullPage && (
        <Link className="td-more" to={fullPage}>
          {[docs.length > 5 && n(docs.length - 5, "more document"), photos.length > 0 && n(photos.length, "photo")].filter(Boolean).join(" and ")} on its page
        </Link>
      )}
    </Section>
  );
}

// The row's own changes, at the foot: Rename and Move as small buttons,
// Delete… as red text. Each is greyed with its reason where it can't be done.
function Footer({ actions }) {
  if (!actions.length) return null;
  return (
    <div className="td-foot">
      {actions.map((a) => (
        <button key={a.id} type="button" className={"sm " + (a.danger ? "ghost td-danger" : "secondary")}
                disabled={a.disabled} onClick={a.onSelect}>
          {a.label}
        </button>
      ))}
      {actions.filter((a) => a.disabled && a.reason).map((a) => (
        <Reason key={`${a.id}-why`} under>{a.label}: {a.reason}</Reason>
      ))}
    </div>
  );
}

// `actions`: the row's changes from the tree's row menu, [{id, label, danger?,
// disabled?, reason?, onSelect}]; "tree-new" becomes the add row ending
// Directly inside, the rest the footer.
export default function TreeSummary({
  row, display, today, onSelect, position, fullPage, onContextSaved, actions = [], design = false, facts = null, children = null,
  version = null,
}) {
  const add = actions.find((a) => a.id === "tree-new") || null;
  const logEvent = actions.find((a) => a.id === "event-log") || null;
  // A place: New position here, an add row of its own above New location inside.
  const here = actions.find((a) => a.id === "pos-here") || null;
  // What's fitted, changed here (#989): "fit-change" is the row menu's Replace… / Fit an item… (its
  // form opens below), "fit-done" what the page does after a change (reads the tree again).
  const canFit = actions.find((a) => a.id === "fit-change") || null;
  const fitDone = actions.find((a) => a.id === "fit-done") || null;
  // Add a life model… and Open in Models (#1005): the page's, for the Life model section.
  const lifeAdd = actions.find((a) => a.id === "life-add") || null;
  const lifeOpen = actions.find((a) => a.id === "life-open") || null;
  // Add a counter… (#1006): the page's, offered on an asset's or a position's Summary.
  const canCount = actions.find((a) => a.id === "counter-add") || null;
  const redundancy = actions.find((a) => a.id === "redundancy-open") || null;
  const [counting, setCounting] = useState(null); // the row key whose Add a counter form is open
  const [justAdded, setJustAdded] = useState({}); // row key -> counters added here, until the page has them
  const counterForm = (kind) => (
    <AddCounter key={`${row.key}:counter`} position={{ id: row.key, name: row.ref.name || (kind === "loc" ? "this asset" : "this position"), kind }}
                rows={display?.rows} today={today} onCancel={() => setCounting(null)}
                onDone={(text, point) => {
                  setCounting(null);
                  if (point?.id) setJustAdded((a) => ({ ...a, [row.key]: [...(a[row.key] || []), point] }));
                  fitDone?.onSelect?.(text);
                }} />
  );
  const rest = actions.filter((a) => !["tree-new", "event-log", "pos-here", "fit-change", "fit-done", "counter-add", "life-add", "life-open", "redundancy-open"].includes(a.id));
  const [fitting, setFitting] = useState(null); // {key, kind}
  // Many parts at once (#1007): Add several… (a position's, a product's) and Fit every empty
  // position… (an asset's or a built item's), their forms under Directly inside.
  const [bulk, setBulk] = useState(null); // {key, kind: "several" | "fit"}
  useEffect(() => {
    // "several": the tree's Add several… beside New position inside (#1011) asks for that form.
    const take = (id, kind) => {
      if (kind === "several") setBulk({ key: id, kind: "several" });
      else if (kind) setFitting({ key: id, kind });
    };
    const ask = takeFitting(row.key);
    if (ask === "several") take(row.key, ask);
    else setFitting(ask ? { key: row.key, kind: ask } : null);
    return onFitting((id) => {
      if (id !== row.key) return;
      take(id, takeFitting(id));
    });
  }, [row.key]);
  const fitData = row.type === "pos" && !design ? position?.data : null;
  // The Free plan's lines all used: said beside Fit or Replace before it's pressed (taking an item out
  // still works), and in place of the add rows.
  const cap = useCapReached("tree_lines", version);
  const full = design || cap?.viewOnly ? null : cap; // in a team only to view, each add says why itself
  const fitKinds = (fitData && canFit && !canFit.disabled ? fittedActions(fitData) : [])
    .map((a) => (full && a.kind !== "remove" ? { ...a, why: `A new item takes a line of its own, and all ${full.cap} are in use` } : a));
  const fitKind = fitting?.key === row.key && fitKinds.some((a) => a.kind === fitting.kind) ? fitting.kind : null;
  const bulkKind = bulk?.key === row.key ? bulk.kind : null;
  const blocked = add?.disabled ? { disabled: true, reason: add.reason } : {};
  const more = [
    add && row.type === "pos" && { label: "Add several…", onSelect: () => setBulk({ key: row.key, kind: "several" }), ...blocked },
    add && offersFitAll(row, { design }) && { label: "Fit every empty position…", onSelect: () => setBulk({ key: row.key, kind: "fit" }), ...blocked },
  ].filter((a) => a && !bulkKind);
  const bulkClose = () => setBulk(null);
  const bulkChanged = () => fitDone?.onSelect?.(null);
  // Without the rest of Maintenance (explorerTabs.js explorerCmms: the tree and failure reports
  // alone), the Summary is what the row is, what's fitted and what's inside it: no status, roll-up,
  // costs, work, plans, forecasts, counters or documents (each read is the rest of Maintenance's).
  const cmms = explorerCmms();
  const rolled = useRollup(row, cmms, version);
  return (
    <div className="td-sum">
      {!design && cmms && <StatusChips r={row} position={row.type === "pos" ? position : null} version={version} />}
      {row.type === "pos" && position.data?.description && (
        <ClampLines className="td-desc" textClassName="text-muted" text={position.data.description} what="the description" />
      )}
      {facts || <Facts r={row} display={display} design={design} fittedFrom={row.type === "pos" ? position.data?.fitted : null}
                       fitments={row.type === "pos" && !design ? position.data?.fitments : null}
                       lives={row.type === "pos" && !design ? position.data?.life_data : null}
                       reports={row.type === "pos" && !design ? position.data : null}
                       fitting={fitKind ? [] : fitKinds} onFitting={(kind) => setFitting({ key: row.key, kind })} />}
      {fitKind && (
        <FittedChange key={`${row.key}:${fitKind}`} kind={fitKind} position={fitData} today={today}
                      onCancel={() => setFitting(null)}
                      onDone={(text) => { setFitting(null); fitDone?.onSelect?.(text); }} />
      )}
      {cmms && row.type === "pos" && !facts && position?.data && (
        <ClassCosts key={row.key} position={design ? null : position.data} designRowId={design ? row.key : null} name={row.ref.name} />
      )}
      {cmms && <Rollup r={row} design={design} state={rolled} />}
      {cmms && row.type === "loc" && !design && canCount && (
        <>
          <PlaceCounters r={row} version={version} adding={counting === row.key} added={justAdded[row.key] || []}
                         onAddCounter={() => setCounting(row.key)} />
          {counting === row.key && counterForm("loc")}
        </>
      )}
      {children}
      {cmms && row.type === "pos" && (lifeAdd || lifeOpen) && <LifeModel r={row} add={lifeAdd} open={lifeOpen?.onSelect} version={version} ages={position?.data?.ages}
                                                                       onChanged={(text) => fitDone?.onSelect?.(text)} />}
      {row.type === "pos" && design && <BuiltAs state={position} />}
      {row.type === "loc" && <LocationClass r={row} design={design} />}
      {cmms && row.type === "pos" && !design && <Work r={row} state={position} today={today} fullPage={fullPage} logEvent={logEvent} />}
      {cmms && (row.type === "pos" || row.type === "item") && !design && <OperatingPlanLine r={row} />}
      {cmms && row.type === "pos" && !design && <Forecast r={row} />}
      {cmms && row.type === "pos" && (
        <OperatingContextCard positionId={row.key} state={position} onSaved={onContextSaved} />
      )}
      <Inside r={row} display={display} onSelect={onSelect} add={add} here={here} design={design} more={more} redundancy={redundancy} full={full} />
      {bulkKind === "several" && (
        <AddSeveral key={`${row.key}:several`} parent={{ id: row.key, name: row.ref.name || "this position" }}
                    onChanged={bulkChanged} onClose={bulkClose} />
      )}
      {bulkKind === "fit" && (
        <FitEveryEmpty key={`${row.key}:fit`} root={{ id: row.key, name: row.ref.name || "this asset" }} today={today}
                       since={row.type === "pos" ? position.data?.fitted : null}
                       onChanged={bulkChanged} onClose={bulkClose} />
      )}
      {cmms && row.type === "pos" && !design && (
        <Measurements data={position.data} fullPage={fullPage} added={justAdded[row.key] || []} here={row.key}
                      below={rolled?.data?.points_below || []} belowCount={rolled?.data?.inside?.points || 0}
                      onAddCounter={canCount && counting !== row.key ? () => setCounting(row.key) : null} />
      )}
      {cmms && row.type === "pos" && !design && canCount && counting === row.key && counterForm("pos")}
      {cmms && row.type === "pos" && <Documents data={position.data} fullPage={fullPage} />}
      <Footer actions={rest} />
    </div>
  );
}
