import { Fragment, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { changePackage, getPackage, raisePackageVisit, updatePackage } from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import TablePane from "../components/TablePane.jsx";
import PackageParts from "../components/PackageParts.jsx";
import UsualWork from "../components/UsualWork.jsx";
import { PackageShort } from "../components/VisitsShort.jsx";
import PackageOverlap from "../components/PackageOverlap.jsx";
import VisitActions from "../components/VisitMoves.jsx";
import { movedFrom, visitHeldOn } from "../visitMoves.js";
import { withCovered, withItText } from "../visitsMeet.js";
import PackageLimits from "../components/PackageLimits.jsx";
import Chip from "../components/ui/Chip.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import { RowLink, rowOpen } from "../components/LibRows.jsx";
import { DueChip, Field, fmtDate, today as workspaceToday } from "../components/MaintenanceParts.jsx";
import { PauseDialog, RetireDialog, StatusChips } from "../components/LsaPanel.jsx";
import { SubjectCell } from "./MaintenanceHome.jsx";
import usePhone from "../usePhone.js";
import { nthVisitsText, rollupLines, visitRuleText } from "../lsaTab.js";
import HowOften, { usePreview } from "../components/HowOften.jsx";
import CountsFrom from "../components/CountsFrom.jsx";
import { countsExample, countsOfTiming, planOfMeter, timingOfCounts } from "../countsFrom.js";
import { HOURS_PACKAGE_NOTE, cadenceOf, previewFor } from "../howOften.js";
import { PACKAGES_PATH, linesText, packagePath, pauseRangeText, workOrderPath } from "../maintenanceOrders.js";
import { missedText } from "../visitLate.js";
import {
  editBody, everyText, formProblem, initialForm, onTimeText, outcomeText, packageSentence, packageWithoutWorkOrders,
  shutdownWords, taskLabel, unitsFor, visitDay, visitTasksText,
} from "../packagePage.js";
import { leftOffText } from "../packageLimits.js";
import { ORDERS_PATH, PACKAGES_LABEL } from "../navigation.js";
import { subjectPath } from "../maintenanceSubjects.js";
import ApprovalLine from "../components/approvals/ApprovalLine.jsx";
import { noDutyBasis, dutyHref } from "../explorerOperations.js";
import { tabPlace } from "../explorerTabs.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { noteOpened } from "../recentOpened.js";
import { planWords } from "../workManagement.js";
import "./Maintenance.css";
import Loading from "../components/ui/Loading.jsx";
import { Checkbox, Select, TextArea, TextInput } from "../components/ui/Controls.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import { exactCost, workspaceCurrency } from "../money.js";
import Panel from "../components/Panel.jsx";
import { formatDecimals } from "../format.js";
import EmptyState from "../components/ui/EmptyState.jsx";
import RestartDialog from "../components/RestartDialog.jsx";
import { RestartHistory } from "../components/TaskRestarts.jsx";

import Card, { cardClass } from "../components/ui/Card.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// One work package (Maintenance › Packages › one): how it stands in one sentence,
// its details and layers, the next six visits, its tasks with their visit rules,
// and its recent work orders with what came of each. Edit opens beside the page
// (a pane, not a dialog); Pause, Resume, Retire and Restore are in its ⋯.
export default function MaintenancePackage() {
  const viewOnly = useViewOnly();
  const { id } = useParams();
  const navigate = useNavigate();
  const phone = usePhone();
  const [rawPkg, setPkg] = useState(null);
  // Work management off (workManagement.js): a plan of visits for the forecasts; nothing raised or done.
  const workOrders = useWorkManagementOn();
  const pkg = packageWithoutWorkOrders(rawPkg, workOrders);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [modal, setModal] = useState(null); // "pause" | "retire"
  const [said, setSaid] = useState(null);
  const today = workspaceToday();
  // Read when a package loads (its open is remembered for Home's Recent), not a reason to reload it.
  const { workspace } = useWorkspace() || {};
  const workspaceRef = useRef(workspace);
  workspaceRef.current = workspace;

  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setPkg(null);
    setError(null);
    setEditing(false);
    getPackage(id).then((p) => {
      if (!live) return;
      setPkg(p);
      // For Home's Recent: the packages opened lately, on this device.
      noteOpened(workspaceRef.current, { kind: "package", id: p.id, name: p.name, path: packagePath(p.id),
        detail: p.tasks ? `${p.tasks.length} task${p.tasks.length === 1 ? "" : "s"}` : null });
    }).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [id, attempt]);

  if (error && !rawPkg) {
    return <div className="app"><LoadFailed onRetry={() => setAttempt((n) => n + 1)} header error={error} notFound="Package not found." to={PACKAGES_PATH} label="Back to Packages" /></div>;
  }
  if (!rawPkg) return <div className="app"><Loading card /></div>;

  const changed = (fresh, text) => {
    setModal(null);
    if (fresh?.id === pkg.id) setPkg(fresh);
    setSaid(text || null);
  };
  const run = async (change, text) => {
    try {
      changed(await changePackage(pkg.id, change), text);
    } catch (e) {
      setSaid(e.message);
    }
  };
  const live = pkg.status !== "retired";
  const backFromPause = pkg.flags?.includes("past_return_date");
  const menu = viewOnly ? null : (
    <>
      {pkg.status === "active" && !backFromPause && <button className="ovm-item" onClick={() => setModal("pause")}>Pause…</button>}
      {(pkg.status === "paused" || backFromPause) && <button className="ovm-item" onClick={() => run("resume", "Resumed.")}>Resume</button>}
      {live && !pkg.parent && <button className="ovm-item" onClick={() => setModal("restart")}>Restart…</button>}
      {live && (
        <button className="ovm-item danger" onClick={() => setModal("retire")} disabled={!!pkg.open_work_order}>
          Retire…
          {pkg.open_work_order && <span className="ovm-why">Close or cancel work order #{pkg.open_work_order.number} first</span>}
        </button>
      )}
      {!live && <button className="ovm-item" onClick={() => run("restore", "Restored.")}>Restore</button>}
    </>
  );

  return (
    <div className="app">
      <PageTitle name={pkg.name} />
      <PageHeader
        crumbs={[{ label: "Maintenance", to: workOrders ? ORDERS_PATH : PACKAGES_PATH }, { label: PACKAGES_LABEL, to: PACKAGES_PATH }]}
        title={pkg.name}
        badges={<StatusChips pkg={pkg} today={today} why={false} />}
        meta={[pkg.subject && `on ${pkg.subject.name}`, pkg.trade && `trade: ${pkg.trade}`, `${plural(pkg.tasks?.length || 0, "task")}`]
          .filter(Boolean).join(" · ")}
        primary={live ? <button disabled={!!viewOnly} onClick={() => setEditing(true)} aria-expanded={editing}>Edit</button> : null}
        menu={menu}
        id={pkg.id}
      />
      <ViewOnlyNote />
      <p className="maint-answer">{packageSentence(pkg, today)}</p>
      <ApprovalLine about={pkg.id} at={pkg} />
      {said && <p className="text-muted" role="status">{said}</p>}

      <div className={"pkg-page" + (editing && !phone ? " is-editing" : "")}>
        <div className="pkg-main">
          <PackageLimits pkg={pkg} tasks={pkg.tasks} live={live} onChanged={changed} />
          <Details pkg={pkg} />
          <PackageOverlap pkg={pkg} onChanged={(fresh) => fresh?.id === pkg.id && setPkg(fresh)}
                          onEditWindow={() => setEditing(true)} />
          {live && !pkg.parent && (
            <UsualWork targetId={pkg.id} wrap={(body) => <Panel.Section page headingLevel={2} title="Who does it">{body}</Panel.Section>} />
          )}
          {pkg.status !== "retired" && pkg.tasks?.length > 0 && <PackageShort packageId={pkg.id} version={pkg.next_visit} />}
          {pkg.status !== "retired" && pkg.tasks?.length > 0 && <PackageParts packageId={pkg.id} className={cardClass()} />}
          <NextVisits pkg={pkg} today={today} canRaiseAny={workOrders} viewOnly={!!viewOnly}
                      onMoved={async (text) => { setPkg(await getPackage(pkg.id)); setSaid(text); }}
                      onRaise={async () => {
            try {
              const out = await raisePackageVisit(pkg.id);
              setPkg(await getPackage(pkg.id));
              setSaid(`${out.raised ? "Raised" : "Already open:"} work order #${out.work_order.number} for this visit${withItText(out)}.`);
            } catch (e) {
              setSaid(e.message);
            }
          }} />
          {pkg.restarts?.length > 0 && (
            <Panel.Section page headingLevel={2} title="Restarts" count={pkg.restarts.length} defaultOpen={false} summary={pkg.restarts[0].words}>
              <RestartHistory rows={pkg.restarts} />
            </Panel.Section>
          )}
          <Tasks pkg={pkg} workOrders={workOrders} />
          {workOrders && <WorkOrders pkg={pkg} navigate={navigate} />}
        </div>
        {editing && (
          <EditPane pkg={pkg} phone={phone} onClose={() => setEditing(false)}
                    onSaved={(fresh) => { setPkg(fresh); setEditing(false); setSaid("Saved."); }} />
        )}
      </div>

      {modal === "restart" && (
        <RestartDialog kind="package" record={pkg} steps={pkg.steps} unit={pkg.cadence?.unit === "hours" ? "h" : null} onClose={() => setModal(null)}
                       onDone={async () => changed(await getPackage(pkg.id), "Restarted.")} />
      )}
      {modal === "pause" && <PauseDialog pkg={pkg} onClose={() => setModal(null)} onDone={changed} />}
      {modal === "retire" && <RetireDialog pkg={pkg} onClose={() => setModal(null)} onDone={changed} />}
    </div>
  );
}

function Details({ pkg }) {
  const wo = pkg.open_work_order;
  const owed = pkg.owed_visit;
  // What a visit needs (its tasks' LSA added up), in the same rows as the details.
  const needs = rollupLines(pkg.rollup);
  return (
    <Card as="section">
      <dl className="maint-dl">
        {pkg.subject && <><dt>On</dt><dd><Link className="link quiet" to={subjectPath(pkg.subject)}>{pkg.subject.name}</Link></dd></>}
        <dt>Timing</dt><dd>{pkg.cadence?.text}{pkg.cadence?.unit === "hours" ? "" : pkg.timing === "from_last_visit" ? "" : ", on the plan's dates"}</dd>
        {pkg.cadence?.by_hours && (
          <><dt>Hour meter</dt><dd>
            {pkg.cadence.by_hours.counter?.name || "None"}
            {pkg.cadence.by_hours.reading ? `: ${formatDecimals(pkg.cadence.by_hours.reading.value)} h on ${fmtDate(pkg.cadence.by_hours.reading.on)}` : ""}
            {` · counted from ${formatDecimals(pkg.cadence.by_hours.anchor_reading)} h`}
            {pkg.cadence.by_hours.basis?.text ? (
              <div className="text-muted">Dates: {pkg.cadence.by_hours.basis.text}
                {noDutyBasis(pkg.cadence.by_hours.basis) && pkg.subject?.kind === "position"
                  ? <>. <Link to={dutyHref(pkg.subject.id)}>Set a duty in Operations</Link>.</> : null}</div>
            ) : null}
            {pkg.cadence.by_hours.note ? <div className="text-muted">No dates yet: {pkg.cadence.by_hours.note}.</div> : null}
          </dd></>
        )}
        {pkg.tolerance?.amount ? <><dt>On time within</dt><dd>{onTimeText(pkg)}</dd></> : null}
        {pkg.season?.text && <><dt>Season</dt><dd>{pkg.season.text}</dd></>}
        {pkg.visit_cost != null && <><dt>Each visit costs</dt><dd>{exactCost(pkg.visit_cost)} besides its tasks</dd></>}
        {pkg.trade && <><dt>Trade</dt><dd>{pkg.trade}</dd></>}
        {pkg.shutdown && (
          <><dt>Shutdown</dt><dd>
            {shutdownWords(pkg.shutdown)}
            {pkg.shutdown.scope ? ` · takes down ${pkg.shutdown.scope.map((x) => x.name).join(", ")}` : pkg.subject ? ` · takes down all of ${pkg.subject.name}` : ""}
            {pkg.shutdown.dates ? ` · on ${pkg.shutdown.dates.join(", ")}` : ""}
          </dd></>
        )}
        {wo && (
          <><dt>Open visit</dt><dd>
            <Link to={workOrderPath(wo.id)}>#{wo.number}</Link> for {fmtDate(visitHeldOn(wo))}
            {wo.late && <> <Chip tone="danger">late</Chip></>}
            {wo.by_meter && <div className="text-muted">{wo.by_meter.text}</div>}
          </dd></>
        )}
        {!wo && owed && (
          <><dt>Visit still to do</dt><dd>
            {fmtDate(visitHeldOn(owed))}{owed.late && <> <Chip tone="danger">late</Chip></>}
            <div className="text-muted">{owed.by_meter?.text || (owed.on_time_until ? `On time until ${fmtDate(owed.on_time_until)}` : "")}</div>
          </dd></>
        )}
        {pkg.pause?.text && (pkg.pause.ended ? (
          <><dt>Paused</dt><dd>{pkg.pause.text}{pkg.pause.reason ? `: ${pkg.pause.reason}` : ""}</dd></>
        ) : (
          <><dt>Paused</dt><dd>
            {pauseRangeText(pkg.pause, fmtDate) || pkg.pause.text}{pkg.pause.reason ? `: ${pkg.pause.reason}` : ""}
            <div className="text-muted sm">Visits inside the pause are skipped.{pkg.timing === "fixed" ? " Visits after it stay on the plan's dates." : ""}</div>
          </dd></>
        ))}
        {pkg.notes && <><dt>Notes</dt><dd className="pkg-notes">{pkg.notes}</dd></>}
        {needs.length > 0 && (
          <>
            <dt className="maint-dl-head">Each visit needs</dt>
            {needs.map((l) => <Fragment key={l.label}><dt>{l.label}</dt><dd>{l.text}</dd></Fragment>)}
          </>
        )}
      </dl>
      {pkg.parent && (
        <p className="text-muted">
          A layer: its tasks go on <Link to={packagePath(pkg.parent.id)}>{pkg.parent.name}</Link>&apos;s work order on the days it visits.
        </p>
      )}
      {pkg.layers?.length > 0 && (
        <p className="text-muted">
          Layers on its visits: {pkg.layers.map((l, i) => <span key={l.id}>{i > 0 && ", "}<Link to={packagePath(l.id)}>{l.name}</Link></span>)}.
        </p>
      )}
    </Card>
  );
}

function NextVisits({ pkg, today, onRaise, onMoved, canRaiseAny = true, viewOnly = false }) {
  const visits = pkg.next_visits || [];
  const [busy, setBusy] = useState(false);
  // Raise the next visit's work order now, on its own (nothing else that's due).
  // One that needs another package's visit is raised with it, not on its own.
  const waits = visits[0]?.visit?.with?.how === "needs" && !visits[0].visit.with.work_order;
  const canRaise = canRaiseAny && pkg.status === "active" && !pkg.parent && visits.length > 0 && !visits[0].open_work_order && !!visits[0].on && !waits
    && withCovered(pkg)[0] === visits[0];
  return (
    <Panel.Section title={!canRaiseAny ? "Planned visits" : visits[0]?.open_work_order ? "Open and next visits" : "Next visits"} headingLevel={2} page aside={<>{canRaise && (
          <button type="button" className="secondary sm" disabled={viewOnly || busy}
                  onClick={async () => { setBusy(true); await onRaise(); setBusy(false); }}>
            {busy ? "Raising…" : `Raise the ${fmtDate(visits[0].on)} visit now`}
          </button>
        )}</>}>
      {pkg.status === "active" && !pkg.parent && (
        <VisitActions targetId={pkg.id} settings onChanged={onMoved} stamp={`${pkg.next_visit}:${pkg.open_work_order?.id}:${pkg.open_work_order?.moved_to}`} />
      )}
      {visits.length === 0 ? (
        <p className="text-muted">
          {pkg.status === "paused" ? (pkg.after_pause && pkg.pause?.until
            ? `None while it's paused. Next visit ${fmtDate(pkg.after_pause)}, after it's back on ${fmtDate(pkg.pause.until)}.`
            : "None while it's paused.")
            : pkg.status === "retired" ? "None: it's retired."
              : pkg.parent ? <>Its tasks go on <Link to={packagePath(pkg.parent.id)}>{pkg.parent.name}</Link>&apos;s visits.</>
                : "None planned yet."}
        </p>
      ) : (
        <div className="maint-scroll"><table className="table">
          <thead><tr><th>Visit</th><th>Tasks</th><th>What's done</th></tr></thead>
          <tbody>
            {withCovered(pkg).map((v) => (v.covered ? (
              <tr key={`c${v.on}`}>
                <td className="maint-nowrap">
                  {visitDay(v.on, today)}
                  {v.hours != null && <div className="text-muted sm">at {formatDecimals(v.hours)} h</div>}
                </td>
                <td>—</td>
                <td>Covered by <Link to={packagePath(v.covered.id)}>{v.covered.name}</Link> on {visitDay(v.covered.on, today)}</td>
              </tr>
            ) : (
              <tr key={v.on || `h${v.hours}`}>
                <td className="maint-nowrap">
                  {/* No duty and no meter rate: an hours visit is due at a reading, with no date. */}
                  {v.on ? visitDay(v.on, today) : v.due_at}
                  {v.on && v.hours != null && <div className="text-muted sm">at {formatDecimals(v.hours)} h</div>}
                  {movedFrom(v.visit) && <div className="text-muted sm">{movedFrom(v.visit)}</div>}
                  {v.open_work_order && (
                    <div>
                      <Link to={workOrderPath(v.open_work_order.id)}>#{v.open_work_order.number} open</Link>
                      {v.open_work_order.late && <> <Chip tone="danger">late</Chip></>}
                    </div>
                  )}
                  {v.owed && (
                    <div>
                      {v.late && <><Chip tone="danger">late</Chip>{" "}</>}
                      <span className="text-muted sm">No work order yet</span>
                      {missedText(v) && <div className="text-muted sm">{missedText(v)}</div>}
                    </div>
                  )}
                </td>
                <td>{v.tasks}</td>
                <td className="text-muted sm">{visitTasksText(v.task_ids, pkg.tasks) || "—"}</td>
              </tr>
            )))}
          </tbody>
        </table></div>
      )}
    </Panel.Section>
  );
}

// Whether its next date says anything (DueChip): a date, the event it waits for, or why there's none.
const saysWhen = (t) => !!(t.next_due || t.on_event || (t.limits || []).some((l) => l.note));

function Tasks({ pkg, workOrders = true }) {
  const tasks = pkg.tasks || [];
  return (
    <Panel.Section title="Tasks" count={tasks.length} headingLevel={2} page>
      {tasks.length === 0 ? <EmptyState inline>No tasks in it yet. Add them from the Explorer&apos;s {tabPlace("maintenance")} tab.</EmptyState> : (
        <div className="lib list-rows maint-scroll"><table className="table">
          <thead><tr><th>Task</th><th>On</th><th>On which visits</th><th>Interval</th><th>{planWords(workOrders).next}</th><th>Last done</th></tr></thead>
          <tbody>
            {tasks.map((t) => (
              <tr key={t.task_id}>
                <td>
                  <span className="lib-name">{t.name}</span>
                  {t.owed && <> <Chip tone="warning">Owed</Chip></>}
                  {t.retired && <> <Chip>Retired</Chip></>}
                  {t.left_off && <div className="text-muted sm pkg-left-off">{leftOffText(t)}</div>}
                  {t.suppresses?.length > 0 && <div className="text-muted sm">covers {t.suppresses.map((s) => s.name).join(", ")}</div>}
                </td>
                <td className="maint-words"><SubjectCell subject={t.subject} /></td>
                <td className="maint-nowrap">{visitRuleText(t)}</td>
                <td className="text-muted sm maint-nowrap" data-label="Due">{everyText(t)}</td>
                <td className={"maint-nowrap" + (saysWhen(t) ? "" : " is-none")} data-label={t.next_due ? planWords(workOrders).next : undefined}><DueChip task={t} /></td>
                <td className={"text-muted sm maint-nowrap" + (t.last_done ? "" : " is-none")} data-label="Last done">{fmtDate(t.last_done)}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Panel.Section>
  );
}

function WorkOrders({ pkg, navigate }) {
  const rows = pkg.work_orders || [];
  return (
    <Panel.Section title="Recent work orders" headingLevel={2} page>
      {rows.length === 0 ? <EmptyState inline>None raised yet.</EmptyState> : (
        <div className="maint-scroll"><table className="table">
          <thead><tr><th>#</th><th>Visit</th><th>Outcome</th><th>Lines</th></tr></thead>
          <tbody>
            {rows.map((w) => (
              <tr key={w.id} className="is-clickable" onClick={rowOpen(navigate, workOrderPath(w.id))}>
                <td><RowLink to={workOrderPath(w.id)}>#{w.number}</RowLink></td>
                <td className="maint-nowrap">{fmtDate(w.visit_on || w.due)}</td>
                <td className={w.overdue ? "maint-overdue" : undefined}>{outcomeText(w)}</td>
                <td className="text-muted sm maint-nowrap">{linesText(w) || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Panel.Section>
  );
}

// Edit, beside the page: name, timing, tolerance, trade, notes and each task's visit rule.
// Saves only what changed, in one update.
function EditPane({ pkg, phone, onClose, onSaved }) {
  const [form, setForm] = useState(() => initialForm(pkg));
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus(); }, []);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape" && !e.defaultPrevented && !busy) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const setRule = (taskId, patch) => setForm((f) => ({ ...f, rules: { ...f.rules, [taskId]: { ...f.rules[taskId], ...patch } } }));
  const problem = formProblem(form, pkg);
  const body = editBody(pkg, form);
  const nothing = Object.keys(body).length === 0;
  const layer = !!pkg.parent;
  const fixed = layer || form.timing === "fixed";
  const today = workspaceToday();
  const hours = form.how.unit === "hours";
  // The next dates, from the server: on the plan's dates from its anchor; counted from the day it was done, from today.
  const preview = problem || hours ? null : previewFor(form.how, { from: today, anchor: pkg.cadence?.anchor || today, fixed });
  const dates = usePreview(preview);
  const step = cadenceOf(form.how);
  const save = async (e) => {
    e.preventDefault();
    if (problem || nothing) return;
    setBusy(true);
    setFailed(null);
    try {
      onSaved(await updatePackage(pkg.id, body));
    } catch (err) {
      setFailed(err.message);
      setBusy(false);
    }
  };
  return (
    <TablePane title="Edit package" subject={pkg.name} phone={phone} busy={busy} headingRef={heading} onClose={onClose}
               className="pkg-edit">
      <form className="pkg-edit-form" onSubmit={save}>
        <Field label="Name" text={form.name}><TextInput value={form.name} maxLength={200} onChange={set("name")} /></Field>
        <fieldset className="mt-how">
          <legend>How often</legend>
          <HowOften value={form.how} onChange={(how) => setForm((f) => ({ ...f, how }))} units={unitsFor(pkg)} patterns={fixed && !hours}
                    preview={preview} datesNote={hours ? HOURS_PACKAGE_NOTE : ""} />
        </fieldset>
        {!layer && (
          <CountsFrom value={countsOfTiming(form.timing)} onChange={(v) => setForm((f) => ({ ...f, timing: timingOfCounts(v) }))} disabled={busy}
                      example={problem ? "" : countsExample({ value: countsOfTiming(form.timing), every: step.every, unit: step.unit, today,
                        plan: hours ? planOfMeter(pkg.cadence?.by_hours, step.every) : null, planned: dates.dates })} />
        )}
        {layer ? (
          <p className="text-muted">A layer visits on some of {pkg.parent.name}&apos;s dates; its on-time window is {pkg.parent.name}&apos;s.</p>
        ) : (
          <div className="pk-dialog-row">
            <Field label="On time within (0: none)">
              <QuantityInput label="On time within (0: none)" min="0" step={form.toleranceUnit === "days" ? "1" : "any"} value={form.tolerance}
                             onChange={(v) => setForm((f) => ({ ...f, tolerance: v }))} chars={4}
                             units={[{ value: "days", label: "days after" }, { value: "hours", label: hours ? "hours after, on the meter" : "hours after" }]} unit={form.toleranceUnit}
                             unitLabel="On time within: unit" onUnitChange={(v) => setForm((f) => ({ ...f, toleranceUnit: v }))} />
            </Field>
          </div>
        )}
        {!layer && pkg.subject?.kind === "position" && (
          <fieldset className="pkg-rules pkg-shut">
            <legend>Shutdown</legend>
            <Checkbox className="mt-mode" checked={form.shutdown} onChange={(e) => setForm((f) => ({ ...f, shutdown: e.target.checked }))}
                      label={<>Each visit is a shutdown: it takes {pkg.subject?.name || "the position"} off-line</>} />
            {form.shutdown && (
              <>
                <div className="pk-dialog-row">
                  <Field label="Off-line for">
                    <QuantityInput label="Off-line for" min="0" value={form.shutHours} suffix="h" placeholder="e.g. 72"
                                   onChange={(v) => setForm((f) => ({ ...f, shutHours: v }))} /></Field>
                  <Field label="Cost each shut" optional>
                    <QuantityInput label="Cost each shut" min="0" value={form.shutCost} suffix={workspaceCurrency()} chars={8}
                                   onChange={(v) => setForm((f) => ({ ...f, shutCost: v }))} /></Field>
                </div>
                <Checkbox className="mt-mode" checked={form.shutIdle} onChange={(e) => setForm((f) => ({ ...f, shutIdle: e.target.checked }))}
                          label="Items not worked on keep ageing during the shut" />
                <p className="text-muted">Its tasks are the work done at each shut. A repairable RBD on {pkg.subject?.name || "the position"} reads it as a planned outage.</p>
              </>
            )}
          </fieldset>
        )}
        <Field label="Each visit's call-out and setup, besides its tasks" optional>
          <QuantityInput label="Each visit's call-out and setup, besides its tasks" min="0" value={form.visitCost} suffix={workspaceCurrency()} chars={8}
                         onChange={(v) => setForm((f) => ({ ...f, visitCost: v }))} />
        </Field>
        <Field label="Trade (optional)" text={form.trade}><TextInput value={form.trade} maxLength={200} onChange={set("trade")} placeholder="e.g. Welder" /></Field>
        <Field label="Notes (optional)" text={form.notes} max={2000}>
          <TextArea rows={3} value={form.notes} maxLength={2000} onChange={set("notes")} />
        </Field>
        {pkg.tasks?.length > 0 && (
          <fieldset className="pkg-rules">
            <legend>On which visits</legend>
            {pkg.tasks.map((t) => {
              const r = form.rules[t.task_id] || { rule: "every", nth: "" };
              return (
                <div key={t.task_id} className="pkg-rule">
                  <span className="pkg-rule-name">{taskLabel(t, pkg.tasks)}</span>
                  <Select aria-label={`${taskLabel(t, pkg.tasks)}: on which visits`} value={r.rule}
                          onChange={(e) => setRule(t.task_id, { rule: e.target.value, nth: e.target.value === "nth" ? r.nth || "2" : "" })}>
                    <option value="every">Every visit</option>
                    <option value="nth">Every Nth visit</option>
                  </Select>
                  {r.rule === "nth" && (
                    <QuantityInput label={`${taskLabel(t, pkg.tasks)}: every how many visits`} min="2" max="100" step="1" chars={4}
                                   inputMode="numeric" value={r.nth} suffix="visits" onChange={(v) => setRule(t.task_id, { nth: v })} />
                  )}
                  {r.rule === "nth" && nthVisitsText(r.nth) && <span className="text-muted sm">{nthVisitsText(r.nth)}</span>}
                </div>
              );
            })}
          </fieldset>
        )}
        <p className="text-muted">Work orders already raised stay as they are; the change applies from the next one.</p>
        {(failed || (problem && !nothing)) && <p className="field-error" role="alert">{failed || problem}</p>}
        <div className="pkg-edit-actions actions items-stretch">
          <button type="submit" disabled={busy || !!problem || nothing}>{busy ? "Saving…" : "Save changes"}</button>
          <button type="button" className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
        </div>
      </form>
    </TablePane>
  );
}
