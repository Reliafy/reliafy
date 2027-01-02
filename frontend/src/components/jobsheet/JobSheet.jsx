import { KINDS } from "../WorkActions.jsx";
import { actionKinds } from "../../maintenanceSubjects.js";
import { formatDate } from "../../dates.js";
import {
  assetText, beforeOf, factsOf, isRecord, jobAddress, needOf, partRows, photosText, readingsOf, relatedOnPaper, sheetName, workOf,
} from "../../jobSheet.js";
import { correctionLines, notesOf } from "../../jobRecord.js";
import { qrPath } from "../../qr.js";
import "./JobSheet.css";

// One job on paper: what it's on, what must be in place first, what to do with a box for each step and a blank
// for each number, what to bring, and room to write what was done. Black on white, whatever the theme. A closed
// or cancelled one prints as a record, with nothing to fill in. It's a table only so that its first row, saying
// which job this is, is printed again at the top of each page it runs to.
export default function JobSheet({ sheet: s, printed, workspace }) {
  const record = isRecord(s);
  const work = workOf(s);
  const parts = partRows(s);
  const readings = readingsOf(s);
  const needs = needOf(s);
  const related = relatedOnPaper(s);
  return (
    <article className="jsheet" data-theme="light" aria-label={sheetName(s)}>
      <table role="presentation">
        <thead>
          <tr><td>
            <div className="jsheet-strip"><span>{sheetName(s)}{assetText(s) ? ` · ${assetText(s)}` : ""}</span>
              <span>{[workspace, `printed ${formatDate(printed)}`].filter(Boolean).join(" · ")}</span></div>
          </td></tr>
        </thead>
        <tbody>
          <tr><td>
            <div className="jsheet-head cluster flex-nowrap items-start justify-between gap-4">
              <div>
                <h2>{sheetName(s)}</h2>
                <Rows rows={factsOf(s, printed)} />
              </div>
              <Code id={s.id} photos={photosText(s)} />
            </div>
            {s.status === "cancelled" && <p className="jsheet-say">Cancelled{s.cancel_reason ? `: ${s.cancel_reason}` : "."}</p>}
            {related.length > 0 && <p className="jsheet-say">{related.join(". ")}.</p>}
            <Before s={s} record={record} />
            {s.notes && (
              <section><h3>Notes</h3>{notesOf(s).map((n, i) => (
                <p key={i} className="jsheet-words">{n.text}{n.by && <span className="text-muted sm"> · {n.by}</span>}</p>
              ))}</section>
            )}
            <Work work={work} record={record} />
            {needs.length > 0 && <section><h3>What it needs</h3><Rows rows={needs} /></section>}
            {(parts.length > 0 || !record) && <Parts parts={parts} record={record} />}
            {readings.length > 0 && <Readings readings={readings} record={record} />}
            {record ? <Done s={s} /> : <ToFillIn s={s} />}
          </td></tr>
        </tbody>
      </table>
    </article>
  );
}

function Rows({ rows }) {
  return <dl className="jsheet-rows">{rows.map((r) => <div key={r.label + r.text}><dt className="text-muted sm">{r.label}</dt><dd>{r.text}</dd></div>)}</dl>;
}

// The job's page, for a phone. It holds the page's address and nothing about the job. `photos`: that it has some,
// as they're on its page and not on paper.
function Code({ id, photos }) {
  const { size, d } = qrPath(jobAddress(id, window.location.origin));
  return (
    <figure className="jsheet-code">
      <svg viewBox={`0 0 ${size} ${size}`} role="img" aria-label="A code that opens this work order" shapeRendering="crispEdges"><path d={d} /></svg>
      <figcaption>Opens this job{photos && <span>{photos}</span>}</figcaption>
    </figure>
  );
}

// A box to tick, ticked when it was answered already.
function Box({ on, label }) {
  return (
    <span className="cluster inline-flex flex-nowrap items-start gap-1-5">
      <span className="jsheet-box" aria-hidden="true">{on ? "✓" : ""}</span>
      {label}{on && <span className="sr-only"> (ticked)</span>}
    </span>
  );
}

const Blank = ({ wide }) => <span className={`jsheet-blank${wide ? " wide" : ""}`} />;

