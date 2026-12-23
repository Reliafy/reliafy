import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listFailureReports, listMaintenanceWorkOrders } from "../api.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { shortened } from "../changes.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import {
  ACTION_STATUSES, MAX_WHYS, RESULTS, ROOT_CAUSES, actionWhoText, closeBlock, consequenceLabel, fmtWhen, investigationBody, itemText, repeatSentence,
  reportLink, resultLabel, rootCauseLabel,
} from "../failureReports.js";
import { LINK_LABELS, checkPlanText, leavesApp, otherDay, ownPart, positionPath, sinceDays, whoDidWhat } from "../reportHandover.js";
import { formatCount } from "../format.js";
import { SHORT_TEXT, tooLong } from "../maintenanceText.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { explorerCmms } from "../explorerTabs.js";
import usePhone from "../usePhone.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import { LONG_TEXT, PersonField } from "./FailureReportForms.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import ClampLines from "./ui/ClampLines.jsx";
import MoreMenu from "./ui/MoreMenu.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { Radio, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Section from "./ui/Section.jsx";

// The cards of one failure report (FailureReportDetail.jsx, FailureReportPrint.jsx), in order: where it stands,
// the facts, notes and questions, the investigation and the analyses behind it, the corrective actions, the
// verification, and how it ends (signed off, no fault found, rejected). What's recorded reads as text; a form
// opens when it's asked for.

// What a save did, or why it failed: in the panel's head, or beside the button that was pressed.
export function Said({ message }) {
  return <span className={`fr-msg ${message.tone}`} role="status">{message.text}</span>;
}

// Where it stands: the loop's five steps, each with what's recorded at it, who by and when
// (reportHandover.js standing). A step opens its card; on paper it's only read.
export function Standing({ steps, onGo = null }) {
  return (
    <ol className="fr-standing" aria-label="Where it stands">
      {steps.map((x) => {
        const body = (
          <>
            <span className="fr-stand-k">{x.done && <span aria-hidden="true">✓ </span>}{x.label}</span>
            <span className="fr-stand-v">{x.value}</span>
            {/* A line each; only the date that has passed is in the warning colour, and it's the last. */}
            {x.bound && x.bound.split(" · ").map((b, i, all) => (
              <span key={b} className={x.late && i === all.length - 1 ? "fr-stand-b maint-overdue" : "fr-stand-b"}>{b}</span>
            ))}
          </>
        );
        return (
          <li key={x.label} className={x.now ? "now" : undefined} aria-current={x.now ? "step" : undefined}>
            {onGo && x.key ? <button type="button" className="plain fr-stand" onClick={() => onGo(x.key)}>{body}</button> : <div className="fr-stand">{body}</div>}
          </li>
        );
      })}
    </ol>
  );
}

// What it's about, across: when, who found it, the item, how it failed.
export function ReportFacts({ report, position = false }) {
  const fm = report.failure_mode;
  const item = itemText(report.item);
  const earlier = report.earlier_here;
  return (
    <Panel.Facts className="fr-facts" facts={[
      { key: "when", label: "Happened", value: fmtDate(report.occurred_on), bound: report.filed_on !== report.occurred_on ? `reported ${fmtDate(report.filed_on)}` : null },
      { key: "who", label: "Found by", value: report.found_by || "Not said" },
      position && { key: "position", label: "Position", value: positionPath(report.position) || "—" },
      { key: "item", label: "Item", value: item || "None", bound: item ? null : "nothing was fitted here at the time" },
      report.fitted_since && { key: "since", label: "Fitted since", value: itemText({ ...report.fitted_since.item, exists: true }), bound: `from ${fmtDate(report.fitted_since.from)}${report.fitted_since.recorded_by ? `, recorded by ${report.fitted_since.recorded_by}` : ""}` },
      { key: "mode", label: "Failure mode", value: fm ? fm.text : "Not known",
        bound: fm ? [fm.on && `analysed on ${fm.on.name}`, fm.ad_hoc && "not in the RCM"].filter(Boolean).join(" · ") || null : null },
      { key: "consequence", label: "Consequence", value: consequenceLabel(report.consequence) },
      // The same position's failures before this one: only the old reports said there had been a repeat.
      earlier?.count > 0 && { key: "earlier", label: "Earlier failures here", value: formatCount(earlier.count), bound: earlier.latest.map((d, i) => (
        <span key={d.id}>{i > 0 && " · "}<span className="fr-nowrap"><Link to={reportLink(d)} state={{ treeDetail: d.position_id }} title={d.title}>{d.label}</Link> {fmtDate(d.occurred_on)}</span></span>)) },
      report.duplicates?.length > 0 && { key: "also", label: "Also reported as", value: report.duplicates.map((d, i) => (
        <span key={d.id}>{i > 0 && ", "}<Link to={reportLink(d)} state={{ treeDetail: d.position_id }}>{d.label} {d.title}</Link>{d.found_by ? ` (${d.found_by})` : ""}</span>)) },
    ].filter(Boolean)} />
  );
}

