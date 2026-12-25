import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { editPlanDraft, getPlanDraft, getPlanOn, retirePlan, updatePlan } from "../api.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { usePageGuide } from "../components/HelpButton.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { PlusIcon, RowActions } from "../components/LibRows.jsx";
import { ViewOnlyNote } from "../components/MaintenanceDoor.jsx";
import { DueChip, TASK_SOURCES, fmtDate } from "../components/MaintenanceParts.jsx";
import Panel from "../components/Panel.jsx";
import {
  AddTaskForm, ChangePackageForm, ChangeTaskForm, DraftForm, MarkVersionForm, PlanRecordForm, RetirePackageForm, RetireTaskForm, TaskPackageForm,
} from "../components/PlanForms.jsx";
import PlanVersions from "../components/PlanVersions.jsx";
import { ListFilter, SectionToolbar, countText } from "../components/SectionPage.jsx";
import Callout from "../components/ui/Callout.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import ResultSummary from "../components/ui/ResultSummary.jsx";
import Tabs, { panelId, tabId } from "../components/ui/Tabs.jsx";
import Toast from "../components/ui/Toast.jsx";
import { shortChips, useVisitsShort } from "../components/VisitsShort.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import { explorerPath } from "../assetTree.js";
import {
  PLANS_PATH, TASK_SHOWS, planDraftPath, planGaps, planHours, planMeta, planMoney, planPath, plural, shownTasks, yearTiles,
} from "../maintenancePlans.js";
import { packagePath, workOrderPath } from "../maintenanceOrders.js";
import { subjectPath } from "../maintenanceSubjects.js";
import { PLANS_LABEL } from "../navigation.js";
import { SubjectCell } from "./MaintenanceHome.jsx";
import { shortKey } from "../stores.js";
import "./Maintenance.css";
import "./MaintenancePlans.css";

// Maintenance › Plans › one: the plan of an asset or place, with or without a record of its own. Every task
// there and why it exists, its package, dates, and what a year of it takes; the packages and their next
// visits; what the plan and the RCM leave unanswered; and its versions. It is read from the tasks and
// packages themselves, never a copy.
//
// Changes are made two ways: straight away, where each task and package is edited today (a row opens it),
// or in a draft (?draft= names the one being added to), which changes nothing until it's issued.
const TABS = [
  { id: "tasks", label: "Tasks" }, { id: "packages", label: "Packages and visits" },
  { id: "gaps", label: "Gaps" }, { id: "versions", label: "Versions" },
];
// Where a task is edited straight away: its position's or place's tasks, in the Explorer.
const tasksAt = (subject) => (subject.kind === "position" ? explorerPath("positions", { tab: "maintenance", sel: subject.id }) : subjectPath(subject));

