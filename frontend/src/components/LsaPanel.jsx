import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import PackageLayers from "./PackageLayers.jsx";
import PackageOverlap from "./PackageOverlap.jsx";
import VisitActions from "./VisitMoves.jsx";
import { visitHeldOn } from "../visitMoves.js";
import { coveredText, withCovered } from "../visitsMeet.js";
import PackageLimits from "./PackageLimits.jsx";
import Section from "./ui/Section.jsx";
import { CardHeader } from "./ui/Card.jsx";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import {
  addPackageTask, changePackage, createPackage, createPackages, getPackage, getTaskTable, listPackages, proposePackages,
  listTradeRates, removePackageTask,
} from "../api.js";
import { Field, fmtDate, today as workspaceToday } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { useSendOnce } from "./ui/useSendOnce.js";
import HowOften, { usePreview } from "./HowOften.jsx";
import CountsFrom from "./CountsFrom.jsx";
import { countsExample, countsOfTiming, timingOfCounts } from "../countsFrom.js";
import PackageParts from "./PackageParts.jsx";
import { CALENDAR, HOURS_PACKAGE_NOTE, cadenceOf, formFromPackage, howOftenProblem, packageBody, previewFor, stepChoices } from "../howOften.js";
import Chip from "./ui/Chip.jsx";
import MoreMenu from "./ui/MoreMenu.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { usePanelMenu } from "../panelMenu.js";
import {
  DEFAULT_TASK_COLUMNS, DEFAULT_TOLERANCE_DAYS, DEFAULT_VISIT_DAY, TASK_COLUMNS, WEEKDAYS, cadenceFor, cadenceWords, hoursCadenceFor, cellText, countTitle, dayName, freeTasks,
  intervalsText, packageMembers, packageNameFor, visitPlanText,
  kindText, lateText, lsaColumns, taskOnText, lsaCsv, lsaRollup, modeLine, nextSort, packageScope, parseSort, proposalBatch, proposalProblem, proposalRows,
  renameRow, rollupLines, labourYear, labourYearText, searchTasks, sortParam, sortTasks, tickAll, tickState, toggleRow, visitRuleText, nthVisitsText,
  MAINTENANCE_COLUMNS, costFoot, costWhere, maintenanceOrder, money, tasksHere,
} from "../lsaTab.js";
import { addedNote, leftOffText } from "../packageLimits.js";
import { missedText } from "../visitLate.js";
import { everyText } from "../rcmWorksheet.js";
import { costCellText } from "../taskCosts.js";
import { saveText } from "../sparesPlan.js";
import { exportFilename } from "../rcmImport.js";
import LsaTask from "./LsaTask.jsx";
import RbdTaskUses from "./RbdTaskUses.jsx";
import MaintenanceTask, { TradeRates } from "./MaintenanceTask.jsx";
import { PlusIcon } from "./LibRows.jsx";
import { EXPLORER_PANEL_TABS, isDesignRow } from "../explorerTabs.js";
import { ColumnChooser } from "./RcmWorksheet.jsx";
import "./RcmWorksheet.css";
import "./Outline.css";
import "../views/Maintenance.css";
import "./LsaPanel.css";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Loading from "./ui/Loading.jsx";
import { Checkbox, Radio, Select, TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { formatCount } from "../format.js";
import ListSearch from "./ListSearch.jsx";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Reason from "./ui/Reason.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";

// The LSA tab of the Explorer's panel (Assets › Explorer, ?tab=lsa; it was the
// Packages tab, and ?tab=packages still opens it. Derryn, 8–9 Nov 2026: the
// tree, and a table of every task below the row picked to search, sort and
// package from, with what each task needs: the logistic support analysis).
// One row per task on the picked position or place and everything inside it:
// position, failure mode (its function › functional failure under it), task,
// kind, interval, trade, next due, its package, then hours, people, tools,
// spares, consumables and method. A row opens that task's LSA in the tab
// (?task=, LsaTask.jsx, with a back link). The bar for the ticked tasks adds up
// what they need (labour by trade, tools, spares, consumables), as does a
// package's view. Formatted as the RCM table (RcmWorksheet.css), with the Columns
// chooser in the heading's "…". Search (?q=) and sort (?sort=, Shift-click a
// header for a second key) stay in the address. Tick tasks and the bar at the
// foot offers Package selected… (a new package with them, its cadence from
// their intervals) and Add to a package… (one already on this tree). A
// package's name opens it in the same tab (?package=, with a back link): its
// tasks, layers and ⋯ (Pause…, Resume, Retire…, Add tasks…). "Package the
// tasks…" in the heading's "…" drafts packages from every loose task here, as
// does "Package the tasks here…" on a row's own menu in the tree (it leads the
// menu on this tab: treeRowMenu.js lsaLead); the drafts open in the tab too
// (?packaging=<the row>, with a back link), never a dialog.
//
// On a product's design (Derryn, 9 Nov 2026: a design's maintenance programme
// and its logistic support are design outputs) the table is the same, less
// what only built assets have: no ticks, no packaging bar, no packages to open
// and no Next due or Package columns (the design's tasks are packaged into
// visits, and fall due, on the items built from it: one line says so). The
// foot adds up what every task shown needs. A task's LSA opens as on an asset.

const HELP = { guide: "lsa" };

// ?package= (a package open), ?task= (a task's LSA open) or ?packaging= (the
// row whose tasks are being packaged), kept in the address.
function useOpenParam(name) {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const set = (value) => {
    const next = new URLSearchParams(window.location.search);
    if (value) next.set(name, value);
    else next.delete(name);
    navigate(`${location.pathname}?${next}${location.hash}`, { replace: true, state: location.state });
  };
  return { open: params.get(name) || null, setOpen: set };
}

// What a set of tasks needs together, as label: text lines.
export function Rollup({ rollup, title, empty = null, labourLabel = "Labour", extra = [] }) {
  const lines = [...rollupLines(rollup, labourLabel), ...extra.filter((l) => l.text)];
  if (!lines.length) return empty;
  return (
    <div className="lsa-rollup" role="group" aria-label={title}>
      <span className="lsa-rollup-title">{title}</span>
      <dl>
        {lines.map((l) => (
          <div key={l.label} className="lsa-rollup-line"><dt>{l.label}</dt><dd>{l.text}</dd></div>
        ))}
      </dl>
    </div>
  );
}

const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

// `why`: the pause reason as text beside its chip (the package page says it in its Timing instead).
export function StatusChips({ pkg, today, why = true }) {
  const late = lateText(pkg, today);
  return (
    <>
      {late && <Chip tone="danger" className="pk-late">{late}</Chip>}
      {pkg.status === "paused" && (
        <Chip tone="warning">
          {pkg.pause?.until ? `Paused until ${fmtDate(pkg.pause.until)}` : "Paused, no return date"}
        </Chip>
      )}
      {/* Why, as text (PLN-RET-01: a hover tooltip can't be read on a phone). */}
      {why && pkg.status === "paused" && pkg.pause?.reason && <span className="text-muted sm pk-pause-why">{pkg.pause.reason}</span>}
      {pkg.status === "retired" && <Chip>Retired</Chip>}
      {pkg.flags?.includes("past_return_date") && <Chip tone="warning" title="Back by itself on its return date: Resume to acknowledge it">Back from pause</Chip>}
      {pkg.season && !pkg.in_season && <Chip title={pkg.season.text}>Out of season</Chip>}
    </>
  );
}

function WhenCell({ pkg }) {
  // Work management off (workManagement.js): the next planned visit only.
  const workOrders = useWorkManagementOn();
  const wo = workOrders ? pkg.open_work_order : null;
  return (
    <span className="pk-when">
      {wo ? (
        <Link to={`/maintenance/work-orders/${wo.id}`} onClick={(e) => e.stopPropagation()}
              title={`Work order #${wo.number} is open for the visit on ${fmtDate(visitHeldOn(wo))}`}>
          #{wo.number} · {fmtDate(visitHeldOn(wo))}
        </Link>
      ) : workOrders && pkg.owed_visit ? (
        <span title="Its day has passed and no work order was raised for it">
          {[`Visit of ${fmtDate(visitHeldOn(pkg.owed_visit))} still to do`, missedText(pkg.owed_visit)].filter(Boolean).join(" · ")}
        </span>
      ) : pkg.next_visit ? (
        <span title="The next visit">Next {fmtDate(pkg.next_visit)}</span>
      ) : pkg.after_pause ? (
        <span title="The first visit once it's back from its pause">Next {fmtDate(pkg.after_pause)}, after the pause</span>
      ) : <span className="text-muted sm">No visit due</span>}
    </span>
  );
}

// ---- dialogs ----------------------------------------------------------------------------

// Package the tasks…: drafts from the tasks here and below in no package, the
// longer cadences as layers on the shortest, visiting on the weekday picked.
// Drawn in the panel beside the tree, in place of the task table (never a
// dialog): the heading's "…" and the row's own menu on this tab both open it.
export function PackageTasks({ scope, where, onBack, onDone }) {
  const [weekday, setWeekday] = useState(DEFAULT_VISIT_DAY);
  const [tolerance, setTolerance] = useState(String(DEFAULT_TOLERANCE_DAYS));
  const [state, setState] = useState({ weekday: null, data: null, error: null });
  const [rows, setRows] = useState([]);
  useEffect(() => {
    let live = true;
    proposePackages(scope, weekday)
      .then((data) => { if (live) { setState({ weekday, data, error: null }); setRows(proposalRows(data.drafts)); } })
      .catch((e) => live && setState({ weekday, data: null, error: e.message }));
    return () => { live = false; };
  }, [scope, weekday]);
  const data = state.weekday === weekday ? state.data : null;
  const problem = data ? proposalProblem(rows) : "Loading…";
  const leftOut = data?.left_out || [];
  const can = !!data && !proposalProblem(rows);
  const send = useSendOnce(async () => {
    const out = await createPackages(proposalBatch(rows, { tolerance }));
    onDone(`Made ${plural(out.created.length, "package")}.`);
  }, can);
  // A refusal shows above the buttons, which a long list of drafts puts off screen.
  const refusal = useRef(null);
  useEffect(() => { if (send.error) refusal.current?.scrollIntoView?.({ block: "nearest" }); }, [send.error]);
  return (
    <div className="pk-view pk-packaging" role="region" aria-label="Package the tasks">
      <button type="button" className="link pk-back" onClick={onBack} disabled={send.busy}>← All tasks here</button>
      <CardHeader level={3} className="pk-view-head" title="Package the tasks" />
      <p className="text-muted">
        Groups the tasks {where} that aren&apos;t in a package by how often they&apos;re due and by trade, so each visit raises
        one work order. The longer ones go on some of the visits (the first {dayName(weekday)} of the month for a monthly task).
      </p>
      <div className="pk-dialog-row">
        <Field label="Visit day">
          <Select value={weekday} onChange={(e) => setWeekday(e.target.value)}>
            {WEEKDAYS.map((d) => <option key={d} value={d}>{dayName(d)}</option>)}
          </Select>
        </Field>
        <Field label="On time up to">
          <QuantityInput label="On time up to" min="0" max="366" step="1" inputMode="numeric" value={tolerance} onChange={setTolerance}
                         suffix="days after" chars={4} />
        </Field>
      </div>
      {state.error && <LoadFailed what="Couldn't load the proposals." error={state.error} />}
      {!data && !state.error && <Loading />}
      {data && rows.length === 0 && (
        <EmptyState inline>Nothing to package {where}: every task here that a package can take is in one already{data.already_in_packages ? ` (${plural(data.already_in_packages, "task")})` : ""}.</EmptyState>
      )}
      {data && rows.length > 0 && (
        <ul className="pk-proposal" aria-label="Packages to make">
          {rows.map((r) => (
            <li key={r.ref} className={"pk-prow" + (r.layerOf ? " pk-layer-row" : "")}>
              <Checkbox checked={r.ticked} aria-label={`Make ${r.name || r.draft.name}`}
                        onChange={(e) => setRows(toggleRow(rows, r.ref, e.target.checked))} />
              <div className="pk-prow-main">
                <TextInput size="compact" className="pk-name-input" value={r.name} aria-label={`Name of ${r.draft.name}`} maxLength={200}
                       onChange={(e) => setRows(renameRow(rows, r.ref, e.target.value))} />
                <span className="text-muted sm pk-sub" title={r.draft.tasks.map((t) => t.name).join(", ")}>
                  {[cadenceWords(r.draft), plural(r.draft.tasks.length, "task"), r.draft.trade || null,
                    r.layerOf ? `adds to ${rows.find((x) => x.ref === r.layerOf)?.name || "the visit above"}` : `at ${r.draft.area?.name}`]
                    .filter(Boolean).join(" · ")}
                </span>
                {r.draft.warnings?.map((w) => <span key={w} className="pk-warn">{w}</span>)}
              </div>
            </li>
          ))}
        </ul>
      )}
      {leftOut.length > 0 && (
        <details className="pk-left-out">
          <summary>{plural(leftOut.length, "task")} {leftOut.length === 1 ? "stays on its own" : "stay on their own"}</summary>
          <ul>{leftOut.map((t) => <li key={t.id}>{t.name} ({t.subject?.name}): {t.why}</li>)}</ul>
        </details>
      )}
      {data && rows.length > 0 && problem && <InlineError>{problem}</InlineError>}
      {send.error && <Callout tone="danger" ref={refusal}>{send.error}</Callout>}
      <div className="pk-packaging-foot actions items-stretch">
        <button type="button" onClick={send.submit} disabled={send.busy || !can} aria-busy={send.busy || undefined}>
          {send.busy ? "Making…" : data && rows.some((r) => r.ticked) ? `Make ${plural(rows.filter((r) => r.ticked).length, "package")}` : "Make packages"}
        </button>
        <button type="button" className="secondary" onClick={onBack} disabled={send.busy}>Cancel</button>
      </div>
    </div>
  );
}


// Package selected… (and Add a package…, with no tasks): a new package on the
// picked position or place, with the tasks ticked; its cadence starts from
// their commonest interval.
// Overdue tasks going into a package stay overdue until done: the package's first visit
// doesn't make them on time.
export function overdueNote(n) {
  return `${n === 1 ? "1 of these is" : `${n} of these are`} overdue. ${n === 1 ? "It stays" : "They stay"} overdue, from ` +
    `${n === 1 ? "its" : "their"} own due date, until done: the package's first visit doesn't reset that. ` +
    "To do them sooner, raise the visit now from the package's page.";
}

// `Frame`: the form's frame, a dialog (FormModal) on the LSA tab; the Explorer's Maintenance tab
// gives its table pane's (TaskTreeTable.jsx PaneForm). `named`: start with a name for it from its
// interval ("50 h service"). The tasks whose interval is a whole multiple of the one chosen go on
// every Nth visit (packageMembers), and the form says so whenever the intervals differ.
export function AddPackageDialog({ scope, where, tasks = [], onClose, onDone, Frame = FormModal, named = false }) {
  // Tasks by operating hours make a package by hours (a 50 h service); calendar tasks a calendar one.
  const byHours = useMemo(() => hoursCadenceFor(tasks), [tasks]);
  const mixedKinds = !byHours && tasks.some((t) => t.unit === "hours");
  const start = useMemo(() => byHours || cadenceFor(tasks), [byHours, tasks]);
  // A new empty package on a position may go by its hour meter too.
  const units = byHours ? ["hours"] : tasks.length || !scope?.position_id ? CALENDAR : [...CALENDAR, "hours"];
  const trades = [...new Set(tasks.map((t) => t.trade).filter(Boolean))];
  const [name, setName] = useState(() => (named && tasks.length ? packageNameFor(start.every, start.unit) : ""));
  const [timing, setTiming] = useState("fixed");
  // Weekly visits on the visit day; monthly ones on the first of that weekday.
  const [how, setHow] = useState(() => {
    const visitDay = dayName(DEFAULT_VISIT_DAY);
    const plain = formFromPackage({ cadence: { every: start.every, unit: start.unit } });
    const step = `${start.unit}:${start.every}`;
    if (!["weeks", "months"].includes(start.unit) || stepChoices(null).every(([v]) => v !== step)) return plain;
    return { ...plain, weekday: visitDay, ...formFromPackage({ cadence: { every: start.every, unit: start.unit, weekday: visitDay,
      ...(start.unit === "months" ? { nth: 1 } : {}) } }) };
  });
  const hours = how.unit === "hours";
  const [trade, setTrade] = useState(trades.length === 1 ? trades[0] : "");
  const [tolerance, setTolerance] = useState(String(DEFAULT_TOLERANCE_DAYS));
  const fixed = timing === "fixed";
  const problem = mixedKinds
    ? "Tasks by operating hours and calendar tasks go in separate packages: choose one kind."
    : howOftenProblem(how, { wholeOnly: true });
  const ok = name.trim() && !problem;
  const today = workspaceToday();
  // The next dates, from the server (a package by hours: from its meter, said in words).
  const preview = problem || hours ? null : previewFor(fixed ? how : { ...how, ...cadenceOf(how), type: "interval" },
    { from: today, anchor: today, fixed });
  const step = cadenceOf(how);
  const dates = usePreview(preview);
  const submit = async () => {
    const { clear_pattern: _none, ...cadence } = packageBody(fixed && !hours ? how : { ...how, ...cadenceOf(how), type: "interval" });
    const body = {
      ...scope, name: name.trim(), timing, ...cadence, trade: trade.trim(),
      ...(tolerance !== "" && Number(tolerance) > 0 ? { tolerance: Math.round(Number(tolerance)), tolerance_unit: "days" } : {}),
      ...(tasks.length ? { tasks: packageMembers(tasks, step.every, step.unit) } : {}),
    };
    const made = await createPackage(body);
    const late = addedNote(made, tasks.map((t) => t.id));
    onDone(tasks.length ? `Made ${made.name} with ${plural(tasks.length, "task")}.${late ? ` ${late}` : ""}`
      : `Made ${made.name}. Add its tasks from its ⋯.`, made.id);
  };
  const differ = intervalsText(tasks);
  const plan = problem ? "" : visitPlanText(tasks, step.every, step.unit);
  return (
    <Frame title={tasks.length ? `Package ${plural(tasks.length, "task")}` : "Add a package"} submitLabel={tasks.length ? "Make package" : "Add package"}
           canSubmit={!!ok} onClose={onClose} onSubmit={submit}>
      <p className="text-muted">
        {tasks.length
          ? <>A package {where}, done on one visit: {tasks.map(taskOnText).join(", ")}.{byHours && !differ
            ? " By operating hours: a task at a whole multiple of the interval goes on every Nth visit (a 100 h task on every second 50 h service)." : ""}</>
          : <>A package {where}: the tasks done together on one visit. Add its tasks after.</>}
      </p>
      {differ && (
        <p className="text-muted mt-pk-differ" role="note">
          Their intervals differ: {differ}. The visit goes by the interval below{byHours ? " (the shortest to start with)" : ""}: a task at a whole
          multiple of it comes on every Nth visit, and any other task on every visit. {plan}
        </p>
      )}
      {tasks.some((t) => t.overdue) && (
        <p className="maint-overdue" role="status">
          {overdueNote(tasks.filter((t) => t.overdue).length)}
        </p>
      )}
      <Field label="Name" text={name}><TextInput autoFocus value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="e.g. Weekly inspection" /></Field>
      <fieldset className="mt-how">
        <legend>How often</legend>
        <HowOften value={how} onChange={setHow} units={units} patterns={fixed && !hours} problem={problem} preview={preview}
                  datesNote={hours ? HOURS_PACKAGE_NOTE : ""} />
      </fieldset>
      <CountsFrom value={countsOfTiming(timing)} onChange={(v) => setTiming(timingOfCounts(v))}
                  example={problem ? "" : countsExample({ value: countsOfTiming(timing), every: step.every, unit: step.unit, today, planned: dates.dates })} />
      <div className="pk-dialog-row">
        <Field label="Trade" optional text={trade}><TextInput value={trade} maxLength={200} onChange={(e) => setTrade(e.target.value)} placeholder="e.g. Welder" /></Field>
        <Field label="On time up to">
          <QuantityInput label="On time up to" min="0" step="1" inputMode="numeric" value={tolerance} onChange={setTolerance} suffix="days after" chars={4} />
        </Field>
      </div>
    </Frame>
  );
}

export function PauseDialog({ pkg, onClose, onDone }) {
  const [reason, setReason] = useState("");
  const [until, setUntil] = useState("");
  const [full, setFull] = useState(true);
  return (
    <FormModal title={`Pause ${pkg.name}`} submitLabel="Pause" canSubmit={!!reason.trim()} missing={reason.trim() ? null : "Say why it's paused."} onClose={onClose}
               onSubmit={async () => onDone(await changePackage(pkg.id, "pause", { reason: reason.trim(), until: until || null, full_visit: full }), "Paused.")}>
      <p className="text-muted">While it&apos;s paused it raises no work orders and its tasks aren&apos;t overdue. It comes back by itself on the return date.</p>
      <Field label="Why" text={reason}><TextInput autoFocus value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Plant shut down for overhaul" /></Field>
      <Field label="Back on (leave blank if not known)"><DateInput value={until} onChange={(e) => setUntil(e.target.value)} /></Field>
      <Checkbox className="pk-check" checked={full} onChange={(e) => setFull(e.target.checked)} label="The first visit back does everything missed while paused" />
    </FormModal>
  );
}

export function RetireDialog({ pkg, onClose, onDone }) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title={`Retire ${pkg.name}?`} submitLabel="Retire" danger onClose={onClose}
               onSubmit={async () => onDone(await changePackage(pkg.id, "retire", { reason: reason.trim() }), "Retired.")}>
      <p>Its tasks go back to being raised on their own{pkg.layers?.length ? `, and its ${plural(pkg.layers.length, "layer")} retire with it` : ""}. It stays in the history and can be restored.</p>
      <Field label="Why" optional text={reason}><TextInput value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} /></Field>
    </FormModal>
  );
}

