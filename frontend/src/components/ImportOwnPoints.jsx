import Card from "./ui/Card.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { addMeasurementPoint, getTaskLsa, updateMaintenanceTask } from "../api.js";
import { pointThere, pointWords } from "../importPoints.js";
import "./ImportOwnPoints.css";

// What the worksheet has and the import leaves, in its preview: each check's measuring point with its unit
// and alarm limits, and the evidence its decisions had.
export function NotBrought({ left, name }) {
  const points = left?.points || [];
  const evidence = left?.evidence || [];
  if (!points.length && !evidence.length) return null;
  return (
    <div className="stack gap-1" data-testid="rcm-import-left">
      <div className="ds-section-h">Not brought</div>
      {points.length > 0 && (
        <>
          <p className="m-0">
            Measuring points: each belongs to the position it's on. You can add {name}'s own next, with these units and alarm limits.
          </p>
          <ul className="xl-tree">
            {points.map((p, i) => (
              <li key={i} className="wrap-anywhere">{pointWords(p)}<span className="text-muted sm"> — read by “{p.task}”</span></li>
            ))}
          </ul>
        </>
      )}
      {evidence.length > 0 && (
        <>
          <p className="m-0">Evidence linked to the decisions: link {name}'s own to each.</p>
          <ul className="xl-tree">{evidence.map((e) => <li key={e} className="wrap-anywhere">{e}</li>)}</ul>
        </>
      )}
    </div>
  );
}

// After an import: this position's own measuring points for the checks it added, filled in from the file.
// Nothing is made until Add (addOwnPoints).
export default function ImportOwnPoints({ rows, name, onChange }) {
  const set = (key, change) => onChange(rows.map((r) => (r.key === key ? { ...r, ...change } : r)));
  return (
    <div className="stack gap-4">
      <p className="text-muted import-pane-lead">
        The tasks are on {name}. {rows.length === 1 ? "One check reads a measuring point" : "These checks read measuring points"} on
        the position the file came from. Add {name}'s own, or leave {rows.length === 1 ? "it" : "them"} as pass or fail.
      </p>
      {rows.map((r) => (
        <Card key={r.key} role="group" aria-label={r.was} size="inner" pad="sm" className="stack gap-3">
          <Checkbox className="ds-check" checked={r.on} disabled={r.done} onChange={(e) => set(r.key, { on: e.target.checked })}
                    label={<>{r.was}<span className="text-muted sm"> · read by {r.tasks.map((t) => `“${t.name}”`).join(", ")}</span></>} />
          {r.on && (
            <div className="import-point-fields">
              <Field label="Name"><TextInput value={r.name} disabled={r.done} onChange={(e) => set(r.key, { name: e.target.value })} /></Field>
              <Field label="Unit"><TextInput value={r.unit} disabled={r.done} onChange={(e) => set(r.key, { unit: e.target.value })} /></Field>
              <Field label="Alarm above" optional><QuantityInput label="Alarm above" value={r.alarm_above} suffix={r.unit || null} onChange={(v) => set(r.key, { alarm_above: v })} /></Field>
              <Field label="Alarm below" optional><QuantityInput label="Alarm below" value={r.alarm_below} suffix={r.unit || null} onChange={(v) => set(r.key, { alarm_below: v })} /></Field>
            </div>
          )}
        </Card>
      ))}
    </div>
  );
}

const typed = (v) => (v === "" || v == null ? null : v);

// Add one row's point (or use the position's, if it has one by that name) and have its checks read it.
export async function addOwnPoint(row) {
  let point = null;
  for (const task of row.tasks.filter((t) => t.id)) {
    const lsa = await getTaskLsa(task.id);
    point = point || pointThere(lsa.points, row.name) || await addMeasurementPoint(row.position.id, {
      name: row.name.trim(), kind: "condition", unit: row.unit.trim(), source: "manual", tag: "",
      alarm_above: typed(row.alarm_above), alarm_below: typed(row.alarm_below), range_min: null, range_max: null,
    });
    const tools = (lsa.task?.resources?.tools || []).filter((x) => !x.point_id);
    await updateMaintenanceTask(task.id, { resources: { tools: [...tools, { name: point.name, qty: 1, note: "", point_id: point.id }] } });
  }
}