export default function MaintenancePlan() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const workOrders = useWorkManagementOn();
  usePageGuide("maintenance-plans"); // the top bar's "?" opens it
  const [page, setPage] = useState(null);
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null); // {is: "record" | "draft" | "version" | "add" | "change" | …, task?, pkg?, mode?}
  const [said, setSaid] = useState(null);
  const draftId = params.get("draft");
  const tab = TABS.some((t) => t.id === params.get("tab")) ? params.get("tab") : "tasks";

  const load = useCallback(() => getPlanOn(id).then((p) => { setPage(p); setError(null); }).catch((e) => setError(e.message)), [id]);
  useEffect(() => { setPage(null); load(); }, [load]);
  // The draft being added to: only an open one takes changes.
  useEffect(() => {
    setDraft(null);
    if (!draftId) return undefined;
    let live = true;
    getPlanDraft(draftId).then((d) => live && setDraft(d.status === "open" ? d : null)).catch(() => live && setDraft(null));
    return () => { live = false; };
  }, [draftId]);

  if (error && !page) {
    return <div className="app"><LoadFailed header onRetry={load} error={error} notFound="No plan here: the asset or place wasn't found." to={PLANS_PATH} label="Back to Plans" /></div>;
  }
  if (!page) return <div className="app"><Loading card /></div>;

  const { plan, subject } = page;
  const setParam = (key, value) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    setParams(next, { replace: true });
  };
  const say = (text, tone = null) => setSaid({ text, tone, at: Date.now() });
  const done = (text) => { setModal(null); say(text); return load(); };
  // Put actions at the end of the draft: a refusal is thrown for the dialog to show.
  const add = async (ops) => {
    setDraft(await editPlanDraft(draft.id, { changes: [...draft.changes, ...ops] }));
    setModal(null);
    say(`Added to draft ${draft.number}. The plan changes when the draft is issued.`);
  };
  const adding = page.can_edit && !!draft;
  const retire = async () => {
    const ok = await confirm({
      title: `Retire the record of ${plan.name}?`, confirmLabel: "Retire the record", pendingLabel: "Retiring…", failedWhat: "retire it",
      body: "Its tasks and packages stay as they are. Its versions stay in the history.", run: () => retirePlan(plan.id).then(() => true),
    });
    if (ok) done("Retired the plan's record.");
  };
  const act = (work, text) => work().then(() => done(text)).catch((e) => say(e.message, "danger"));
  const drafts = page.drafts.filter((d) => d.id !== draft?.id);
  const gaps = planGaps(page);
  const tabs = TABS.map((t) => (t.id === "gaps" && gaps.modes.length ? { ...t, label: `Gaps (${gaps.modes.length})` } : t));

  return (
    <div className="app">
      <PageTitle name={plan?.name || subject.name} />
      <PageHeader
        crumbs={[{ label: PLANS_LABEL, to: PLANS_PATH }, ...(page.path || []).filter((p) => p.kind !== "Item").map((p) => ({ label: p.name, to: planPath(p.id) }))]}
        title={plan?.name || subject.name}
        badges={<>
          {plan ? <Chip>{plan.version ? `Version ${plan.version}` : "No version yet"}</Chip> : <Chip>No record</Chip>}
          {plan?.review_due && <Chip tone="warning">Review due</Chip>}
        </>}
        meta={planMeta(page)}
        actions={adding && <button className="secondary" onClick={() => setModal({ is: "add" })}><PlusIcon /> Add a task</button>}
        primary={adding ? <button onClick={() => navigate(planDraftPath(draft.id))}>Review draft {draft.number}</button>
          : <button disabled={!page.can_edit} onClick={() => setModal({ is: "draft" })}>Start a draft</button>}
        id={plan?.id}
        menu={<>
          <Link className="ovm-item" to={tasksAt(subject)}>Open in Assets</Link>
          {page.can_edit && <button className="ovm-item" onClick={() => setModal({ is: "record" })}>{plan ? "Edit the record…" : "Set up a record…"}</button>}
          {page.can_edit && plan && <button className="ovm-item" onClick={() => act(() => updatePlan(plan.id, { reviewed: true }), "Marked as reviewed today.")}>Mark as reviewed today</button>}
          {page.can_edit && plan && <button className="ovm-item" onClick={() => setModal({ is: "version" })}>Mark as version {(plan.version || 0) + 1}…</button>}
          {page.can_edit && plan && <button className="ovm-item danger" onClick={retire}>Retire the record…</button>}
        </>}
      />
      <ViewOnlyNote />
      {plan?.reason && <p className="mt-3">{plan.reason}</p>}
      {page.covered_by && <p className="text-muted">Part of <Link to={planPath(page.covered_by.subject.id)}>{page.covered_by.name}</Link>, the plan above it.</p>}
      {page.covers.left_out.length > 0 && (
        <p className="text-muted">Left out, as each has a plan of its own: {page.covers.left_out.map((x, i) => (
          <span key={x.plan.id}>{i > 0 && ", "}<Link to={planPath(x.subject.id)}>{x.plan.name}</Link></span>
        ))}.</p>
      )}
      {draft && page.can_edit && (
        <Callout tone="info" title={`Adding to draft ${draft.number}: ${draft.title}`} className="mb-3"
                 actions={<button className="secondary sm" onClick={() => setParam("draft", "")}>Stop adding to it</button>}>
          <p className="m-0">{draft.count ? `${plural(draft.count, "change")} in it so far.` : "Nothing in it yet."} Use a row&apos;s ⋯ to change it here. The plan stays as it is until the draft is issued.</p>
        </Callout>
      )}
      {drafts.length > 0 && <OpenDrafts drafts={drafts} canEdit={page.can_edit} onAdd={(d) => setParam("draft", d.id)} />}
      {!page.tasks.length ? null : page.year ? (
        <ResultSummary className="mb-4" stats={yearTiles(page.year, { workOrders })}>
          The next 12 months from {fmtDate(page.year.from)}, worked out from the dates and figures in the plan.
          {page.year.not_on_dates.length > 0 && ` ${plural(page.year.not_on_dates.length, "task")} can't be put on a date, and ${page.year.not_on_dates.length === 1 ? "isn't" : "aren't"} counted.`}
        </ResultSummary>
      ) : <Callout tone="info" className="mb-4">The year isn&apos;t added up here. {page.year_note}</Callout>}

      <Tabs tabs={tabs} value={tab} onChange={(t) => setParam("tab", t === "tasks" ? "" : t)} label="The plan" idPrefix="plan" />
      <div role="tabpanel" id={panelId("plan")} aria-labelledby={tabId("plan", tab)}>
        {tab === "tasks" && <TasksTab page={page} adding={adding} onEdit={setModal} />}
        {tab === "packages" && <PackagesTab page={page} adding={adding} onEdit={setModal} workOrders={workOrders} />}
        {tab === "gaps" && <GapsTab gaps={gaps} adding={adding} onEdit={setModal} />}
        {tab === "versions" && <PlanVersions page={page} onMark={() => setModal({ is: "version" })} onSetUp={() => setModal({ is: "record" })} />}
      </div>

      {modal?.is === "record" && <PlanRecordForm page={page} onClose={() => setModal(null)} onDone={() => done("Saved.")} />}
      {modal?.is === "version" && <MarkVersionForm plan={plan} onClose={() => setModal(null)} onDone={(p) => done(`Marked as version ${p.version}.`)} />}
      {modal?.is === "draft" && <DraftForm planId={plan?.id || null} onClose={() => setModal(null)}
                                           onDone={(d) => { setModal(null); setParam("draft", d.id); say(`Started draft ${d.number}.`); }} />}
      {modal?.is === "add" && <AddTaskForm page={page} changes={draft.changes} mode={modal.mode} onClose={() => setModal(null)} onAdd={add} />}
      {modal?.is === "change" && <ChangeTaskForm task={modal.task} onClose={() => setModal(null)} onAdd={add} />}
      {modal?.is === "retire" && <RetireTaskForm task={modal.task} onClose={() => setModal(null)} onAdd={add} />}
      {modal?.is === "package" && <TaskPackageForm task={modal.task} packages={page.packages} onClose={() => setModal(null)} onAdd={add} />}
      {modal?.is === "change-package" && <ChangePackageForm pkg={modal.pkg} onClose={() => setModal(null)} onAdd={add} />}
      {modal?.is === "retire-package" && <RetirePackageForm pkg={modal.pkg} onClose={() => setModal(null)} onAdd={add} />}
      {said && <Toast key={said.at} message={said.text} tone={said.tone} onClose={() => setSaid(null)} />}
    </div>
  );
}

