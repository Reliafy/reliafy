import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { comparePlan } from "../api.js";
import { PACKAGE_STATES, compareRows, hasHiddenWording, planDraftPath, planHours, planMoney } from "../maintenancePlans.js";
import LoadFailed from "./LoadFailed.jsx";
import { Field, TASK_SOURCES, fmtDate } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import { Select } from "./ui/Controls.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Loading from "./ui/Loading.jsx";

// A plan's versions (views/MaintenancePlan.jsx, its Versions tab): who issued each, when and why, and what
// changed between any two, or since one of them. A version keeps a summary of the plan as it was, so a
// comparison is quick; the words of long texts (instructions, steps, what a task needs) aren't in it, and
// are fetched when asked for.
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
      <div className="maint-scroll"><table className="table">
        <thead><tr>
          <th>Version</th><th>Date</th><th>By</th><th>Note</th><th>From</th><th className="num">Visits<span className="th-unit">a year</span></th>
          <th className="num">Hours<span className="th-unit">a year</span></th><th className="num">Cost<span className="th-unit">a year</span></th>
        </tr></thead>
        <tbody>{versions.map((v) => (
          <tr key={v.version}>
            <td className="maint-nowrap">Version {v.version}</td><td className="maint-nowrap">{fmtDate(v.on)}</td><td className="maint-nowrap">{v.by_name || "—"}</td>
            <td className="plan-why">{v.note || "—"}</td>
            <td>{v.draft ? <Link className="link quiet" to={planDraftPath(v.draft.id)}>Draft {v.draft.number}: {v.draft.title}</Link> : "Marked by hand"}</td>
            <td className="num">{v.year?.visits ?? "—"}</td><td className="num">{planHours(v.year?.labour_hours)}</td><td className="num">{planMoney(v.year?.cost)}</td>
          </tr>
        ))}</tbody>
      </table></div>
      {/* Remade when a version is added, so it starts on the newest two. */}
      <Compare key={versions[0].version} plan={plan} versions={versions} />
    </div>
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
        : !found ? <Loading label={wording ? "Reading each version from the history…" : "Comparing…"} />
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
        <p className="m-0"><button type="button" className="secondary sm" onClick={onWording}>Show the changed wording</button>{" "}
          <span className="text-muted sm">Reads both versions from the history, which can take a little while.</span></p>
      )}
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
