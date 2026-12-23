import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listFailureReports, listMaintenanceWorkOrders } from "../api.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import {
  ACTION_STATUSES, MAX_WHYS, RESULTS, ROOT_CAUSES, actionWhoText, closeBlock, fmtWhen, investigationBody, repeatSentence, resultLabel, rootCauseLabel,
} from "../failureReports.js";
import { LINK_LABELS, checkPlanText, leavesApp, ownPart, sinceDays, whoDidWhat } from "../reportHandover.js";
import { SHORT_TEXT, tooLong } from "../maintenanceText.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { explorerCmms } from "../explorerTabs.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import { LONG_TEXT, PersonField } from "./FailureReportForms.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Button from "./ui/Button.jsx";
import MoreMenu from "./ui/MoreMenu.jsx";
import { Radio, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Panel from "./Panel.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// The cards of one failure report (FailureReportDetail.jsx), in the loop's order: notes, the investigation and
// the analyses behind it, the corrective actions, the verification, and how it ends (closed, no fault found,
// rejected). What's recorded reads as text; a form opens when it's asked for.

// What a save did, or why it failed: in the panel's head, or beside the button that was pressed.
export function Said({ message }) {
  return <span className={`fr-msg ${message.tone}`} role="status">{message.text}</span>;
}

// Dated notes, oldest first, each with who wrote it: nobody edits anyone else's words.
export function Notes({ report, canAdd, busy, said, onAdd }) {
  const [text, setText] = useState("");
  const notes = report.notes || [];
  const add = async () => { if (await onAdd(text.trim())) setText(""); };
  return (
    <>
      {notes.length ? (
        <ul className="fr-notes">
          {notes.map((n) => (
            <li key={n.id}>
              <span className="text-muted sm">{n.by || "Somebody"} · {fmtWhen(n.at)}</span>
              <p className="fr-pre">{n.text}</p>
            </li>
          ))}
        </ul>
      ) : <EmptyState inline>No notes yet.</EmptyState>}
      {canAdd && (
        <div className="fr-form stack gap-2">
          <Field label="Add a note" text={text} max={LONG_TEXT} help="Dated, with your name on it.">
            <TextArea rows={2} value={text} onChange={(e) => setText(e.target.value)} />
          </Field>
          <div className="actions justify-end">
            {said && <Said message={said} />}
            <Button variant="secondary" onClick={add} disabled={busy || !text.trim() || tooLong(text, LONG_TEXT)}>{busy ? "Saving…" : "Add note"}</Button>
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
  return (
    <>
      {links.length ? (
        <ul className="fr-links">
          {links.map((x) => (
            <li key={x.id} className="cluster flex-nowrap items-baseline justify-between gap-3">
              <div className="fr-ref">
                {leavesApp(x.url) ? <a href={x.url} target="_blank" rel="noopener noreferrer">{x.title}</a> : <Link to={x.url}>{x.title}</Link>}
                <div className="text-muted sm">{LINK_LABELS[x.kind] || LINK_LABELS.link} · attached by {x.by || "somebody"}, {fmtDate(x.on)}</div>
              </div>
              {editable && <button type="button" className="link sm" disabled={busy} aria-label={`Take off ${x.title}`} onClick={() => off(x)}>Take off</button>}
            </li>
          ))}
        </ul>
      ) : <EmptyState inline>No analysis attached.</EmptyState>}
      {editable && (
        <div className="actions justify-end">
          {said && <Said message={said} />}
          <Button variant="secondary" onClick={onAttach} disabled={busy}>Attach an analysis…</Button>
        </div>
      )}
    </>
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

export function Actions({ report, editable, today, members, onAdd, onUpdate, onRaise, onDone, onEdit, busy, said, next }) {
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
    { id: "drop", label: "Drop it", onSelect: () => onUpdate(a.id, { status: "dropped" }, "Dropped.") },
  ];
  return (
    <>
      {actions.length ? (
        <div className="maint-scroll fr-actions">
          <table className="table">
            <thead>
              <tr><th>What</th><th>Owner</th><th>Due</th>{workOrders && <th>Work order</th>}<th>Status</th>{editable && <th><span className="sr-only">Change</span></th>}</tr>
            </thead>
            <tbody>
              {actions.map((a) => {
                const late = a.due && a.status === "open" && a.due < today;
                return (
                  <tr key={a.id} className={a.status !== "open" ? "fr-action-done" : undefined}>
                    <td className="fr-action-what">
                      <div className="fr-pre">{a.what}</div>
                      {a.done_note && <div className="fr-pre text-muted sm">{a.status === "dropped" ? "Dropped" : "Done"}: {a.done_note}</div>}
                      {a.work_order_ref && <div className="text-muted sm">Reference: <Reference text={a.work_order_ref} /></div>}
                    </td>
                    <td data-label="Owner">{a.owner || <span className="text-muted sm">—</span>}</td>
                    <td data-label="Due" className={late ? "maint-overdue" : "text-muted sm"}>
                      {a.due ? `${fmtDate(a.due)}${late ? " (overdue)" : ""}` : "—"}
                    </td>
                    {workOrders && (
                      <td data-label="Work order">
                        {a.work_order ? <Link to={workOrderPath(a.work_order.id)}>{woText(a.work_order)}</Link>
                          : editable && a.status === "open" && !a.work_order_ref ? (
                            <button type="button" className="secondary sm" disabled={busy} onClick={() => onRaise(a.id)}>Raise work order</button>
                          ) : <span className="text-muted sm">—</span>}
                      </td>
                    )}
                    <td data-label="Status">
                      <span className={`td-pill act-${a.status}`}>{ACTION_STATUSES[a.status] || a.status}</span>
                      {actionWhoText(a, fmtDate) && <div className="text-muted sm">{actionWhoText(a, fmtDate)}</div>}
                    </td>
                    {editable && (
                      <td className="fr-action-btns">
                        {a.status === "open" ? (
                          <>
                            <button type="button" className="secondary sm" disabled={busy} onClick={() => onDone(a)}>Done…</button>
                            <MoreMenu label={`More for: ${a.what.slice(0, 60)}`} items={menu(a)} disabled={busy} />
                          </>
                        ) : (
                          <button type="button" className="secondary sm" disabled={busy} onClick={() => onUpdate(a.id, { status: "open", done_on: null }, "Open again.")}>Reopen</button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : <EmptyState inline>No corrective action yet. What will stop this failure happening again?</EmptyState>}
      {editable && !form && (
        <div className="actions justify-end">
          {said && <Said message={said} />}
          {next && <Button variant="secondary" onClick={next} disabled={busy}>Move to corrective action</Button>}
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
                 help="A number or link in another system. An analysis goes under Analyses, above.">
            <TextInput value={ref} onChange={(e) => setRef(e.target.value)} />
          </Field>
          <div className="actions justify-end">
            {said && <Said message={said} />}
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
  const check = report.repeat_check;
  const repeat = repeatSentence(check, fmtDate, today);
  const running = !!check?.since && !(today && check.since > today);
  const days = sinceDays(check, today);
  const [again, setAgain] = useState(false);
  const [on, setOn] = useState(today || "");
  const [result, setResult] = useState("");
  const [notes, setNotes] = useState("");
  const form = editable && (again || !v);
  const save = async () => {
    if (!await onSave({ result, notes: notes.trim(), verified_on: on })) return;
    setAgain(false); setResult(""); setNotes(""); setOn(today || "");
  };
  return (
    <>
      <Panel.Facts label="What will show it worked" facts={[
        { key: "plan", label: "What will show it worked", text: true, value: plan || "Not said", bound: plan && report.check.by ? `said by ${report.check.by}, ${fmtDate(report.check.on)}` : null },
      ]} />
      {editable && (
        <div className="actions justify-end">
          <Button variant="secondary" size="sm" onClick={onPlan} disabled={busy}>{plan ? "Change it…" : "Say what will show it worked…"}</Button>
        </div>
      )}
      {repeat && <p className={`fr-repeat${check?.repeats ? " maint-overdue" : check?.waiting || !running ? "" : " td-ok"}`}>{repeat}{days && !check.repeats ? ` ${days} so far.` : ""}</p>}
      {(report.earlier_checks || []).map((c, i) => <CheckFacts key={i} v={c} label={`Check ${i + 1}`} />)}
      {v && <CheckFacts v={v} />}
      {!v && !editable && <EmptyState inline>Not verified.</EmptyState>}
      {editable && !form && (
        <div className="actions justify-end">
          {said && <Said message={said} />}
          <Button variant="secondary" onClick={() => setAgain(true)} disabled={busy}>Check again</Button>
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
            {again && <Button variant="ghost" onClick={() => setAgain(false)} disabled={busy}>Cancel</Button>}
            <button type="button" disabled={busy || !result || !on || tooLong(notes, LONG_TEXT)} onClick={save}>{busy ? "Saving…" : "Save verification"}</button>
          </div>
        </div>
      )}
    </>
  );
}

// Who did what and when, as one table: what a person signing it off reads first (and the printed page's).
export function WhoDidWhat({ report }) {
  return (
    <div className="maint-scroll">
      <table className="table table-compact">
        <thead><tr><th>Step</th><th>Who</th><th>When</th><th>What</th></tr></thead>
        <tbody>
          {whoDidWhat(report).map((r, i) => (
            <tr key={i}><td>{r.step}</td><td>{r.who}</td><td>{r.on ? fmtDate(r.on) : "—"}{r.recorded && <div className="text-muted sm">recorded {fmtDate(r.recorded)}</div>}</td><td className="fr-action-what"><div className="fr-pre">{r.what || "—"}</div></td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Close({ report, user, today, onClose, onGive, busy }) {
  const [note, setNote] = useState("");
  const block = closeBlock(report);
  const who = user?.displayName || user?.email || "you";
  const own = ownPart(report, user);
  const look = report.to_look_at;
  return (
    <div className="rcm-form fr-form">
      {!look && <WhoDidWhat report={report} />}
      {block && <p className="fr-block" role="note">{block}</p>}
      <Field label={look ? "What was found or done" : "Sign-off note"} optional={!look} text={note} max={LONG_TEXT}>
        <TextArea rows={2} value={note} placeholder={look ? "e.g. One loose bolt on the guard, tightened" : "e.g. Coupling replaced and aligned; no leak in 60 days"}
                  onChange={(e) => setNote(e.target.value)} />
      </Field>
      <p className="text-muted m-0">Closing it signs it off as <strong>{who}</strong>, {fmtDate(today)}.{own && !look ? ` You also ${own}.` : ""}</p>
      <div className="actions flex-nowrap items-stretch justify-end">
        {onGive && <Button variant="secondary" onClick={onGive} disabled={busy}>Give it back to someone…</Button>}
        <button type="button" disabled={busy || !!block || tooLong(note, LONG_TEXT) || (look && !note.trim())} onClick={() => onClose(note.trim())}>{busy ? "Closing…" : "Close report"}</button>
      </div>
    </div>
  );
}

export function Reject({ report, onReject, busy }) {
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
export function NoFaultFound({ onSave, busy }) {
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
