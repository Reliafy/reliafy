import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { comparePlan } from "../api.js";
import { approvalPath } from "../approvals.js";
import { PACKAGE_STATES, approvedBy, compareRows, hasHiddenWording, planDraftPath, planHours, planMoney, plural, wordsNotKept } from "../maintenancePlans.js";
import LoadFailed from "./LoadFailed.jsx";
import { Field, TASK_SOURCES, fmtDate } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import { Select } from "./ui/Controls.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Loading from "./ui/Loading.jsx";

// A plan's versions (views/MaintenancePlan.jsx, its Versions tab): who issued each, when and why, and what
// changed between any two, or since one of them. The words of long texts (instructions, steps, what a task
// needs) are fetched when asked for; a version whose words weren't kept with it says so.
export default function PlanVersions({ page, onMark, onSetUp }) {
  const { plan, versions, can_edit: canEdit } = page;
  if (!plan) {
    return (
      <EmptyState title="Versions need a plan record" level={2}
                  body={`Set up a record for ${page.subject.name} to give its plan numbered versions, an owner and review dates. Its tasks and packages stay as they are.`}
                  actions={canEdit ? [{ id: "record", label: "Set up a record…", onSelect: onSetUp }] : []} />
    );
  }
  if (!versions.length) {
    return (
      <EmptyState title="No version yet" level={2} body="Issuing a draft gives the plan its next version. You can also mark it as it stands."
                  actions={canEdit ? [{ id: "mark", label: "Mark as version 1…", onSelect: onMark }] : []} />
    );
  }
  return (
    <div className="stack gap-4">
      <div className="lib list-rows maint-scroll plan-rows plan-versions"><table className="table">
        <thead><tr>
          <th>Version</th><th>Why</th><th>From</th><th>By</th><th>Approved by</th><th className="num">Visits<span className="th-unit">a year</span></th>
          <th className="num">Hours<span className="th-unit">a year</span></th><th className="num">Cost<span className="th-unit">a year</span></th>
        </tr></thead>
        <tbody>{versions.map((v) => (
          <tr key={v.version}>
            <td className="maint-nowrap"><span className="lib-name">Version {v.version}</span><div className="text-muted sm">{fmtDate(v.on)}</div></td>
            <td className={v.reason || v.note ? "plan-why" : "plan-why is-none"}>{v.reason || v.note || "—"}{v.reason && v.note && <>{" "}<div className="text-muted sm">{v.note}</div></>}</td>
            <td className="plan-name">{v.draft ? <Link className="link quiet" to={planDraftPath(v.draft.id)}>Draft {v.draft.number}: {v.draft.title}</Link> : "Marked by hand"}</td>
            <td className={v.by_name ? "maint-nowrap" : "is-none"} data-label="By">{v.by_name || "—"}</td>
            <td className={v.approval || v.draft ? "plan-name" : "plan-name is-none"} data-label="Approved by"><ApprovedBy version={v} /></td>
            <td className="num" data-label="Visits a year">{v.year?.visits ?? "—"}</td>
            <YearCell label="Hours a year" value={planHours(v.year?.labour_hours)} missing={v.year?.no_hours} />
            <YearCell label="Cost a year" value={planMoney(v.year?.cost)} missing={v.year?.no_cost} />
          </tr>
        ))}</tbody>
      </table></div>
      {/* Remade when a version is added, so it starts on the newest two. */}
      <Compare key={versions[0].version} plan={plan} versions={versions} />
    </div>
  );
}

// A year's hours or cost, with the tasks it leaves out under it: without them it isn't the whole plan's.
const YearCell = ({ label, value, missing }) => (
  <td className="num" data-label={label}>{value}{missing > 0 && <span className="cell-range text-muted sm">without {plural(missing, "task")}</span>}</td>
);

// Who said yes to it, with what they said, and the way to the request.
function ApprovedBy({ version }) {
  const { people, note } = approvedBy(version);
  const to = version.approval && approvalPath(version.approval.id);
  return (
    <>
      {people.map((x, i) => (
        <div key={i}>{to ? <Link className="link quiet" to={to}>{x.who}</Link> : x.who}<span className="text-muted sm"> {x.on}</span>
          {x.said && <>{" "}<div className="text-muted sm">{x.said}</div></>}{" "}</div>
      ))}
      {note && (to ? <Link className="link quiet" to={to}>{note}</Link> : <span className="text-muted">{note}</span>)}
    </>
  );
}

function Compare({ plan, versions }) {
  const newest = versions[0].version;
  // What changed since the newest version, else (with two or more) from the one before it.
  const [from, setFrom] = useState(String(versions[1]?.version ?? newest));
  const [to, setTo] = useState(versions.length > 1 ? String(newest) : "now");
  const [wording, setWording] = useState(false);
  const [tries, setTries] = useState(0);
  const [state, setState] = useState({ found: null, error: null });
  useEffect(() => {
    let live = true;
    setState({ found: null, error: null });
    comparePlan(plan.id, from, to, wording).then((found) => live && setState({ found, error: null }))
      .catch((e) => live && setState({ found: null, error: e.message }));
    return () => { live = false; };
  }, [plan.id, from, to, wording, tries]);
  const pick = (set) => (e) => { setWording(false); set(e.target.value); };
  const { found, error } = state;
  return (
    <Panel.Section title="What changed" headingLevel={2} page>
      <div className="cluster gap-4 items-end mb-3">
        <Field label="From">
          <Select value={from} onChange={pick(setFrom)}>{versions.map((v) => <option key={v.version} value={v.version}>Version {v.version}</option>)}</Select>
        </Field>
        <Field label="To">
          <Select value={to} onChange={pick(setTo)}>
            <option value="now">The plan now</option>
            {versions.map((v) => <option key={v.version} value={v.version}>Version {v.version}</option>)}
          </Select>
        </Field>
      </div>
      {error ? <LoadFailed what="Couldn't compare them." error={error} onRetry={() => setTries((n) => n + 1)} />
        : !found ? <Loading label="Comparing…" />
          : <Found found={found} wording={wording} onWording={() => setWording(true)} />}
    </Panel.Section>
  );
}

function Found({ found, wording, onWording }) {
  const tasks = compareRows(found.tasks, TASK_SOURCES);
  const packages = compareRows(found.packages, {}, PACKAGE_STATES);
  if (!tasks.length && !packages.length) return <EmptyState inline>Nothing changed between them.</EmptyState>;
  return (
    <div className="stack gap-3">
      {tasks.length > 0 && <Differences what="Task" rows={tasks} />}
      {packages.length > 0 && <Differences what="Package" rows={packages} />}
      {!wording && hasHiddenWording(found) && (
        <p className="m-0"><button type="button" className="secondary sm" onClick={onWording}>Show the changed wording</button></p>
      )}
      {wordsNotKept(found) && <p className="text-muted sm m-0">{wordsNotKept(found)}</p>}
    </div>
  );
}

function Differences({ what, rows }) {
  return (
    <div className="maint-scroll"><table className="table">
      <thead><tr><th>{what}</th><th>What changed</th><th>Was</th><th>Now</th></tr></thead>
      <tbody>{rows.map((r, i) => (
        <tr key={`${r.id}-${r.what}`}>
          <td className="plan-name">{rows[i - 1]?.id === r.id ? <span className="sr-only">{r.name}</span> : <>{r.name}{r.on && <div className="text-muted sm">{r.on}</div>}</>}</td>
          <td>{r.what}</td><td className="plan-words">{r.was || "—"}</td><td className="plan-words">{r.now || "—"}</td>
        </tr>
      ))}</tbody>
    </table></div>
  );
}