// Dated notes and what each person was asked, oldest first, each with who wrote it: nobody edits anyone
// else's words. The latest few, the earlier ones a click away (`all`: every one, on paper).
const LATEST = 2;
export function Notes({ notes, canAdd, busy, said, onAdd, all = false }) {
  const [text, setText] = useState("");
  const [writing, setWriting] = useState(false);
  const [earlier, setEarlier] = useState(all);
  const hidden = earlier || notes.length <= LATEST + 1 ? 0 : notes.length - LATEST;
  const add = async () => { if (await onAdd(text.trim())) { setText(""); setWriting(false); } };
  return (
    <>
      {hidden > 0 && <div><Button variant="link" size="sm" onClick={() => setEarlier(true)}>Show {hidden} earlier</Button></div>}
      {notes.length ? (
        <ul className="fr-notes">
          {notes.slice(hidden).map((n) => (
            <li key={n.id}>
              <span className="text-muted sm"><strong>{n.by || "Somebody"}</strong>{n.to ? <> asked <strong>{n.to}</strong></> : ""} · {fmtWhen(n.at)}</span>
              {all ? <p className="fr-pre">{n.text}</p> : <ClampLines text={n.text} lines={6} what="the note" textClassName="fr-note" />}
            </li>
          ))}
        </ul>
      ) : <EmptyState inline>None yet.</EmptyState>}
      {canAdd && !writing && (
        <div className="actions justify-end">
          {said && <Said message={said} />}
          <Button variant="secondary" onClick={() => setWriting(true)} disabled={busy}>Add a note</Button>
        </div>
      )}
      {canAdd && writing && (
        <div className="fr-form stack gap-2">
          <Field label="Note" text={text} max={LONG_TEXT} help="Dated, with your name on it.">
            <TextArea autoFocus rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          </Field>
          <div className="actions justify-end">
            {said && <Said message={said} />}
            <Button variant="ghost" onClick={() => setWriting(false)} disabled={busy}>Cancel</Button>
            <Button onClick={add} disabled={busy || !text.trim() || tooLong(text, LONG_TEXT)}>{busy ? "Saving…" : "Save note"}</Button>
          </div>
        </div>
      )}
    </>
  );
}