// "Every Nth visit" with no N yet, or one that isn't every 2nd or more.
const nthMissing = (rule, nth) => (rule === "every" || Number(nth) >= 2 ? null : "Give N as 2 or more: 2 is every second visit.");

// Add tasks…: the tasks on its asset (a location package: at it) that are in no package.
function AddTasksDialog({ pkg, onClose, onDone }) {
  const [tasks, setTasks] = useState(null);
  const [error, setError] = useState(null);
  const [picked, setPicked] = useState(() => new Set());
  const [rule, setRule] = useState("every");
  const [nth, setNth] = useState("4");
  // A package on a position takes any task on its asset (it then lives where its tasks meet); one
  // on a location, the tasks at it.
  const subject = pkg.subject?.kind === "location" ? pkg.subject : pkg.asset || pkg.subject;
  useEffect(() => {
    let live = true;
    const scope = subject?.kind === "location" ? { location_id: subject.id } : { position_id: subject?.id };
    proposePackages(scope).then((p) => live && setTasks(freeTasks(p, pkg))).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [subject?.id, subject?.kind]);
  const flip = (id) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const submit = async () => {
    let last = null;
    for (const id of picked) {
      last = await addPackageTask(pkg.id, { task_id: id, visit_rule: rule, ...(rule === "nth" ? { every_nth: Number(nth) } : {}) });
    }
    onDone(last, [`Added ${plural(picked.size, "task")}.`, addedNote(last, picked)].filter(Boolean).join(" "));
  };
  const missing = picked.size > 0 ? nthMissing(rule, nth) : error ? "Its tasks didn't load. Close this and open it again."
    : !tasks ? "Reading the tasks…" : tasks.length ? "Tick the tasks to add." : "There's no task left to add.";
  return (
    <FormModal title={`Add tasks to ${pkg.name}`} submitLabel={picked.size ? `Add ${plural(picked.size, "task")}` : "Add tasks"}
               canSubmit={!missing} missing={missing} onClose={onClose} onSubmit={submit}>
      {error && <LoadFailed what="Couldn't load the tasks." error={error} />}
      {!tasks && !error && <Loading />}
      {tasks && tasks.length === 0 && <EmptyState inline>Every task at {subject?.name || "its position"} and below is in a package already, or stays on its own.</EmptyState>}
      {tasks && tasks.length > 0 && (
        <ul className="pk-pick">
          {tasks.map((t) => (
            <li key={t.id}>
              <Checkbox className="pk-check" checked={picked.has(t.id)} onChange={() => flip(t.id)}
                        label={<>{t.name} <span className="text-muted sm">· {[t.subject?.within, t.subject?.name].filter(Boolean).join(" › ")} · {everyText(t)}</span></>} />
            </li>
          ))}
        </ul>
      )}
      <div className="pk-dialog-row">
        <Field label="On">
          <Select value={rule} onChange={(e) => setRule(e.target.value)}>
            <option value="every">Every visit</option>
            <option value="nth">Every Nth visit</option>
          </Select>
        </Field>
        {rule === "nth" && <Field label="N" help={nthVisitsText(nth) || undefined}><QuantityInput label="N" min="2" max="100" step="1" inputMode="numeric" value={nth} onChange={setNth} suffix="visits" chars={4} /></Field>}
      </div>
    </FormModal>
  );
}

// Add to a package…: the packages on this tree; the ticked tasks join the one picked.
function AddToPackageDialog({ scope, tasks, onClose, onDone }) {
  const [list, setList] = useState(null);
  const [error, setError] = useState(null);
  const [pick, setPick] = useState(null);
  const [rule, setRule] = useState("every");
  const [nth, setNth] = useState("4");
  useEffect(() => {
    let live = true;
    listPackages(scope).then((d) => live && setList(d.packages.filter((p) => p.status !== "retired")))
      .catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [scope]);
  const submit = async () => {
    let last = null;
    for (const t of tasks) {
      last = await addPackageTask(pick, { task_id: t.id, visit_rule: rule, ...(rule === "nth" ? { every_nth: Number(nth) } : {}) });
    }
    onDone([`Added ${plural(tasks.length, "task")} to ${list.find((p) => p.id === pick)?.name || "the package"}.`,
      addedNote(last, tasks.map((t) => t.id))].filter(Boolean).join(" "));
  };
  const missing = pick ? nthMissing(rule, nth) : error ? "The packages didn't load. Close this and open it again."
    : !list ? "Reading the packages…" : list.length ? "Pick a package." : "Make a package first.";
  return (
    <FormModal title={`Add ${plural(tasks.length, "task")} to a package`} submitLabel="Add" pendingLabel="Adding…"
               canSubmit={!missing} missing={missing} onClose={onClose} onSubmit={submit}>
      {error && <LoadFailed what="Couldn't load the packages." error={error} />}
      {tasks.some((t) => t.overdue) && <p className="maint-overdue" role="status">{overdueNote(tasks.filter((t) => t.overdue).length)}</p>}
      {!list && !error && <Loading />}
      {list && list.length === 0 && <EmptyState inline>No packages on this part of the tree yet: use Package selected… to make one.</EmptyState>}
      {list && list.length > 0 && (
        <ul className="pk-pick" role="radiogroup" aria-label="Packages">
          {list.map((p) => (
            <li key={p.id}>
              <Radio className="pk-check" name="pk-target" checked={pick === p.id} onChange={() => setPick(p.id)}
                     label={<>{p.parent ? "↳ " : ""}{p.name} <span className="text-muted sm">· {cadenceWords(p)}{p.trade ? ` · ${p.trade}` : ""} · {plural(p.task_count, "task")}</span></>} />
            </li>
          ))}
        </ul>
      )}
      <div className="pk-dialog-row">
        <Field label="On">
          <Select value={rule} onChange={(e) => setRule(e.target.value)}>
            <option value="every">Every visit</option>
            <option value="nth">Every Nth visit</option>
          </Select>
        </Field>
        {rule === "nth" && <Field label="N" help={nthVisitsText(nth) || undefined}><QuantityInput label="N" min="2" max="100" step="1" inputMode="numeric" value={nth} onChange={setNth} suffix="visits" chars={4} /></Field>}
      </div>
    </FormModal>
  );
}

// ---- the packages here (panel tabs: Maintenance › Packages) -------------------------------

// The work packages on this part of the tree (tasks done together on one visit): name, how often,
// trade, how many tasks and whether it's paused. A name opens the package in the tab (?package=),
// its back link coming here again. Packages are made from the What it needs view (tick tasks).
function PackagesHere({ scope, where, onOpen, version }) {
  const workOrders = useWorkManagementOn();
  const [state, setState] = useState({ data: null, error: null });
  useEffect(() => {
    let live = true;
    listPackages(scope).then((d) => live && setState({ data: d.packages.filter((p) => p.status !== "retired"), error: null }))
      .catch((e) => live && setState({ data: null, error: e.message }));
    return () => { live = false; };
  }, [scope, version]);
  const list = state.data;
  return (
    <div className="td-tab-page pk-panel rw">
      <p className="text-muted pk-purpose">The work packages {where} and below: tasks done together on one visit{workOrders ? ", each visit one work order" : ""}. To make one, tick tasks in What it needs and package them.</p>
      {state.error && <LoadFailed what="Couldn't load the packages." error={state.error} />}
      {!list && !state.error && <Loading card />}
      {list && list.length === 0 && <EmptyState body="No packages here yet. Tick the tasks done on the same visit in What it needs, then Package selected…." />}
      {list && list.length > 0 && (
        <div className="maint-scroll">
          <table className="table">
            <thead><tr><th>Package</th><th>How often</th><th>Trade</th><th>Tasks</th><th>Status</th></tr></thead>
            <tbody>
              {list.map((p) => (
                <tr key={p.id}>
                  <td><button type="button" className="link" onClick={() => onOpen(p.id)}>{p.parent ? "↳ " : ""}{p.name}</button></td>
                  <td>{cadenceWords(p)}</td>
                  <td>{p.trade || "—"}</td>
                  <td>{p.task_count}</td>
                  <td>{p.status === "paused" ? "Paused" : "Active"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

// ---- one package --------------------------------------------------------------------------

// `at`: where it's shown (the Maintenance tab: the meeting point of its tasks), in place of the
// position it was made on; `where`: a line saying why it's there.
// `onTask(taskId)`: a member's name is a link that picks the task in the tree (the Explorer's
// Maintenance tab, where the package's row has nothing under it); without it, a plain name.
export function PackageView({ id, today, onBack = null, onOpen, onChanged, onTask = null, headingRef = null, at = null, where = "" }) {
  const confirm = useConfirm();
  const viewOnly = useViewOnly();
  const [state, setState] = useState({ id: null, pkg: null, error: null });
  const [modal, setModal] = useState(null);
  const [said, setSaid] = useState(null);
  const load = useCallback(() => {
    let live = true;
    getPackage(id).then((pkg) => live && setState({ id, pkg, error: null })).catch((e) => live && setState({ id, pkg: null, error: e.message }));
    return () => { live = false; };
  }, [id]);
  useEffect(() => load(), [load]);
  const pkg = state.id === id ? state.pkg : null;
  const done = (fresh, text) => {
    setModal(null);
    if (fresh?.id === id) setState({ id, pkg: fresh, error: null });
    else load();
    setSaid(text || null);
    onChanged();
  };
  // "When visits meet" saved a change: the fresh package here, its parent told (the Tasks table and
  // the Strategy view read the links again).
  const overlapSaved = (fresh) => {
    if (fresh?.id === id) setState({ id, pkg: fresh, error: null });
    else load();
    onChanged();
  };
  const run = async (fn, text) => {
    try {
      done(await fn(), text);
    } catch (e) {
      setSaid(e.message);
    }
  };
  const back = onBack ? <button type="button" className="link pk-back" onClick={onBack}>← All packages here</button> : null;
  if (state.error && state.id === id) return <div>{back}<LoadFailed what="Couldn't load the package." error={state.error} /></div>;
  if (!pkg) return <div>{back}<Loading /></div>;
  const live = pkg.status !== "retired";
  const menu = viewOnly ? [] : [
    pkg.status === "active" && !pkg.flags?.includes("past_return_date") && { id: "pause", label: "Pause…", onSelect: () => setModal("pause") },
    (pkg.status === "paused" || pkg.flags?.includes("past_return_date")) && { id: "resume", label: "Resume", onSelect: () => run(() => changePackage(pkg.id, "resume"), "Resumed.") },
    live && { id: "add", label: "Add tasks…", onSelect: () => setModal("add") },
    live && { id: "retire", label: "Retire…", danger: true, onSelect: () => setModal("retire"), disabled: !!pkg.open_work_order, reason: pkg.open_work_order ? `Close or cancel work order #${pkg.open_work_order.number} first` : undefined },
    !live && { id: "restore", label: "Restore", onSelect: () => run(() => changePackage(pkg.id, "restore"), "Restored.") },
  ].filter(Boolean);
  const remove = async (t) => {
    const ok = await confirm({
      title: "Take this task out?", body: `“${t.name}” is raised on its own again, by its own interval.`,
      confirmLabel: "Take it out", pendingLabel: "Taking out…", failedWhat: "take it out",
      run: () => removePackageTask(pkg.id, t.task_id).then((fresh) => { done(fresh, `Took ${t.name} out.`); return true; }),
    });
    return ok;
  };
  const tol = pkg.tolerance?.amount ? `on time up to ${plural(pkg.tolerance.amount, pkg.tolerance.unit === "hours" ? "hour" : "day")} after` : null;
  return (
    <div className="pk-view">
      {back}
      <CardHeader level={3} className="pk-view-head" title={pkg.name} headingRef={headingRef}
                  subtitle={<>
                    {[cadenceWords(pkg), pkg.parent ? `on ${pkg.parent.name}'s visits` : (at || pkg.subject?.name) && `at ${at || pkg.subject.name}`, pkg.trade, tol].filter(Boolean).join(" · ")}
                    {where && <span className="pk-sub" title="Worked out from where its tasks are: add or take out a task and it moves">{where}</span>}
                  </>}
                  actions={menu.length > 0 ? <MoreMenu label={`Actions for ${pkg.name}`} items={menu} /> : null} />
      <div className="pk-chips"><StatusChips pkg={pkg} today={today} /><WhenCell pkg={pkg} /></div>
      {pkg.parent && <p className="text-muted">A layer: its tasks go on <button type="button" className="link" onClick={() => onOpen(pkg.parent.id)}>{pkg.parent.name}</button>&apos;s work order on the days it visits.</p>}
      {said && <p className="text-muted" role="status">{said}</p>}
      {(pkg.open_work_order || pkg.owed_visit)?.by_meter && <p className="text-muted">{(pkg.open_work_order || pkg.owed_visit).by_meter.text}</p>}
      <PackageLimits pkg={pkg} tasks={pkg.tasks} live={live} onChanged={done} />
      <Section headingLevel={4} title="Tasks" count={pkg.tasks.length}>
        {pkg.tasks.length === 0 ? (
          <EmptyState inline>No tasks in it yet. {live && !viewOnly ? <button type="button" className="link" onClick={() => setModal("add")}>Add tasks…</button> : null}</EmptyState>
        ) : (
          <ul className="pk-members">
            {pkg.tasks.map((t) => (
              <li key={t.task_id} className="pk-member">
                <div className="pk-member-main">
                  {onTask
                    ? <button type="button" className="link pk-member-name" onClick={() => onTask(t.task_id)} title={`Show ${t.name} in the tree, under ${t.subject?.name || "its position"}`}>{t.name}</button>
                    : <span className="pk-member-name">{t.name}</span>}
                  <span className="text-muted sm pk-sub">
                    {[t.subject?.name, visitRuleText(t), t.suppresses?.length ? `covers ${t.suppresses.map((s) => s.name).join(", ")}` : null,
                      t.next_due ? (t.left_off ? leftOffText(t) : `next ${fmtDate(t.next_due)}`) : null].filter(Boolean).join(" · ")}
                  </span>
                </div>
                <span className="pk-chips">
                  {t.owed && <Chip tone="warning">Owed</Chip>}
                  {t.retired && <Chip>Retired</Chip>}
                </span>
                {live && !viewOnly && <MoreMenu label={`Actions for ${t.name}`} items={[{ id: "remove", label: "Remove from package…", danger: true, onSelect: () => remove(t) }]} />}
              </li>
            ))}
          </ul>
        )}
      </Section>
      {pkg.layers?.length > 0 && (
        <Section headingLevel={4} title="Layers" count={pkg.layers.length}>
          <ul className="pk-members">
            {pkg.layers.map((l) => (
              <li key={l.id} className="pk-member"><button type="button" className="link" onClick={() => onOpen(l.id)}>{l.name}</button></li>
            ))}
          </ul>
        </Section>
      )}
      <PackageOverlap pane pkg={pkg} onChanged={overlapSaved} onOpen={onOpen} />
      <PackageLayers pkg={pkg} />
      <Rollup rollup={pkg.rollup} title="Each visit needs"
              empty={pkg.tasks.length ? <EmptyState inline>No labour, tools or spares set on its tasks yet: open a task on the table to add them.</EmptyState> : null} />
      {live && pkg.tasks.length > 0 && <PackageParts packageId={pkg.id} />}
      {pkg.status === "active" && !pkg.parent && (
        <VisitActions targetId={pkg.id} settings stamp={`${pkg.next_visit}:${pkg.open_work_order?.id}:${pkg.open_work_order?.moved_to}`}
                      onChanged={(text) => done(null, text)} />
      )}
      {pkg.next_visits?.length > 0 && (
        <p className="text-muted">Next visits: {withCovered(pkg).map((v) => `${fmtDate(v.on)} (${v.covered ? coveredText(v.covered, v.on) : plural(v.tasks, "task")})`).join(", ")}</p>
      )}
      {modal === "pause" && <PauseDialog pkg={pkg} onClose={() => setModal(null)} onDone={done} />}
      {modal === "retire" && <RetireDialog pkg={pkg} onClose={() => setModal(null)} onDone={done} />}
      {modal === "add" && <AddTasksDialog pkg={pkg} onClose={() => setModal(null)} onDone={done} />}
    </div>
  );
}

// ---- the tab: every task here and below, as a table --------------------------------

// Each variant keeps its own columns: the LSA tab every column, the Maintenance tab the
// planning ones (MAINTENANCE_COLUMNS) until changed.
const COLS_KEY = { lsa: "reliafy.lsa.columns", maintenance: "reliafy.maintenance.columns" };
// The LSA tab's usual columns are as they were; From and Cost each time are in its chooser.
const USUAL_COLS = { lsa: DEFAULT_TASK_COLUMNS.filter((id) => id !== "from" && id !== "cost"), maintenance: MAINTENANCE_COLUMNS };
function readCols(variant) {
  try {
    const got = JSON.parse(localStorage.getItem(COLS_KEY[variant]) || "null");
    if (Array.isArray(got) && got.length) return DEFAULT_TASK_COLUMNS.filter((id) => got.includes(id));
  } catch { /* storage blocked: the usual columns */ }
  return USUAL_COLS[variant];
}
function saveCols(variant, cols) {
  try { localStorage.setItem(COLS_KEY[variant], JSON.stringify(cols)); } catch { /* not kept */ }
}

// ?q= and ?sort= (with ?package=, the package open), kept in the address.
// Each change starts from the address as it is when it's written, not as it
// was when the change was made: the search box writes a moment after typing
// stops, and a sort clicked meanwhile must not be undone by it.
function useTableQuery() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const set = (changes) => {
    const next = new URLSearchParams(window.location.search);
    for (const [k, v] of Object.entries(changes)) if (v) next.set(k, v); else next.delete(k);
    navigate(`${location.pathname}?${next}${location.hash}`, { replace: true, state: location.state });
  };
  return {
    q: params.get("q") || "", setQ: (v) => set({ q: v }),
    sort: parseSort(params.get("sort")), setSort: (keys) => set({ sort: sortParam(keys) }),
  };
}

function TaskCell({ t, col, onPackage, onTask, maint = false }) {
  if (col === "cost") {
    const c = t.cost;
    if (c?.amount == null) return <span className="rw-blank" title={costWhere(c)}>Not set</span>;
    return (
      <span className="rw-txt pk-num" title={`${money(c.amount)} each time. ${costWhere(c)}`}>
        {costCellText(c, money)}
      </span>
    );
  }
  if (col === "mode") {
    const m = t.modes?.[0];
    if (!m) return <span className="rw-blank">No failure mode</span>;
    const more = t.modes.length - 1;
    return (
      <span className="pk-two" title={[m.text, modeLine(m)].filter(Boolean).join("\n")}>
        <span className="rw-txt">{m.text}{more > 0 ? <span className="rw-sum text-muted xs"> +{more}</span> : null}</span>
        {modeLine(m) && <span className="rw-sum text-muted xs">{modeLine(m)}</span>}
      </span>
    );
  }
  if (col === "kind") {
    const text = kindText(t);
    return text ? <Chip tone={t.on_event ? "neutral" : "accent"} className="pk-kind" title={text}>{text}</Chip> : null;
  }
  if (col === "due") {
    if (!t.next_due) return null;
    const why = [t.overdue ? "Overdue" : null, t.due_basis].filter(Boolean).join(". ");
    return <span className={t.overdue ? "pk-overdue" : undefined} title={why || undefined}>{fmtDate(t.next_due)}</span>;
  }
  if (col === "package") {
    if (t.package) {
      return <button type="button" className="link pk-pkg-link" onClick={() => onPackage(t.package.id)} title={`Open ${t.package.name}`}>{t.package.name}</button>;
    }
    return t.why_not ? <span className="rw-sum text-muted xs" title={`Stays on its own: ${t.why_not}`}>On its own</span> : null;
  }
  if (col === "task") {
    return <button type="button" className="link pk-task-link" onClick={() => onTask(t.id)} title={maint ? `Open ${t.name}` : `Open what ${t.name} needs`}>{t.name}</button>;
  }
  const text = cellText(t, col);
  const counted = countTitle(t, col);
  return <span className={"rw-txt" + (TASK_COLUMNS.find((c) => c.id === col)?.num ? " pk-num" : "")} title={counted || text}>{text}</span>;
}

const TICK_W = 36;

// variant "maintenance": the Explorer's Maintenance tab (Derryn, 12 Nov 2026: "all maintenance
// tasks … from RCM or just added directly … the costs per task"). The same table and its search,
// sort, columns and CSV, with the planning columns first (MAINTENANCE_COLUMNS: From and Cost each
// time among them), the row's own tasks unless "Include what's inside" is ticked (?below=1), no
// ticks or packaging (the LSA tab packages), "Add task" in its bar (?addtask=<the row>) and a task
// opening as its own pane (?mtask=, MaintenanceTask.jsx) rather than its LSA. "Trade rates…" in the
// heading's "…" (?rates=1) prices every task's labour.
export default function LsaPanel({ row, today, onMenu = null, variant = "lsa" }) {
  const viewOnly = useViewOnly();
  const workManagementHere = useWorkManagementOn();
  const maint = variant === "maintenance";
  const open = useOpenParam("package");
  const taskOpen = useOpenParam(maint ? "mtask" : "task");
  const adding = useOpenParam("addtask");
  const ratesOpen = useOpenParam("rates");
  // No forecast or spares views here (Derryn, 23 Nov 2026): an old ?mview=forecast or spares opens
  // the left menu's Spares forecast (explorerTabs.js forecastRedirect).
  const viewParam = useOpenParam("mview");
  // Held here as well as in the address, so the box answers at once.
  const belowParam = useOpenParam("below");
  const [belowOn, setBelowOn] = useState(belowParam.open === "1");
  const below = !maint || belowOn;
  const showBelow = (on) => { setBelowOn(on); belowParam.setOpen(on ? "1" : null); };
  // The row whose tasks are being packaged: only this row's (another row picked shows its table).
  const packaging = useOpenParam("packaging");
  const tq = useTableQuery();
  const scope = useMemo(() => packageScope(row), [row]);
  const [state, setState] = useState({ key: null, data: null, error: null });
  const [picked, setPicked] = useState(() => new Set());
  const [modal, setModal] = useState(null);
  const [said, setSaid] = useState(null);
  const [version, setVersion] = useState(0);
  const [cols, setColsState] = useState(() => readCols(variant));
  // The trade rates, to price the labour a year (none: hours only).
  const [rates, setRates] = useState([]);
  useEffect(() => {
    let live = true;
    listTradeRates().then((d) => live && setRates(d.rates || [])).catch(() => {});
    return () => { live = false; };
  }, [version]);
  const [colsOpen, setColsOpen] = useState(false);
  const [query, setQuery] = useState(tq.q);
  const key = `${row.key}:${version}`;
  useEffect(() => {
    if (!scope) return undefined;
    let live = true;
    getTaskTable(scope)
      .then((data) => live && setState({ key, data, error: null }))
      .catch((e) => live && setState({ key, data: null, error: e.message }));
    return () => { live = false; };
  }, [scope, key]);
  // A new row picked: nothing ticked.
  useEffect(() => { setPicked(new Set()); }, [row.key]);
  // The search box writes the address a moment after typing stops.
  useEffect(() => {
    if (query === tq.q) return undefined;
    const t = setTimeout(() => tq.setQ(query), 250);
    return () => clearTimeout(t);
  }, [query]); // eslint-disable-line react-hooks/exhaustive-deps
  const data = state.key === key ? state.data : null;
  const all = useMemo(() => (data?.tasks ? tasksHere(data.tasks, row.key, below) : null), [data, row.key, below]);
  const shown = useMemo(() => all && sortTasks(searchTasks(all, query), tq.sort), [all, query, tq.sort]);
  const design = isDesignRow(row);
  // No ticks or packaging bar: a design's (packaged on the built items), the Maintenance tab's, and view only.
  const plain = design || maint || !!viewOnly;
  const offered = lsaColumns({ design, workManagement: workManagementHere });
  // The row's own tasks alone are all on it: no Position column.
  const chosenCols = offered.filter((c) => cols.includes(c.id) && (below || c.id !== "position"));
  const columns = maint ? maintenanceOrder(chosenCols) : chosenCols;
  const tickW = plain ? 0 : TICK_W;
  const total = tickW + columns.reduce((n, c) => n + c.width, 0);
  const refresh = () => setVersion((v) => v + 1);
  // A design's chooser lists fewer columns: the ones it leaves out keep their state for assets.
  const setCols = (next) => {
    const kept = cols.filter((id) => !offered.some((c) => c.id === id));
    const merged = DEFAULT_TASK_COLUMNS.filter((id) => next.includes(id) || kept.includes(id));
    setColsState(merged);
    saveCols(variant, merged);
  };
  const chosen = all ? all.filter((t) => picked.has(t.id)) : [];
  const where = `at ${row.ref.name || "this row"}`;
  usePanelMenu(onMenu, [
    ...(maint && !viewOnly ? [{ id: "mt-add", label: "Add task…", onSelect: () => adding.setOpen(row.key) }] : []),
    { id: "pkg-cols", label: "Columns…", onSelect: () => setColsOpen(true) },
    ...(maint && !viewOnly ? [{ id: "mt-rates", label: "Trade rates…", title: "The hourly rate of each trade: it prices every task's labour", onSelect: () => ratesOpen.setOpen("1") }] : []),
    { id: "lsa-csv", label: "Export CSV", disabled: !all?.length, title: all?.length ? "The table with every column, for Excel" : "No tasks to export",
      onSelect: () => saveText(lsaCsv(shown || all), exportFilename(row.ref.name, { what: maint ? "Maintenance" : "LSA" })) },
    ...(plain ? [] : [
      { id: "pkg-propose", label: "Package the tasks…", onSelect: () => packaging.setOpen(row.key), title: "Drafts packages from every task here not in one, by how often and by trade" },
      { id: "pkg-new", label: "Add a package…", onSelect: () => setModal("new") },
    ]),
  ]);
  if (!scope) return null;
  const done = (text) => { setModal(null); setSaid(text); setPicked(new Set()); refresh(); };
  if (maint && (adding.open === row.key || taskOpen.open)) {
    const close = () => { adding.setOpen(null); taskOpen.setOpen(null); };
    return (
      <div className="td-tab-page pk-panel">
        <MaintenanceTask row={row} taskId={adding.open === row.key ? null : taskOpen.open} onBack={close}
                         onDone={(text) => { close(); done(text); }} />
      </div>
    );
  }
  if (maint && ratesOpen.open) {
    return (
      <div className="td-tab-page pk-panel">
        <TradeRates onBack={() => ratesOpen.setOpen(null)} onChanged={refresh} />
      </div>
    );
  }
  if (packaging.open === row.key && !plain) {
    return (
      <div className="td-tab-page pk-panel">
        <PackageTasks scope={scope} where={`${where} and below`} onBack={() => packaging.setOpen(null)}
                      onDone={(text) => { packaging.setOpen(null); done(text); }} />
      </div>
    );
  }
  if (taskOpen.open) {
    return (
      <div className="td-tab-page pk-panel">
        <LsaTask taskId={taskOpen.open} onBack={() => taskOpen.setOpen(null)} onChanged={refresh} />
      </div>
    );
  }
  if (open.open && !design) {
    return (
      <div className="td-tab-page pk-panel">
        <PackageView id={open.open} today={today} onBack={() => open.setOpen(null)} onOpen={open.setOpen} onChanged={refresh} />
      </div>
    );
  }
  // With the panel tabs the panel's header switches the views (Tasks · What it needs · Packages ·
  // Forecast · Spares), so the body draws no switch of its own.
  if (!maint && !design && EXPLORER_PANEL_TABS && viewParam.open === "packages") {
    return <PackagesHere scope={scope} where={where} onOpen={open.setOpen} version={version} />;
  }
  const tick = shown ? tickState(shown.filter((t) => !t.why_not), picked) : "none";
  const flip = (id) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const free = chosen.filter((t) => !t.package && !t.why_not);
  const inOne = chosen.filter((t) => t.package);
  return (
    <div className="td-tab-page pk-panel rw">
      <p className="text-muted pk-purpose">
        {maint
          ? `Every maintenance task ${below ? "here and below" : "here"}: from the RCM or added directly, how often, when it's next due and what it costs each time. The RCM reads each task's cost from here. Open a task to change it.`
          : design
          ? "Every task in the design here and below, with what it needs: open a task to set its labour, tools, spares and method. Tasks are packaged into visits on the items built from it."
          : "Every task here and below, with what it needs: open a task to set its labour, tools, spares and method. Tick the ones done on the same visit and package them: each visit then raises one work order."}
      </p>
      <div className="pk-bar">
        <ListSearch value={query} onChange={setQuery} size="sm" className="pk-filter" label="Search the tasks"
                    placeholder={design ? "Filter: position, failure mode, task" : "Filter: position, failure mode, task, package"} />
        {maint && (
          <Checkbox className="mt-below" checked={below} onChange={(e) => showBelow(e.target.checked)}
                    label="Include what's inside" />
        )}
        {maint && (
          <button disabled={!!viewOnly} type="button" className="secondary sm mt-add" onClick={() => adding.setOpen(row.key)}>
            <PlusIcon /> Add task
          </button>
        )}
        {shown && <span className="text-muted sm pk-count">{shown.length === all.length ? plural(all.length, "task") : `${shown.length} of ${plural(all.length, "task")}`}</span>}
        {colsOpen && (
          <div className="pk-cols">
            <ColumnChooser cols={cols} onCols={setCols} usual={USUAL_COLS[variant]} columns={offered} open={colsOpen}
                           onClose={() => setColsOpen(false)} />
          </div>
        )}
      </div>
      {said && <p className="text-muted" role="status">{said}</p>}
      {state.error && <LoadFailed what="Couldn't load the tasks." error={state.error} />}
      {data?.truncated && <p className="text-muted">Showing the first {all.length} of {data.total} tasks: pick a smaller branch to see the rest.</p>}
      {!shown && !state.error ? <Loading card /> : shown && all.length === 0 ? (
        <EmptyState body={maint ? `No maintenance tasks ${below ? "here or below" : "here"} yet. Add one (from the maker's manual, a regulation or your own practice), or decide the failure modes on the RCM tab: their tasks show here.`
            : design ? "No tasks in the design here or below yet. Decide the failure modes on the RCM tab: their tasks show here, to say what each needs."
            : "No tasks here or below yet. Decide the failure modes on the RCM tab: their tasks show here to package."}
                    help={maint ? null : HELP} guideLabel="Say what each task needs, and package tasks into visits"
                    action={maint && <>
                      {!viewOnly && <button type="button" className="link" onClick={() => adding.setOpen(row.key)}>Add a task</button>}
                      {!below && <button type="button" className="link" onClick={() => showBelow(true)}>Include what&apos;s inside</button>}
                    </>} />
      ) : shown && (
        <div className="maint-scroll rw-grid pk-grid">
          {/* A real table on the shared classes (src/table.css): fixed column widths from the
              column chooser, the tick column held at the left, the header held at the top. */}
          <table className="table table-sticky" aria-label={below ? "Tasks here and below" : "Tasks here"} style={{ minWidth: total }}>
            <colgroup>
              {!plain && <col style={{ width: TICK_W }} />}
              {columns.map((c) => <col key={c.id} style={{ width: c.width }} />)}
              <col />
            </colgroup>
            <thead>
              <tr>
                {!plain && (
                  <th scope="col" className="pk-tick">
                    <Checkbox aria-label="Tick every task shown" checked={tick === "all"} disabled={!shown.length}
                           ref={(el) => { if (el) el.indeterminate = tick === "some"; }}
                           onChange={(e) => setPicked(tickAll(shown.filter((t) => !t.why_not), picked, e.target.checked))} />
                  </th>
                )}
                {columns.map((c) => {
                  const at = tq.sort.findIndex((k) => k.col === c.id);
                  const dir = at >= 0 ? tq.sort[at].dir : 0;
                  return (
                    <th key={c.id} scope="col" aria-sort={dir ? (dir < 0 ? "descending" : "ascending") : "none"}
                        title={c.label}>
                      <button type="button" className="plain rw-hs" onClick={(e) => tq.setSort(nextSort(tq.sort, c.id, e.shiftKey))}
                              aria-label={`${c.label}: sort (Shift-click to add it as a second sort)`}>
                        {c.label}{dir ? <span className="tt-sortarrow" aria-hidden="true">{dir < 0 ? " ▼" : " ▲"}{tq.sort.length > 1 ? at + 1 : ""}</span> : null}
                      </button>
                      <ColumnTip about={c.label}>{c.title}</ColumnTip>
                    </th>
                  );
                })}
                <th aria-hidden="true" />
              </tr>
            </thead>
            <tbody>
              {shown.length === 0 ? (
                <tr>
                  <td colSpan={columns.length + (plain ? 1 : 2)}>
                    <EmptyState inline className="pk-nomatch">No tasks match “{query}”. <button type="button" className="link" onClick={() => setQuery("")}>Clear the search</button></EmptyState>
                  </td>
                </tr>
              ) : shown.map((t) => (
                // The row opens the task; the keyboard opens it from the task's name (a button).
                <tr key={t.id} className={"is-clickable" + (picked.has(t.id) ? " is-selected" : "")}
                    onClick={(e) => { if (!e.target.closest("button, a, input")) taskOpen.setOpen(t.id); }}>
                  {!plain && (
                    <td className="pk-tick">
                      <Checkbox checked={picked.has(t.id)} disabled={!!t.why_not} onChange={() => flip(t.id)}
                             aria-label={`Tick ${t.name}`} title={t.why_not ? `Can't join a package: ${t.why_not}` : undefined} />
                    </td>
                  )}
                  {columns.map((c) => (
                    <td key={c.id}>
                      <TaskCell t={t} col={c.id} onPackage={open.setOpen} onTask={taskOpen.setOpen} maint={maint} />
                    </td>
                  ))}
                  <td aria-hidden="true" />
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {design && shown?.length > 0 && (
        <div className="pk-actions pk-design-foot" role="region" aria-label="What the tasks need">
          <span className="pk-actions-n">{shown.length === all.length ? plural(all.length, "task") : `${shown.length} of ${plural(all.length, "task")}`}</span>
          <Rollup rollup={lsaRollup(shown)} title="Together they need" labourLabel="Labour per visit (each task once)"
                  extra={[{ label: "Labour a year", text: labourYearText(labourYear(shown, rates)) }]}
                  empty={<EmptyState inline as="span">No labour, tools or spares set yet: open a task to add them.</EmptyState>} />
        </div>
      )}
      {maint && all?.length > 0 && <RbdTaskUses taskIds={all.map((t) => t.id)} version={version} />}
      {maint && shown?.length > 0 && (
        <div className="pk-actions pk-design-foot" role="region" aria-label="What the tasks cost">
          <span className="pk-actions-n">{shown.length === all.length ? plural(all.length, "task") : `${shown.length} of ${plural(all.length, "task")}`}</span>
          <span className="text-muted">{costFoot(shown)}</span>
        </div>
      )}
      {!plain && picked.size > 0 && (
        <div className="pk-actions" role="region" aria-label="Selected tasks">
          <span className="pk-actions-n">{plural(picked.size, "task")} selected</span>
          <button type="button" className="link" disabled={!free.length} onClick={() => setModal("package")}>Package selected…</button>
          <button type="button" className="link" disabled={!free.length} onClick={() => setModal("add-to")}>Add to a package…</button>
          <button type="button" className="link" onClick={() => setPicked(new Set())}>Clear</button>
          {!free.length && <Reason>They're all in a package already</Reason>}
          <Rollup rollup={lsaRollup(chosen)} title="To bring" labourLabel="Labour per visit" />
          {inOne.length > 0 && <span className="text-muted pk-actions-note">{plural(inOne.length, "task")} already in a package stay{inOne.length === 1 ? "s" : ""} there.</span>}
        </div>
      )}
      {modal === "package" && (
        <AddPackageDialog scope={scope} where={where} tasks={free} onClose={() => setModal(null)} onDone={(text) => done(text)} />
      )}
      {modal === "add-to" && <AddToPackageDialog scope={scope} tasks={free} onClose={() => setModal(null)} onDone={done} />}
      {modal === "new" && (
        <AddPackageDialog scope={scope} where={where} onClose={() => setModal(null)}
                          onDone={(text, id) => { done(text); open.setOpen(id); }} />
      )}
    </div>
  );
}