function Before({ s, record }) {
  const first = beforeOf(s);
  if (!first) return null;
  return (
    <section className="jsheet-first">
      <h3>Before you start</h3>
      <ul>
        {first.rows.map((r) => (
          <li key={r.label + r.text}>{record ? null : <Box />}<span><strong>{r.label}:</strong> {r.text}{r.on ? ` (${r.on})` : ""}</span></li>
        ))}
        {first.waits.map((w) => <li key={w}>{record ? null : <Box />}<span><strong>Waits for:</strong> {w}, which isn&apos;t done yet</span></li>)}
      </ul>
      {first.law && <p><strong>Required by law</strong>{first.law.length ? `: ${first.law.join("; ")}` : ""}</p>}
      {first.warranty && <p>{first.warranty}</p>}
      {first.changed.map((c) => (
        <p key={`now ${c.name}`}>{c.name ? `“${c.name}”` : "Its task"} has changed since this job was raised: {c.text}. Check which applies.</p>
      ))}
    </section>
  );
}

function Step({ line: c }) {
  return (
    <li className={c.step ? "step" : undefined}>
      {c.kind === "tick" ? <Box on={c.boxes[0].on} /> : <span className="jsheet-bullet" aria-hidden="true">•</span>}
      <span className="jsheet-step">
        <span>{c.text}{c.note ? ` (${c.note})` : ""}{c.by && <span className="text-muted sm"> · {c.by}</span>}</span>
        {c.kind === "number" ? (
          <span className="cluster inline-flex gap-3">{c.answer || <><Blank /> {c.unit}</>}{c.limits && <span> ({c.limits})</span>}</span>
        ) : c.kind !== "tick" && <span className="cluster inline-flex gap-3">{c.boxes.map((b) => <Box key={b.label} {...b} />)}</span>}
      </span>
    </li>
  );
}

function Work({ work, record }) {
  if (!work.groups) {
    if (!work.instructions && !work.lines.length) return null;
    return (
      <section>
        <h3>What to do</h3>
        {work.instructions && <p className="jsheet-words">{work.instructions}</p>}
        {work.lines.length > 0 && <ul className="jsheet-steps">{work.lines.map((c, i) => <Step key={i} line={c} />)}</ul>}
      </section>
    );
  }
  return (
    <section>
      <h3>What to do</h3>
      {work.instructions && <p className="jsheet-words">{work.instructions}</p>}
      {work.groups.map((g) => (
        <div key={g.key} className="jsheet-place">
          <h4>{g.where}</h4>
          {g.lines.map((line) => (
            <div key={line.key} className="jsheet-line">
              <p className="cluster justify-between gap-3"><strong>{line.name}</strong>
                <span className="cluster inline-flex gap-3">{line.boxes.map((b) => <Box key={b.label} {...b} />)}</span></p>
              {line.permits && <p><strong>Permits:</strong> {line.permits}</p>}
              {line.isolation && <p><strong>Isolation:</strong> {line.isolation}</p>}
              {line.instructions && <p className="jsheet-words">{line.instructions}</p>}
              {line.own.map((r) => <p key={r.label}><strong>{r.label}:</strong> {r.text}</p>)}
              {line.steps.length > 0 && <ul className="jsheet-steps">{line.steps.map((c, i) => <Step key={i} line={c} />)}</ul>}
              {line.by && <p className="text-muted sm">{line.by}</p>}
              {line.said ? <p>{line.said}</p> : !record && <p className="jsheet-fill"><span>What was wrong, or why not</span><Blank wide /></p>}
            </div>
          ))}
        </div>
      ))}
      {work.takenOff.map((text) => <p key={text}>{text}</p>)}
    </section>
  );
}