function OpenDrafts({ drafts, canEdit, onAdd }) {
  return (
    <Panel.Section title="Drafts of changes" count={drafts.length} headingLevel={2} page fold={false} className="mb-4">
      <ul className="plan-drafts">
        {drafts.map((d) => (
          <li key={d.id} className="cluster justify-between">
            <span>
              <Link className="link quiet" to={planDraftPath(d.id)}>Draft {d.number}: {d.title}</Link>{" "}
              <span className="text-muted sm">{plural(d.count, "change")}{d.by_name ? ` · by ${d.by_name}` : ""} · started {fmtDate(d.on)}</span>
            </span>
            {canEdit && d.status === "open" ? <button className="secondary sm" onClick={() => onAdd(d)}>Add to it</button>
              : d.status === "sent" ? <Chip tone="accent">Waiting for approval</Chip> : null}
          </li>
        ))}
      </ul>
    </Panel.Section>
  );
}

// Why a task exists: the failure modes it prevents, else where it comes from.
function Why({ task }) {
  // "Own practice" is what's left when nothing else says why.
  const plain = task.source === "rcm" || (task.source === "manual" && task.modes.length > 0);
  const from = [task.source && !plain ? TASK_SOURCES[task.source] : null, task.reference].filter(Boolean).join(", ");
  return (
    <>
      {task.modes.length ? `Prevents ${task.modes.map((m) => m.text).join(", ")}` : <span className="text-muted">No failure mode</span>}
      {(from || task.support) && <>{" "}<div className="text-muted sm">{[from, task.support].filter(Boolean).join(" · ")}</div></>}
    </>
  );
}

