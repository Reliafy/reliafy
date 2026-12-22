// The diagram's newest simulation run, on a Calculator with no answer yet: a run started here and
// finished while its reader was elsewhere had no trace on this page (SYS-SIM-01).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listRbdRuns } from "../../../api.js";
import { lastRunText, runsPath } from "../../../rbdRuns.js";
import { hoursPerUnit } from "../../../components/rbdModelText.js";
import { windowLabelOf } from "./calcInputs.js";

export default function LastRun({ rbdId }) {
  const [run, setRun] = useState(null);
  useEffect(() => {
    let live = true;
    // Not read: the Calculator stands without it.
    listRbdRuns({ rbdId, limit: 1 }).then((d) => live && setRun(d.runs?.[0] || null)).catch(() => {});
    return () => { live = false; };
  }, [rbdId]);
  const text = lastRunText(run, run ? windowLabelOf(run.window, hoursPerUnit(run.unit), run.unit) : null);
  if (!text) return null;
  return (
    <div className="rbd-saved-note text-muted sm" role="status">
      <span>{text}</span>
      <Link to={`/systems/runs/${run.run_id}`}>Open it</Link>
      <Link to={runsPath(rbdId)}>All runs</Link>
    </div>
  );
}