// The analyses behind the report: each opens for everyone in the workspace.
export function Attached({ report, editable, busy, said, onAttach, onDetach }) {
  const confirm = useConfirm();
  const links = report.links || [];
  const off = async (x) => {
    if (await confirm({ title: `Take off “${x.title}”?`, body: "The analysis itself isn't touched.", confirmLabel: "Take it off" })) onDetach(x.id);
  };
  if (!links.length && !editable) return null;
  return (
    <Section headingLevel={4} title="Analyses behind it" className="fr-attached"
             action={editable ? { label: "Attach an analysis…", onClick: onAttach, disabled: busy } : null}>
      {!links.length && <EmptyState inline>None attached.</EmptyState>}
      {said && <Said message={said} />}
      {links.length > 0 && (
        <ul className="fr-links">
          {links.map((x) => (
            <li key={x.id} className="cluster flex-nowrap items-baseline justify-between gap-3">
              <div className="fr-ref">
                {LINK_LABELS[x.kind] || LINK_LABELS.link}: {leavesApp(x.url) ? <a href={x.url} target="_blank" rel="noopener noreferrer">{x.title}</a> : <Link to={x.url}>{x.title}</Link>}
                <div className="text-muted sm">Attached by {x.by || "somebody"}, {fmtDate(x.on)}</div>
              </div>
              {editable && <button type="button" className="link sm" disabled={busy} aria-label={`Take off ${x.title}`} onClick={() => off(x)}>Take off</button>}
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function InvestigationFacts({ inv }) {
  return (
    <Panel.Facts label="Investigation" facts={[
      inv.notes && { key: "notes", label: "What was found", text: true, value: <span className="fr-pre">{inv.notes}</span> },
      { key: "cause", label: "Root cause", text: true, value: [rootCauseLabel(inv.root_cause_category), inv.root_cause].filter(Boolean).join(": ") || "Not said" },
      inv.whys?.length > 0 && { key: "whys", label: "The whys", text: true, value: <ol className="fr-whys-read">{inv.whys.map((w, i) => <li key={i}>{w}</li>)}</ol> },
      inv.on && { key: "on", label: "Recorded", value: fmtDate(inv.on), bound: inv.by ? `by ${inv.by}` : null },
    ]} />
  );
}

export function Investigation({ report, editable, onSave, busy, said, next }) {
  const inv = report.investigation;
  // What's recorded reads as text; the form is for writing it (straight away while there's nothing to read).
  const [editing, setEditing] = useState(false);
  const [notes, setNotes] = useState(inv?.notes || "");
  const [category, setCategory] = useState(inv?.root_cause_category || "");
  const [rootCause, setRootCause] = useState(inv?.root_cause || "");
  const [whys, setWhys] = useState(inv?.whys?.length ? inv.whys : [""]);
  useEffect(() => {
    setNotes(inv?.notes || "");
    setCategory(inv?.root_cause_category || "");
    setRootCause(inv?.root_cause || "");
    setWhys(inv?.whys?.length ? inv.whys : [""]);
  }, [inv]);
  if (!editable && !inv) return <EmptyState inline>Not investigated.</EmptyState>;
  if (inv && !(editable && editing)) {
    return (
      <>
        <InvestigationFacts inv={inv} />
        {editable && (
          <div className="actions justify-end">
            {said && <Said message={said} />}
            {next && <Button variant="secondary" onClick={next} disabled={busy}>Mark as investigating</Button>}
            <Button variant="secondary" onClick={() => setEditing(true)} disabled={busy}>Edit investigation</Button>
          </div>
        )}
      </>
    );
  }
  const setWhy = (i, v) => setWhys((w) => w.map((x, j) => (j === i ? v : x)));
  const save = async () => { if (await onSave(investigationBody(inv, { notes, category, rootCause, whys }))) setEditing(false); };
  const tooMuch = tooLong(notes, LONG_TEXT) || tooLong(rootCause, LONG_TEXT) || whys.some((w) => tooLong(w, LONG_TEXT));
  return (
    <div className="rcm-form fr-form">
      <Field label="What was found" text={notes} max={LONG_TEXT} help="What was inspected, measured or taken apart, and what it showed.">
        <TextArea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      <div className="fr-modal-row fr-row-cause">
        <Field label="Root cause category">
          <Select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">Not said yet</option>
            {ROOT_CAUSES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </Select>
        </Field>
        <Field label="Root cause" text={rootCause} max={LONG_TEXT}>
          <TextArea value={rootCause} placeholder="e.g. Fan belt fitted too tight at the last service" onChange={(e) => setRootCause(e.target.value)} />
        </Field>
      </div>
      <fieldset className="fr-whys">
        <legend>The whys <span className="text-muted sm">(ask why until the cause is something you can change; up to {MAX_WHYS})</span></legend>
        <ol>
          {whys.map((w, i) => (
            <li key={i}>
              <TextArea value={w} aria-label={`Why ${i + 1}`} placeholder={i === 0 ? "Why did it fail?" : "Why was that?"}
                         onChange={(e) => setWhy(i, e.target.value)} />
              {whys.length > 1 && (
                <button type="button" className="secondary sm" aria-label={`Remove why ${i + 1}`}
                        onClick={() => setWhys((x) => x.filter((_, j) => j !== i))}>✕</button>
              )}
            </li>
          ))}
        </ol>
        {whys.length < MAX_WHYS && (
          <button type="button" className="secondary sm" onClick={() => setWhys((x) => [...x, ""])}>Add a why</button>
        )}
      </fieldset>
      <div className="actions justify-end">
        {said && <Said message={said} />}
        {editing && <Button variant="ghost" onClick={() => setEditing(false)} disabled={busy}>Cancel</Button>}
        <button type="button" onClick={save} disabled={busy || tooMuch}>{busy ? "Saving…" : "Save investigation"}</button>
      </div>
    </div>
  );
}

// The work orders a corrective action can link: those on the report's position or its
// item, open ones first, then the latest closed.
function useReportWorkOrders(report, enabled) {
  const [wos, setWos] = useState([]);
  const ids = [report.position?.id, report.item?.id].filter(Boolean).join(",");
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    const wanted = new Set(ids.split(","));
    Promise.all([listMaintenanceWorkOrders({ status: "open" }), listMaintenanceWorkOrders({ status: "done", limit: 200 })])
      .then(([o, d]) => {
        if (!live) return;
        const rows = [...(o.work_orders || []), ...(d.work_orders || [])].filter((w) => wanted.has(w.subject?.id));
        setWos(rows);
      })
      .catch(() => live && setWos([]));
    return () => { live = false; };
  }, [ids, enabled]);
  return wos;
}

function woText(w) {
  return `#${w.number} ${w.title}${w.status === "closed" ? " (closed)" : w.status === "cancelled" ? " (cancelled)" : ""}`;
}

// A reference kept elsewhere: a web address opens, anything else is text. Either may be long, so it wraps.
function Reference({ text }) {
  return leavesApp(text) ? <a className="fr-ref" href={text} target="_blank" rel="noopener noreferrer">{text}</a> : <span className="fr-ref">{text}</span>;
}

export function Actions({ report, editable, today, members, onAdd, onUpdate, onRaise, onDone, onDrop, onEdit, busy, said, next }) {
  const [adding, setAdding] = useState(false);
  const [what, setWhat] = useState("");
  const [owner, setOwner] = useState({ name: "", uid: null });
  const [due, setDue] = useState("");
  const [ref, setRef] = useState("");
  const [woId, setWoId] = useState("");
  const actions = report.actions || [];
  // Work management off (workManagement.js): an action keeps a reference kept elsewhere
  // and is marked done here; no work order is raised, linked or shown.
  // Work orders: with work management on, and for an account that has them (not one with the tree
  // and failure reports alone, explorerTabs.js explorerCmms): else a reference kept elsewhere.
  const workOrders = useWorkManagementOn() && explorerCmms();
  const wos = useReportWorkOrders(report, editable && workOrders);
  const form = adding || !actions.length;
  const add = async () => {
    const ok = await onAdd({ what: what.trim(), owner: owner.name.trim(), due: due || null, work_order_ref: ref.trim(),
      work_order_id: woId || null });
    if (!ok) return; // the reason is said; what was typed stays to try again
    setWhat(""); setOwner({ name: "", uid: null }); setDue(""); setRef(""); setWoId(""); setAdding(false);
  };
  const menu = (a) => [
    { id: "edit", label: "Edit…", onSelect: () => onEdit(a) },
    { id: "drop", label: "Drop it: not needed any more…", onSelect: () => onDrop(a) },
  ];
  return (
    <>
      {actions.length ? (
        <ul className="fr-actions" aria-label="Corrective actions">
          {actions.map((a) => {
            const late = a.due && a.status === "open" && a.due < today;
            return (
              <li key={a.id} className={a.status !== "open" ? "fr-action-done" : undefined}>
                <div className="fr-action-main">
                  <p className="fr-pre">{a.what}</p>
                  {a.done_note && <p className="fr-pre text-muted sm"><strong>{a.status === "dropped" ? "Dropped" : "Done"}:</strong> {a.done_note}</p>}
                  <p className="fr-action-meta text-muted sm">
                    <span className={`td-pill act-${a.status}`}>{ACTION_STATUSES[a.status] || a.status}</span>
                    <span>{a.owner || "Nobody named"}</span>
                    {a.due && <span className={late ? "maint-overdue" : undefined}>due {fmtDate(a.due)}{late ? " (overdue)" : ""}</span>}
                    {actionWhoText(a, fmtDate) && <span>{actionWhoText(a, fmtDate)}</span>}
                    {a.work_order_ref && <span>reference <Reference text={a.work_order_ref} /></span>}
                    {workOrders && a.work_order && <Link to={workOrderPath(a.work_order.id)}>{woText(a.work_order)}</Link>}
                  </p>
                </div>
                {editable && (
                  <div className="fr-action-btns">
                    {workOrders && !a.work_order && a.status === "open" && !a.work_order_ref && (
                      <Button variant="secondary" size="sm" disabled={busy} onClick={() => onRaise(a.id)}>Raise work order</Button>
                    )}
                    {a.status === "open" ? (
                      <>
                        <Button variant="secondary" size="sm" disabled={busy} onClick={() => onDone(a)}>Done…</Button>
                        <MoreMenu label={`More for: ${a.what.slice(0, 60)}`} items={menu(a)} disabled={busy} />
                      </>
                    ) : (
                      <Button variant="secondary" size="sm" disabled={busy} onClick={() => onUpdate(a.id, { status: "open", done_on: null }, "Open again.")}>Reopen</Button>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      ) : <EmptyState inline>No corrective action yet. What will stop this failure happening again?</EmptyState>}
      {editable && !form && (
        <div className="actions justify-end">
          {said && <Said message={said} />}
          {next && <Button variant="secondary" onClick={next.go} disabled={busy}>Move to {next.name}</Button>}
          <Button variant="secondary" onClick={() => setAdding(true)} disabled={busy}>Add another action</Button>
        </div>
      )}
      {editable && form && (
        <div className="rcm-form fr-form fr-add-action">
          <Field label="What will be done" text={what} max={LONG_TEXT}>
            <TextArea value={what} placeholder="e.g. Fit a new belt and set its tension to 40 N" onChange={(e) => setWhat(e.target.value)} />
          </Field>
          <div className={workOrders ? "fr-modal-row fr-row-3" : "fr-modal-row"}>
            <div><PersonField label="Owner" value={owner} onChange={setOwner} members={members} /></div>
            <Field label="Due" optional>
              <DateInput value={due} onChange={(e) => setDue(e.target.value)} />
            </Field>
            {workOrders && (
              <Field label="Work order" optional>
                <Select value={woId} onChange={(e) => setWoId(e.target.value)}>
                  <option value="">None yet (raise one from the action once added)</option>
                  {wos.map((w) => <option key={w.id} value={w.id}>{woText(w)}</option>)}
                </Select>
              </Field>
            )}
          </div>
          <Field label={workOrders ? "Or a reference kept elsewhere" : "A reference kept elsewhere"} optional text={ref} max={SHORT_TEXT}
                 help="A number or link in another system. An analysis goes under Investigation, above.">
            <TextInput value={ref} onChange={(e) => setRef(e.target.value)} />
          </Field>
          <div className="actions justify-end">
            {said && <Said message={said} />}
            {(owner.uid || (owner.name.trim() && !members?.length)) && (
              <span className="text-muted sm">{owner.uid ? "It goes" : "If they use this workspace, it goes"} on their Home page until it's done. Reliafy doesn't send an email.</span>
            )}
            {adding && <Button variant="ghost" onClick={() => setAdding(false)} disabled={busy}>Cancel</Button>}
            <button type="button" onClick={add} disabled={busy || !what.trim() || tooLong(what, LONG_TEXT) || tooLong(owner.name) || tooLong(ref)}>
              {busy ? "Adding…" : "Add action"}
            </button>
          </div>
        </div>
      )}
    </>
  );
}

function CheckFacts({ v, label = "Verification" }) {
  return (
    <Panel.Facts label={label} facts={[
      { key: "result", label: "Result", value: resultLabel(v.result) },
      { key: "on", label: "Checked on", value: fmtDate(v.verified_on), bound: v.by ? `by ${v.by}` : null },
      v.notes && { key: "notes", label: "Notes", text: true, value: <span className="fr-pre">{v.notes}</span> },
    ]} />
  );
}

// Did it work? First what was to show it (said beforehand), then what's happened since, then who
// looked and what they found. Checking again keeps the earlier check, with its own name and date.
export function Verification({ report, editable, today, onSave, onPlan, busy, said }) {
  const v = report.verification;
  const plan = checkPlanText(report.check, fmtDate);
  const words = report.check?.text;
  const dates = checkPlanText({ ...report.check, text: "" }, fmtDate);
  const check = report.repeat_check;
  const repeat = repeatSentence(check, fmtDate, today);
  const days = sinceDays(check, today);
  // The form opens when it's asked for; straight away only while the report is at this stage.
  const [again, setAgain] = useState(false);
  const [on, setOn] = useState(today || "");
  const [result, setResult] = useState("");
  const [notes, setNotes] = useState("");
  const now = report.status === "verifying" && !v;
  const form = editable && (again || now);
  const save = async () => {
    if (!await onSave({ result, notes: notes.trim(), verified_on: on })) return;
    setAgain(false); setResult(""); setNotes(""); setOn(today || "");
  };
  return (
    <>
      <div className="cluster items-start justify-between gap-3">
        <Panel.Facts label="What will show it worked" facts={[
          { key: "plan", label: "What will show it worked", text: true, value: words ? <span className="fr-pre">{words}</span> : dates || "Not said",
            bound: [words && dates, plan && report.check.by && `said by ${report.check.by}, ${fmtDate(report.check.on)}`].filter(Boolean).join(" · ") || null },
        ]} />
        {editable && <Button variant="secondary" size="sm" onClick={onPlan} disabled={busy}>{plan ? "Change it…" : "Say what will show it worked…"}</Button>}
      </div>
      {editable && !plan && (
        <p className="text-muted sm m-0"><Link to="/strategy/test-planning">Test planning</Link> works out how long it must run without another failure.</p>
      )}
      {repeat && <p className="fr-repeat">{repeat}{days && !check.repeats ? ` ${days} so far.` : ""}{otherDay(report) ? ` The last action was done on ${fmtDate(otherDay(report))}.` : ""}</p>}
      {(report.earlier_checks || []).map((c, i) => <CheckFacts key={i} v={c} label={`Check ${i + 1}`} />)}
      {v && <CheckFacts v={v} />}
      {!v && !editable && <EmptyState inline>Not verified.</EmptyState>}
      {editable && !form && (
        <div className="actions justify-end">
          {said && <Said message={said} />}
          <Button variant="secondary" onClick={() => setAgain(true)} disabled={busy}>{v ? "Check again" : "Record whether it worked…"}</Button>
        </div>
      )}
      {form && (
        <div className="rcm-form fr-form">
          <fieldset className="fr-radios">
            <legend>Did the corrective action work?</legend>
            {RESULTS.map((r) => (
              <Radio key={r.id} className="fr-radio" name="fr-result" value={r.id} checked={result === r.id}
                     onChange={() => setResult(r.id)} label={<span>{r.label}</span>} />
            ))}
          </fieldset>
          <Field label="Checked on">
            <DateInput value={on} max={today || undefined} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Notes" optional text={notes} max={LONG_TEXT} help="What was checked, and how.">
            <TextArea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
          <div className="actions justify-end">
            {said && <Said message={said} />}
            {again && !now && <Button variant="ghost" onClick={() => setAgain(false)} disabled={busy}>Cancel</Button>}
            <button type="button" disabled={busy || !result || !on || tooLong(notes, LONG_TEXT)} onClick={save}>{busy ? "Saving…" : "Save verification"}</button>
          </div>
        </div>
      )}
    </>
  );
}

// Who did what and when, as one table: what a person signing it off reads first (and the printed page's).
// On a phone what was done goes under who did it: as a fourth column it was off the edge. `brief`: each step on a
// line or so, for the printed page, which holds the cause, the actions and the checks in full below; the
// sign-off's own words are nowhere else, so they stay whole.
export function WhoDidWhat({ report, today, brief = false }) {
  const phone = usePhone();
  const rows = whoDidWhat(report, today).map((r) => (brief && !/^(Signed off|No fault found|Rejected) by/.test(r.step) ? { ...r, what: shortened(r.what.replace(/\n+/g, " · "), 120) } : r));
  const when = (r) => (
    <td className="fr-nowrap">
      {r.on ? (r.at && !phone ? fmtWhen(r.at) : fmtDate(r.on)) : r.due ? <span className={r.late ? "maint-overdue" : undefined}>due {fmtDate(r.due)}{r.late ? (phone ? <div>overdue</div> : " (overdue)") : ""}</span> : "—"}
      {r.at && phone && <div className="text-muted sm">{fmtWhen(r.at).split(", ").at(-1)}</div>}
      {r.recorded && <div className="text-muted sm">recorded {fmtDate(r.recorded)}</div>}
    </td>
  );
  if (phone) {
    return (
      <div className="fr-who"><table className="table table-compact">
        <thead><tr><th>Who did what</th><th>When</th></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}><td><span className="text-muted sm">{r.step}</span> {r.who}{r.what && <div className="fr-pre">{r.what}</div>}</td>{when(r)}</tr>
          ))}
        </tbody>
      </table></div>
    );
  }
  return (
    <div className="maint-scroll fr-who">
      <table className="table table-compact">
        <thead><tr><th>Step</th><th>Who</th><th>When</th><th>What</th></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}><td className="fr-nowrap">{r.step}</td><td className="fr-nowrap">{r.who}</td>{when(r)}<td className="fr-action-what"><div className="fr-pre">{r.what || "—"}</div></td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// How it ends: one card for the three ways out, since only one of them is ever used. Ended, it says who did what.
const WAYS = [
  { value: "close", label: "Sign it off" },
  { value: "nff", label: "No fault found" },
  { value: "reject", label: "Reject" },
];
export function Finish({ report, user, today, onClose, onNoFault, onReject, onGive, busy }) {
  const [way, setWay] = useState("close");
  return (
    <>
      <SegmentedControl options={report.to_look_at ? [{ value: "close", label: "Nothing wrong, close it" }, ...WAYS.slice(1)] : WAYS} value={way} onChange={setWay} label="How it ends" size="sm" />
      {way === "close" && <Close report={report} user={user} today={today} busy={busy} onGive={onGive} onClose={onClose} />}
      {way === "nff" && <NoFaultFound busy={busy} onSave={onNoFault} />}
      {way === "reject" && <Reject report={report} busy={busy} onReject={onReject} />}
    </>
  );
}

function Close({ report, user, today, onClose, onGive, busy }) {
  const [note, setNote] = useState("");
  const block = closeBlock(report);
  const who = user?.displayName || user?.email || "you";
  const own = ownPart(report, user);
  const look = report.to_look_at;
  return (
    <div className="rcm-form fr-form">
      {block && <Callout tone="warning">{block}</Callout>}
      {!look && !block && <WhoDidWhat report={report} today={today} />}
      {!block && (
        <Field label={look ? "What was found or done" : "Sign-off note"} optional={!look} text={note} max={LONG_TEXT}>
          <TextArea rows={2} value={note} placeholder={look ? "e.g. A blown lamp in the panel, changed" : "e.g. Belt and pulleys changed; no stop in 60 days"}
                    onChange={(e) => setNote(e.target.value)} />
        </Field>
      )}
      {!block && <p className="text-muted m-0">Closing it signs it off as <strong>{who}</strong>, {fmtDate(today)}.{own && !look ? ` You also ${own}.` : ""}</p>}
      <div className="actions flex-nowrap items-stretch justify-end">
        {onGive && <Button variant="secondary" onClick={onGive} disabled={busy}>Give it back to someone…</Button>}
        <button type="button" disabled={busy || !!block || tooLong(note, LONG_TEXT) || (look && !note.trim())} onClick={() => onClose(note.trim())}>{busy ? "Closing…" : "Close report"}</button>
      </div>
    </div>
  );
}

function Reject({ report, onReject, busy }) {
  const [reason, setReason] = useState("");
  const [duplicateOf, setDuplicateOf] = useState("");
  const [others, setOthers] = useState(null);
  useEffect(() => {
    let live = true;
    listFailureReports({ status: "all", sort: "newest", limit: 200 })
      .then((d) => live && setOthers((d.reports || []).filter((r) => r.id !== report.id)))
      .catch(() => live && setOthers([]));
    return () => { live = false; };
  }, [report.id]);
  return (
    <div className="rcm-form fr-form">
      <Field label="Why it's rejected">
        <TextArea value={reason} placeholder="e.g. Not a failure: the trip was a test" onChange={(e) => setReason(e.target.value)} />
      </Field>
      <Field label="A duplicate of" optional>
        <Select value={duplicateOf} onChange={(e) => setDuplicateOf(e.target.value)}>
          <option value="">Not a duplicate</option>
          {(others || []).map((r) => <option key={r.id} value={r.id}>{r.label} · {r.title}</option>)}
        </Select>
      </Field>
      <div className="actions flex-nowrap items-stretch justify-end">
        <button type="button" className="secondary danger" disabled={busy || !reason.trim()}
                onClick={() => onReject(reason.trim(), duplicateOf || null)}>{busy ? "Rejecting…" : "Reject report"}</button>
      </div>
    </div>
  );
}

// No fault found: the removal was tested and nothing was wrong. The report ends
// here but is kept as a removal (it used a spare and labour), never a failure.
function NoFaultFound({ onSave, busy }) {
  const [finding, setFinding] = useState("");
  const [tested, setTested] = useState("");
  return (
    <div className="rcm-form fr-form">
      <p className="text-muted">Kept as a removal: it doesn't count as a failure in the life data, so a life it ended is counted as still working when it came off.</p>
      <Field label="What the test found">
        <TextArea value={finding} placeholder="e.g. Passed every test, no fault found" onChange={(e) => setFinding(e.target.value)} />
      </Field>
      <Field label="How it was tested (optional)" text={tested} max={SHORT_TEXT}>
        <TextInput value={tested} placeholder="e.g. Bench rig 4, switched on cold, then run for two hours" onChange={(e) => setTested(e.target.value)} />
      </Field>
      <div className="actions flex-nowrap items-stretch justify-end">
        <button type="button" className="secondary" disabled={busy || !finding.trim() || tooLong(tested)}
                onClick={() => onSave(finding.trim(), tested.trim())}>{busy ? "Saving…" : "Record no fault found"}</button>
      </div>
    </div>
  );
}
