import { Fragment } from "react";
import Callout from "./ui/Callout.jsx";
import Fold from "./ui/Fold.jsx";
import Panel from "./Panel.jsx";
import { copiedNote, needsOf, needsRows, needsSummary, safetyOf, togetherRows, whyRows } from "../jobNeeds.js";

const isOpen = (wo) => !["closed", "cancelled"].includes(wo.status);

// What must be in place before the work starts: its permits and isolation, first on the job's page
// while it's open. On a package's job each says which lines it's for. Nothing recorded: nothing here
// (What it needs says so).
export function JobSafety({ wo }) {
  const safety = isOpen(wo) ? safetyOf(wo) : null;
  if (!safety) return null;
  return (
    <Callout tone="warning" role={null} title="Before you start" className="mt-3">
      {safety.rows.map((r) => (
        <p key={`${r.label}${r.text}`} className="m-0 wrap-anywhere">
          <strong>{r.label}: {r.text}</strong>{r.on ? ` (${r.on})` : ""}
        </p>
      ))}
      {safety.changed.map((c) => (
        <p key={`now ${c.name}`} className="mb-0 mt-1 wrap-anywhere">
          {c.name ? `“${c.name}”` : "Its task"} has changed since this job was raised: {c.text}. Check which applies.
        </p>
      ))}
    </Callout>
  );
}

// The rest of what the work needs, and why it's done: one task's, or a package's lines added up (each
// line has its own under it: LineNeeds).
export function JobNeeds({ wo }) {
  const needs = wo.needs;
  if (!needs) return null;
  const open = isOpen(wo);
  // A copy of a package's job has several entries, as the package did, and no lines to fold each under.
  const several = !wo.package && needs.tasks.length > 1;
  const one = wo.package || several ? null : needs.tasks[0];
  const rows = one ? needsRows(one, { safety: !open }) : togetherRows(needs, { safety: !open });
  const why = one ? whyRows(one.why) : [];
  const note = copiedNote(needs);
  const safe = safetyOf(wo);
  return (
    <Panel.Section title={wo.package ? "What the visit needs" : "What it needs"} headingLevel={2} page>
      {rows.length + why.length > 0 && <Rows rows={rows} why={why} />}
      {!safe && <p className="text-muted">{one ? "No permits or isolation are recorded on its task." : "No permits or isolation are recorded on its tasks."}</p>}
      {note && <p className="text-muted">{note}</p>}
      {several && needs.tasks.map((t, i) => <EntryNeeds key={i} entry={t} />)}
    </Panel.Section>
  );
}

// One line's needs and why, folded under it on a package's job (its permits and isolation are on the
// line itself).
export function LineNeeds({ wo, taskId }) {
  return <EntryNeeds entry={needsOf(wo, taskId)} />;
}

function EntryNeeds({ entry }) {
  const rows = needsRows(entry);
  const why = whyRows(entry?.why);
  if (!rows.length && !why.length) return null;
  return (
    <Fold title="What it needs and why" summary={needsSummary(rows)} label={`What ${entry.name} needs`}>
      <Rows rows={rows} why={why} />
    </Fold>
  );
}

function Rows({ rows, why }) {
  return (
    <dl className="maint-dl">
      {[...rows, ...why].map((r) => (
        <Fragment key={r.label}><dt>{r.label}</dt><dd>{r.text}</dd></Fragment>
      ))}
    </dl>
  );
}
