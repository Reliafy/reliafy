import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listMyRequests } from "../api.js";
import { outcome, requestPath } from "../maintenanceRequests.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { fmtDate } from "./MaintenanceParts.jsx";
import Chip from "./ui/Chip.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Section from "./ui/Section.jsx";

// My work's last list: the problems I've reported and what became of each (waiting, its job and when that's planned
// for, done, or declined and why). Nothing for somebody who has reported none. `stamp`: read again when it changes.
export default function WhatIReported({ stamp = 0 }) {
  const { workspace } = useWorkspace();
  const [rows, setRows] = useState([]);
  const [error, setError] = useState(null);
  const [again, setAgain] = useState(0);
  useEffect(() => {
    let live = true;
    setError(null);
    listMyRequests().then((d) => live && setRows(d.requests), (e) => live && setError(e));
    return () => { live = false; };
  }, [workspace, stamp, again]);
  if (error) return <LoadFailed what="Couldn't load what you reported." error={error} onRetry={() => setAgain((n) => n + 1)} />;
  if (!rows.length) return null;
  return (
    <Section className="ruled" title="What you reported" headingLevel={2} count={rows.length}>
      <ul className="maint-cards">
        {rows.map((r) => {
          const o = outcome(r, fmtDate);
          return (
            <li key={r.id}>
              <Link to={requestPath(r.id)} className="maint-card-row">
                <span className="maint-card-title">{r.title} <Chip tone={o.tone}>{o.label}</Chip></span>
                <span className="maint-card-meta text-muted sm">
                  {[o.job && `job #${o.job.number}${o.text ? `, ${o.text}` : ""}`, !o.job && o.text, r.on?.name, `reported ${fmtDate(r.made_on)}`].filter(Boolean).join(" · ")}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </Section>
  );
}