// The parts to fetch, with room for what nobody planned; only that room when none are planned.
function Parts({ parts, record }) {
  const planned = parts.length > 0;
  const got = planned && !record;
  return (
    <section>
      <h3>{planned ? "Parts" : "Parts used"}</h3>
      <table className="table table-compact">
        <thead><tr>
          {got && <th className="jsheet-tick-col">Got it</th>}<th>Part</th><th className="jsheet-short-col">Quantity</th><th className="jsheet-name-col">From</th>
          {planned && <th className="jsheet-short-col">Used</th>}
        </tr></thead>
        <tbody>
          {parts.map((p, i) => (
            <tr key={i}>
              {got && <td><Box on={p.used} /></td>}
              <td>{[p.number, p.name].filter(Boolean).join(" · ")}</td><td>{p.quantity}</td><td>{p.from}</td><td>{p.used ? p.quantity || "Yes" : ""}</td>
            </tr>
          ))}
          {!record && [0, 1].map((i) => <tr key={`more ${i}`} className="is-blank">{got && <td />}<td /><td /><td />{planned && <td />}</tr>)}
        </tbody>
      </table>
    </section>
  );
}

function Readings({ readings, record }) {
  return (
    <section>
      <h3>Readings and settings</h3>
      <table className="table table-compact">
        <thead><tr><th>What</th><th className="jsheet-name-col">Should be</th><th className="jsheet-short-col">Last</th><th className="jsheet-name-col">Now</th></tr></thead>
        <tbody>
          {readings.map((r) => (
            <tr key={r.id} className={record ? undefined : "is-blank"}>
              <td>{r.name}{r.unit ? ` (${r.unit})` : ""}</td><td>{r.limits}</td><td>{r.last}</td><td>{r.recorded?.value ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

const FOUND = ["OK", "Degraded", "Found failed"];

// Room to write what was done, for whoever puts it in afterwards: the same questions the job's page asks to close it.
function ToFillIn({ s }) {
  const kinds = s.package ? [] : actionKinds(KINDS, s);
  return (
    <section className="jsheet-fillin">
      <h3>What was done</h3>
      {kinds.length > 0 && (
        <>
          <p className="cluster gap-3 items-start">{kinds.map((k) => <Box key={k.id} label={k.label} />)}</p>
          <p className="cluster gap-3 items-start"><span>Inspected, and found</span>{FOUND.map((x) => <Box key={x} label={x} />)}</p>
          <p className="jsheet-fill"><span>What failed, and why</span><Blank wide /></p>
          {kinds.some((k) => k.id === "replace") && <p className="jsheet-fill"><span>Serial number fitted</span><Blank wide /></p>}
        </>
      )}
      <p className="jsheet-fill"><span>Stopped from (day and time)</span><Blank wide /><span>to</span><Blank wide /></p>
      <table className="table table-compact">
        <thead><tr><th>Who</th><th className="jsheet-name-col">Day</th><th className="jsheet-name-col">Hours</th></tr></thead>
        <tbody>{[0, 1, 2].map((i) => <tr key={i} className="is-blank"><td /><td /><td /></tr>)}</tbody>
      </table>
      <p>Notes</p>
      <div className="jsheet-ruled" aria-hidden="true">{[0, 1, 2, 3].map((i) => <span key={i} />)}</div>
      <p className="jsheet-fill"><span>Done by</span><Blank wide /><span>Signed</span><Blank wide /><span>Date</span><Blank /></p>
    </section>
  );
}

// A finished job: what its page says was done.
function Done({ s }) {
  const actions = s.actions || [];
  const put = correctionLines(s);
  if (s.status === "cancelled" || (!actions.length && !s.close_notes && !put.length)) return null;
  const itemText = (x) => x.name + (x.serial ? ` (${x.serial})` : "");
  return (
    <section>
      <h3>What was done</h3>
      <ul className="jsheet-steps">
        {actions.map((a) => (
          <li key={a.id}><span className="jsheet-bullet" aria-hidden="true">•</span><span>{[
            KINDS.find((k) => k.id === a.kind)?.label || a.kind, a.position && `on ${a.position.name}`,
            a.finding && `finding: ${a.finding.replace("_", " ")}`, a.failure_mode && `failure mode: ${a.failure_mode.text}`,
            a.removed && `out: ${itemText(a.removed)}`, a.fitted && `in: ${itemText(a.fitted)}`, a.notes].filter(Boolean).join(" · ")}</span></li>
        ))}
      </ul>
      {s.close_notes && <p className="jsheet-words">{s.close_notes}</p>}
      {put.map((text) => <p key={text} className="jsheet-words">{text}</p>)}
    </section>
  );
}
