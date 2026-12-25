import { useEffect, useState } from "react";
import { getJobHistory } from "../api.js";
import { correctionLines, lineBy } from "../jobRecord.js";
import { formatDateTime } from "../dates.js";
import { fmtDate } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import Loading from "./ui/Loading.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import Callout from "./ui/Callout.jsx";

// A job's record: who did what on it (docs/design-system/components/JobRecord.md).

// Who ticked or answered a checklist's line, and the day, beside it. Nothing when it doesn't say.
export function LineBy({ line }) {
  const text = lineBy(line);
  return text ? <span className="text-muted sm wrap-anywhere">{text}</span> : null;
}

// Each time a job's close was put right or undone, a muted line each.
export function CloseCorrections({ wo }) {
  return correctionLines(wo).map((text, i) => <p key={i} className="text-muted sm m-0 wrap-anywhere">{text}</p>);
}

// Everything that happened on a job, newest first. It's read when it's opened, and again when the job changes.
export default function JobHistory({ wo }) {
  const [open, setOpen] = useState(false);
  const [read, setRead] = useState({ rows: null, error: null });
  useEffect(() => {
    if (!open) return undefined;
    let on = true;
    getJobHistory(wo.id).then((d) => on && setRead({ rows: d.rows, error: null }), (e) => on && setRead({ rows: null, error: e.message }));
    return () => { on = false; };
  }, [open, wo]);
  return (
    <Panel.Section title="History" headingLevel={2} page open={open} onToggle={setOpen}>
      {read.error && <Callout tone="danger">{read.error}</Callout>}
      {!read.rows && !read.error && <Loading rows={3} />}
      {read.rows && (
        <ScrollCue><table className="table">
          <thead><tr><th>When</th><th>What</th><th>Who</th></tr></thead>
          <tbody>{read.rows.map((r, i) => (
            <tr key={i}>
              <td>{formatDateTime(r.at)}</td>
              <td className="wrap-anywhere">{r.text}{r.on ? ` (for ${fmtDate(r.on)})` : ""}
                {r.more.map((x, n) => <div key={n} className="text-muted sm">{x}</div>)}</td>
              <td>{r.by_name || "—"}</td>
            </tr>
          ))}</tbody>
        </table></ScrollCue>
      )}
    </Panel.Section>
  );
}