// No failure mode, no reference and only your own practice behind it: nothing a phone's line of words needs to say.
const noWhy = (t) => !t.modes.length && !t.reference && !t.support && (t.source || "manual") === "manual";
const noFigure = (v) => (v == null ? "num is-none" : "num");

const rowMenu = (t, adding, onEdit) => (adding ? [
  { id: "change", label: "Change it…", onSelect: () => onEdit({ is: "change", task: t }) },
  { id: "package", label: t.package ? "Move to another package…" : "Put in a package…", onSelect: () => onEdit({ is: "package", task: t }) },
] : []);

function TasksTab({ page, adding, onEdit }) {
  const [show, setShow] = useState("");
  const [query, setQuery] = useState("");
  const rows = shownTasks(page.tasks, show, query);
  if (!page.tasks.length) {
    return (
      <EmptyState title="No tasks in this plan yet" level={2}
                  body={<>Add them on the asset, in <Link to={tasksAt(page.subject)}>Assets</Link>, or prepare them in a draft here.</>} />
    );
  }
  return (
    <>
      <SectionToolbar className="maint-filters" count={countText(rows.length, page.tasks.length, ["task", "tasks"])}
                      search={{ value: query, onChange: setQuery, placeholder: "Search tasks…" }}>
        <ListFilter label="Show" value={show} onChange={setShow} options={TASK_SHOWS} />
      </SectionToolbar>
      {rows.length === 0 ? <EmptyState inline>No task matches.</EmptyState> : (
        <div className="lib list-rows maint-scroll plan-rows"><table className="table">
          <thead><tr>
            <th>Task</th><th>Why</th><th>How often</th><th>Package</th><th>Next due</th>
            <th className="num">Hours<span className="th-unit">a year</span></th><th className="num">Parts<span className="th-unit">a year</span></th>
            <th className="num">Cost<span className="th-unit">a year</span></th><th><span className="sr-only">Actions</span></th>
          </tr></thead>
          <tbody>
            {rows.map((t) => (
              <tr key={t.id}>
                <td className="plan-name"><Link className="lib-name" to={tasksAt(t.subject)}>{t.name}</Link>
                  <div className="text-muted sm">{[t.subject.id === page.subject.id ? null : t.subject.name, t.trade && `trade: ${t.trade}`].filter(Boolean).join(" · ")}</div></td>
                <td className={"plan-why plan-from" + (noWhy(t) ? " is-none" : "")}><Why task={t} /></td>
                <td className="maint-words">{t.every}</td>
                <td className={t.package ? undefined : "is-none"}>{t.package ? <Link className="link quiet" to={packagePath(t.package.id)}>{t.package.name}</Link> : <span className="text-muted">None</span>}</td>
                <td className="maint-nowrap" data-label={t.next_due ? "Next due" : undefined}>{t.next_due ? <DueChip task={t} /> : <span className="text-muted" title={t.why_not || undefined}>{t.on_event ? "On event" : "No date"}</span>}</td>
                <td className={noFigure(t.year?.hours)} data-label="Hours a year">{planHours(t.year?.hours)}</td>
                <td className={noFigure(t.year?.parts)} data-label="Parts a year">{planMoney(t.year?.parts)}</td>
                <td className={noFigure(t.year?.cost)} data-label="Cost a year">{planMoney(t.year?.cost)}</td>
                <RowActions name={t.name} to={tasksAt(t.subject)} actions={rowMenu(t, adding, onEdit)}
                            onDelete={adding ? () => onEdit({ is: "retire", task: t }) : null} deleteLabel="Take it off the plan…" />
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      {page.item_tasks.length > 0 && <ItemTasks rows={page.item_tasks} />}
    </>
  );
}

function ItemTasks({ rows }) {
  return (
    <Panel.Section title="Tasks on the items fitted here" count={rows.length} headingLevel={2} page className="mt-4" defaultOpen={false}
                   summary="They move with the item, so they aren't in this plan's figures">
      <p className="text-muted mt-0">They belong to the item and move with it, so they aren&apos;t counted in this plan.</p>
      <div className="lib list-rows maint-scroll"><table className="table">
        <thead><tr><th>Task</th><th>Item</th><th>How often</th></tr></thead>
        <tbody>{rows.map((t) => (
          <tr key={t.id}><td><span className="lib-name">{t.name}</span></td><td><Link className="link quiet" to={subjectPath(t.item)}>{t.item.name}</Link></td><td className="maint-words">{t.every}</td></tr>
        ))}</tbody>
      </table></div>
    </Panel.Section>
  );
}

function PackagesTab({ page, adding, onEdit, workOrders }) {
  const short = shortChips(useVisitsShort({ subjectId: page.subject.id }));
  return (
    <div className="stack gap-4">
      {page.packages.length === 0 ? (
        <EmptyState title="No packages in this plan yet" level={2} body="A package groups tasks done together on one visit." />
      ) : (
        <div className="lib list-rows maint-scroll plan-rows"><table className="table">
          <thead><tr>
            <th>Package</th><th>On</th><th>How often</th><th>Window</th><th className="num">Tasks</th><th>Next visit</th>
            <th className="num">Visits<span className="th-unit">a year</span></th><th className="num">Hours<span className="th-unit">a year</span></th>
            <th className="num">Cost<span className="th-unit">a year</span></th><th><span className="sr-only">Actions</span></th>
          </tr></thead>
          <tbody>
            {page.packages.map((p) => (
              <tr key={p.id}>
                <td className="plan-name"><Link className="lib-name" to={packagePath(p.id)}>{p.name}</Link>
                  {p.status !== "active" && <> <Chip>{p.status === "paused" ? "Paused" : p.status}</Chip></>}{p.shutdown && <> <Chip>Shutdown</Chip></>}
                  {(p.parent || p.trade) && <div className="text-muted sm">{[p.parent && `a layer on ${p.parent.name}`, p.trade && `trade: ${p.trade}`].filter(Boolean).join(" · ")}</div>}</td>
                <td className="maint-words"><SubjectCell subject={p.subject} link={false} /></td>
                <td className="maint-words">{p.every}</td>
                <td className={"maint-words" + (p.window ? "" : " is-none")} data-label="Window">{p.window || <span className="text-muted">{p.parent ? "—" : "None set"}</span>}</td>
                <td className="num" data-label="Tasks">{p.tasks}</td>
                <td className={"maint-nowrap" + ((workOrders && p.open_work_order) || p.next_visit ? "" : " is-none")} data-label="Next visit">{workOrders && p.open_work_order
                  ? <Link className="link quiet" to={workOrderPath(p.open_work_order.id)}>#{p.open_work_order.number} open</Link> : fmtDate(p.next_visit) || "—"}</td>
                <td className={noFigure(p.visits)} data-label="Visits a year">{p.visits ?? "—"}</td>
                <td className={noFigure(p.hours)} data-label="Hours a year">{planHours(p.hours)}</td>
                <td className={noFigure(p.cost)} data-label="Cost a year">{planMoney(p.cost)}</td>
                <RowActions name={p.name} to={packagePath(p.id)} actions={adding ? [{ id: "change", label: "Change it…", onSelect: () => onEdit({ is: "change-package", pkg: p }) }] : []}
                            onDelete={adding ? () => onEdit({ is: "retire-package", pkg: p }) : null} deleteLabel="Take it off the plan…" />
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      <Panel.Section title="Next visits" headingLevel={2} page>
        {page.next_visits.length === 0 ? <EmptyState inline>Nothing falls on a date in the next 12 months.</EmptyState> : (
          <div className="maint-scroll"><table className="table">
            <thead><tr><th>Date</th><th>What</th><th className="num">Tasks</th></tr></thead>
            <tbody>{page.next_visits.map((v) => (
              <tr key={`${v.on}-${v.id}`}>
                <td className="maint-nowrap"><DueChip task={{ next_due: v.on, overdue: v.overdue }} /></td>
                <td>{v.kind === "package" ? <Link className="link quiet" to={packagePath(v.id)}>{v.name}</Link> : v.name}
                  {v.kind === "task" && <span className="text-muted sm"> on {v.position.name}, on its own</span>}{" "}{short[shortKey(v.id, v.on)]}</td>
                <td className="num">{v.tasks}</td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Panel.Section>
    </div>
  );
}

function GapsTab({ gaps, adding, onEdit }) {
  return (
    <div className="stack gap-4">
      <Panel.Section title="Failure modes with no task" count={gaps.modes.length} headingLevel={2} page>
        {gaps.modes.length === 0 ? <EmptyState inline>Every failure mode here has a task.</EmptyState> : (
          <div className="lib list-rows maint-scroll plan-rows"><table className="table">
            <thead><tr><th>Failure mode</th><th>On</th><th>What was decided</th>{adding && <th><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>{gaps.modes.map((m) => (
              <tr key={m.id}>
                <td><span className="lib-name">{m.text}</span></td><td><SubjectCell subject={m.position} link={false} /></td>
                <td>{m.decided || <Chip tone="warning">Nothing yet</Chip>}</td>
                {adding && <RowActions name={m.text} actions={[{ id: "add", label: "Add a task for it…", onSelect: () => onEdit({ is: "add", mode: m }) }]} />}
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </Panel.Section>
      <GapTasks title="Tasks with no failure mode" empty="Every task here says which failure mode it prevents." rows={gaps.noMode} adding={adding} onEdit={onEdit} />
      <GapTasks title="Tasks in no package" empty="Every task here is in a package." rows={gaps.noPackage} adding={adding} onEdit={onEdit} />
    </div>
  );
}

function GapTasks({ title, empty, rows, adding, onEdit }) {
  return (
    <Panel.Section title={title} count={rows.length} headingLevel={2} page>
      {rows.length === 0 ? <EmptyState inline>{empty}</EmptyState> : (
        <div className="lib list-rows maint-scroll plan-rows"><table className="table">
          <thead><tr><th>Task</th><th>On</th><th>How often</th><th>Where it comes from</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{rows.map((t) => (
            <tr key={t.id}>
              <td className="plan-name"><Link className="lib-name" to={tasksAt(t.subject)}>{t.name}</Link></td><td><SubjectCell subject={t.subject} link={false} /></td><td className="maint-words">{t.every}</td>
              <td>{[TASK_SOURCES[t.source], t.reference].filter(Boolean).join(", ")}</td>
              <RowActions name={t.name} to={tasksAt(t.subject)} actions={rowMenu(t, adding, onEdit)} />
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </Panel.Section>
  );
}
