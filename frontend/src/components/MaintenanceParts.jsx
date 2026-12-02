import { useEffect, useId, useRef, useState } from "react";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { Link } from "react-router-dom";
import {
  addMaintenanceDocument, decideProposal, getMaintenanceDocumentBlob, removeMaintenanceDocument,
  uploadMaintenanceDocument,
} from "../api.js";
import {
  DOCUMENT_KINDS, MAX_DOCUMENT_MB, PRECISIONS, datedText, daysText, daysTitle, useLifeTitle, documentFileProblem, fileSizeText, lifeOutcomeText,
  roughDateInput, roughDateValue, safeHref,
} from "../maintenanceFields.js";
import { formatDate } from "../dates.js";
import { locationOptions } from "../maintenanceLocations.js";
import { SHORT_TEXT, lengthNote } from "../maintenanceText.js";
import Modal from "./Modal.jsx";
import Select from "./Select.jsx";
import { positionOptions } from "../positionPicker.js";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { Select as FormSelect, TextArea, TextInput } from "./ui/Controls.jsx";
import SharedField from "./ui/Field.jsx";
import Panel from "./Panel.jsx";
import Fold from "./ui/Fold.jsx";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Button from "./ui/Button.jsx";

// Shared pieces for the Reliafy Maintenance pages.

export function fmtDate(iso) {
  if (!iso) return "—";
  return formatDate(iso) || String(iso);
}

// A date as it's known: "2022", "Mar 2022", "~Mar 2022", or the day.
export function fmtDated(iso, precision) {
  return datedText(iso, precision, fmtDate);
}

// Today in the workspace's time zone (what the server dates things by).
export { workspaceToday as today } from "../workspaceDate.js";

// Every position in a tree, depth-first, with its depth (for pickers).
// path: the names above it, top first (the position picker's hint); tag: its tag, if any.
export function flatten(tree, depth = 0, out = [], path = []) {
  for (const node of tree || []) {
    out.push({ id: node.id, name: node.name, depth, tag: node.tag || "", path });
    flatten(node.children, depth + 1, out, [...path, node.name]);
  }
  return out;
}

// The maintenance forms' field: the shared <Field> (label above, the control, one line under it).
// `text`: the input's value, for a field with a length limit (a name or a title): a count shows
// under the box as it nears `max`, and past it, what to do (`hint`), as the field's error.
// `help`: one line under the box saying what goes in it (an example lives here, never as a
// placeholder that reads as a value already filled in). `as="fieldset"` for a group of controls
// that each carry their own name; `size="compact"` in a dense panel.
export function Field({ label, children, text, max = SHORT_TEXT, hint, help = null, as, size, optional, title }) {
  const note = text === undefined ? null : lengthNote(text, max, hint);
  return (
    <SharedField label={label} as={as} size={size} optional={optional} title={title}
                 error={note?.over ? note.text : null} help={note ? (note.over ? null : note.text) : help}>
      {children}
    </SharedField>
  );
}

// A date that may be known only to the month or year, or estimated: its
// precision, and an input to match. `value` is {text, precision}; onChange gets
// the same, and `roughDateValue(text, precision)` is what to send.
export function RoughDateField({ label, value, onChange, max }) {
  const { text, precision } = value;
  const setPrecision = (next) => {
    const sent = roughDateValue(text, precision);
    const keep = next === "year" ? sent.slice(0, 4) : next === "month" ? (sent.length >= 7 ? sent.slice(0, 7) : "")
      : sent.length === 10 ? sent : "";
    onChange({ text: keep, precision: next });
  };
  const input = precision === "year"
    ? <TextInput type="number" inputMode="numeric" min="1900" max="2199" placeholder="e.g. 2022" value={text} aria-label={label}
             onChange={(e) => onChange({ text: e.target.value, precision })} />
    : precision === "month"
      ? <TextInput type="month" placeholder="e.g. 2022-03" value={text} max={max ? max.slice(0, 7) : undefined} aria-label={label}
               onChange={(e) => onChange({ text: e.target.value, precision })} />
      : <DateInput value={text} max={max} aria-label={label} onChange={(e) => onChange({ text: e.target.value, precision })} />;
  // A group: the precision and the date each carry their own name.
  return (
    <Field label={label} as="fieldset">
      <div className="maint-row mt-0">
        <FormSelect value={precision} aria-label={`${label}: how well it's known`} onChange={(e) => setPrecision(e.target.value)}>
          {PRECISIONS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
        </FormSelect>
        {input}
      </div>
    </Field>
  );
}

export function roughDate(day, precision) {
  return { text: roughDateInput(day, precision || "exact"), precision: precision || "exact" };
}

// A PDF kept in the workspace, in the browser's own PDF viewer: fetched with the
// session (the file route needs it), shown from a blob URL in a frame, with
// "Open in a new tab" and "Download". Phones (which often won't show a PDF in
// a frame) get the buttons and a note instead.
export function DocumentViewer({ doc, onClose }) {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let alive = true;
    let made = null;
    getMaintenanceDocumentBlob(doc.id)
      .then((blob) => {
        made = URL.createObjectURL(blob);
        if (alive) setUrl(made);
      })
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
      // A tab opened from it may still be reading it: let it go a minute later.
      if (made) setTimeout(() => URL.revokeObjectURL(made), 60_000);
    };
  }, [doc.id]);
  const name = doc.file_name || `${doc.title || "document"}.pdf`;
  const download = () => {
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };
  return (
    <Modal title={doc.title || "Document"} onClose={onClose} className="modal-xl maint-pdf-modal"
           footer={<>
             <button className="secondary" disabled={!url} onClick={() => window.open(url, "_blank", "noopener")}>
               Open in a new tab
             </button>
             <button className="secondary" disabled={!url} onClick={download}>Download</button>
             <button onClick={onClose}>Close</button>
           </>}>
      <p className="text-muted maint-pdf-meta">
        {[doc.kind, fileSizeText(doc.size), doc.added_on && `added ${fmtDate(doc.added_on)}`].filter(Boolean).join(" · ")}
      </p>
      {error ? <Callout tone="danger">{error}</Callout>
        : !url ? <Loading inline as="p" label="Loading the PDF…" />
          : <iframe className="maint-pdf-frame" src={url} title={`PDF: ${doc.title || name}`} />}
      {url && (
        <p className="text-muted maint-pdf-phone">
          On a phone, use Open in a new tab to read it in your phone's PDF viewer, or Download to keep a copy.
        </p>
      )}
    </Modal>
  );
}

// Documents (manuals, datasheets, invoices) on an item, a position or a class:
// links to web addresses, and PDFs kept here (opened in the viewer). Only
// http(s) links open; they open in a new tab with no referrer.
export function DocumentsCard({ title = "Documents", documents, target, onChanged }) {
  const blank = { url: "", title: "", kind: "manual", file: null };
  const [adding, setAdding] = useState(null); // "pdf" | "link" | null
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [viewing, setViewing] = useState(null);
  const [confirming, setConfirming] = useState(null);
  const fileProblem = adding === "pdf" && f.file ? documentFileProblem(f.file) : null;
  const close = () => { setAdding(null); setF(blank); setError(null); };
  const add = async () => {
    setError(null);
    setBusy(true);
    try {
      if (adding === "pdf") {
        await uploadMaintenanceDocument(target, f.file, { title: f.title, kind: f.kind });
      } else {
        await addMaintenanceDocument({ ...target, url: f.url, title: f.title, kind: f.kind });
      }
      close();
      onChanged?.();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const remove = async (id) => {
    setError(null);
    setConfirming(null);
    try { await removeMaintenanceDocument(id); onChanged?.(); } catch (e) { setError(e.message); }
  };
  const ready = adding === "pdf" ? !!f.file && !fileProblem : !!f.url.trim();
  return (
    <Panel.Section title={title} headingLevel={2} className="maint-card" aside={<>{!adding && (
          <div className="maint-row mt-0">
            <button className="secondary" onClick={() => setAdding("link")}>Add a link</button>
            <button onClick={() => setAdding("pdf")}>Add a PDF</button>
          </div>
        )}</>}>
      {error && <Callout tone="danger">{error}</Callout>}
      {adding && (
        <div className="maint-action">
          <div className="rcm-form">
            {adding === "pdf" ? (
              <Field label={`PDF file (at most ${MAX_DOCUMENT_MB} MB)`}>
                <input autoFocus type="file" accept="application/pdf,.pdf"
                       onChange={(e) => setF({ ...f, file: e.target.files?.[0] || null })} />
              </Field>
            ) : (
              <Field label="Link (https://…)"><TextInput autoFocus type="url" value={f.url} placeholder="https://example.com/manual.pdf"
                     onChange={(e) => setF({ ...f, url: e.target.value })} /></Field>
            )}
            <Field label="Title (optional)"><TextInput value={f.title}
                   placeholder={adding === "pdf" ? "Default: the file name" : "e.g. Owner's manual"}
                   onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
            <Field label="Kind">
              <FormSelect value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
                {DOCUMENT_KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
              </FormSelect>
            </Field>
          </div>
          {fileProblem && <p className="maint-overdue" role="alert">{fileProblem}</p>}
          <div className="maint-row">
            <button onClick={add} disabled={!ready || busy}>{busy ? "Uploading…" : adding === "pdf" ? "Upload" : "Add"}</button>
            <button className="secondary" onClick={close} disabled={busy}>Cancel</button>
          </div>
        </div>
      )}
      {(documents || []).length === 0 ? (
        !adding && <EmptyState inline>No documents. Add the manual, datasheet or invoice: a PDF, or a link to one.</EmptyState>
      ) : (
        <ul className="maint-list maint-docs">
          {documents.map((d) => {
            const href = d.stored ? null : safeHref(d.url);
            return (
              <li key={d.id}>
                {d.stored
                  ? <button className="link maint-doc-title" onClick={() => setViewing(d)}>{d.title}</button>
                  : href ? <a href={href} target="_blank" rel="noopener noreferrer">{d.title}</a> : d.title}
                <span className="text-muted">
                  {" "}· {d.kind}{d.stored ? ` · PDF, ${fileSizeText(d.size)}` : " · link"}
                </span>{" "}
                {confirming === d.id ? (
                  <span className="maint-confirm" role="group" aria-label={`Remove ${d.title}?`}>
                    <span>{d.stored ? "Remove it? The PDF is deleted." : "Remove this link?"}</span>
                    <button className="sm danger secondary" autoFocus onClick={() => remove(d.id)}>Remove</button>
                    <button className="sm secondary" onClick={() => setConfirming(null)}>Keep</button>
                  </span>
                ) : (
                  <Button variant="link" size="sm" onClick={() => setConfirming(d.id)}
                          aria-label={`Remove ${d.title}`}>remove</Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {viewing && <DocumentViewer doc={viewing} onClose={() => setViewing(null)} />}
    </Panel.Section>
  );
}

// One position from a tree, by typing (the shared Select with its search box): each
// by name and tag, with the way down to it under the name (positionPicker.js), so a
// tree of hundreds is found by a tag, a name or the system it's in. `positions`: from
// flatten(); null while they're being read (the box says so). emptyLabel null: one must be
// chosen (no "None"). `current` ({id, name}): the one already chosen, shown by name meanwhile.
export function PositionPicker({ positions, value, onChange, emptyLabel = "None (top level)", current = null, "aria-label": ariaLabel }) {
  const loading = positions == null;
  return (
    <Select value={value || ""} onChange={(v) => onChange(v || null)} searchable ariaLabel={ariaLabel}
            options={positionOptions(loading ? [] : positions, loading && !value ? "Loading positions…" : emptyLabel, current)}
            placeholder={emptyLabel ?? "Choose a position…"} className="position-picker" />
  );
}

// A location, by its full path (Site › Area X › Substation 2).
export function LocationPicker({ locations, value, onChange, emptyLabel = "Choose…" }) {
  return (
    <FormSelect value={value || ""} onChange={(e) => onChange(e.target.value || null)}>
      <option value="">{locations === null ? "Loading…" : emptyLabel}</option>
      {locationOptions(locations).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
    </FormSelect>
  );
}

// A form's send, wherever the form is drawn (a dialog, a panel beside the tree):
// sent once while it's in flight, a refusal kept in the server's words (or what
// to do when there was no answer at all). {busy, error, submit}.
export function useSendOnce(onSubmit, canSubmit = true) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const inFlight = useRef(false);
  const submit = async () => {
    if (inFlight.current || !canSubmit) return;
    inFlight.current = true;
    setBusy(true);
    setError(null);
    try {
      await onSubmit();
    } catch (err) {
      const msg = err?.message || "";
      setError(!msg || msg === "Failed to fetch" || /NetworkError|Load failed/i.test(msg)
        ? "Couldn't save. Check your connection and try again." : msg);
    }
    // A step that keeps the form open (check, then import) needs the button back.
    inFlight.current = false;
    setBusy(false);
  };
  return { busy, error, submit };
}

// A modal with a form: `onSubmit` returns a promise; errors show in the modal.
// Sent once: while it's in flight the button is disabled and says
// `pendingLabel` (default "Saving…"), and a second click, double-click or
// Enter sends nothing more (a ref, set before React draws again). A refusal
// shows in the modal, in the server's words, or what to do when there was no
// answer at all. `missing`: what the form still needs while the button is greyed ("Give the
// product a name."), said beside the button, so it's never greyed without a reason.
export function FormModal({ title, submitLabel, pendingLabel = "Saving…", onClose, onSubmit, canSubmit = true, danger = false, missing = null, children }) {
  const { busy, error, submit } = useSendOnce(onSubmit, canSubmit);
  const why = !canSubmit && !busy && missing ? missing : null;
  const buttons = (
    <>
      <button className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
      <button className={danger ? "secondary danger" : undefined} onClick={submit} disabled={busy || !canSubmit} aria-busy={busy || undefined}
              title={why || undefined}>{busy ? pendingLabel : submitLabel}</button>
    </>
  );
  return (
    <Modal
      title={title}
      locked={busy}
      onClose={onClose}
      footer={missing == null ? buttons : (
        <>
          <span className="text-muted sm" role="status">{why}</span>
          <div className="row">{buttons}</div>
        </>
      )}
    >
      {error && <Callout tone="danger">{error}</Callout>}
      <div className="rcm-form">{children}</div>
    </Modal>
  );
}

export function DueChip({ task }) {
  // Work management off (workManagement.js): a plan's next date, never a to-do that's overdue.
  const workManagement = useWorkManagementOn();
  // Raised by an event, not a date: it waits for it (never overdue).
  if (!task.next_due && task.on_event) {
    return <span className="text-muted sm" title={task.trigger?.text ? `On event: ${task.trigger.text}` : undefined}>{task.status || "On event"}</span>;
  }
  if (!task.next_due) {
    const note = (task.limits || []).map((l) => l.note).find(Boolean);
    return <span className="text-muted sm">{note || "—"}</span>;
  }
  if (!workManagement) return <span className="text-muted sm">{fmtDate(task.next_due)}</span>;
  return (
    <span className={task.overdue ? "maint-overdue" : "text-muted sm"}
          title={task.overdue_before_package ? "Overdue before it went into its package: it stays overdue until it's done" : undefined}>
      {fmtDate(task.next_due)}{task.overdue ? " (overdue)" : ""}
      {task.overdue_before_package && <span className="text-muted sm"> · late before it was packaged</span>}
    </span>
  );
}

export const OUTCOME_LABELS = {
  fixed_interval: "Replace at age",
  failure_finding: "Failure finding",
  on_condition: "On condition",
  rtf: "Run to failure",
  redesign: "Redesign",
  accept: "Accept",
};

// The Maintenance section's own tabs.
// unit: what the lives are counted in (days, or a counter's unit such as hours).
export function LifeTable({ rows, showPosition = false, onFix, unit = "days" }) {
  return (
    <div className="maint-scroll"><table className="table">
      <thead>
        <tr>
          {showPosition && <th>Position</th>}
          <th>Item</th><th>In</th><th>Out</th><th>{unit === "days" ? "Days" : `Life (${unit})`}</th><th>Outcome</th><th>Failure mode</th>
          {onFix && <th><span className="sr-only">Fix</span></th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.fitment_id || `${r.from}-${r.item}`}>
            {showPosition && <td>{r.position}</td>}
            <td>{r.item}</td>
            <td className="text-muted sm">{fmtDated(r.from, r.from_precision)}</td>
            <td className="text-muted sm">{fmtDated(r.to, r.to_precision)}</td>
            <td title={unit === "days" ? daysTitle(r) : useLifeTitle(r)}>{daysText(r)}</td>
            <td>{lifeOutcomeText(r, fmtDate)}</td>
            <td className="text-muted sm">{r.failure_mode || "—"}</td>
            {onFix && <td><Button variant="link" size="sm" onClick={() => onFix(r)}>Fix</Button></td>}
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

export function everyText(t) {
  // A task raised by an event says what it waits for, or both when its interval runs too.
  const event = t.trigger?.text ? `on event: ${t.trigger.text}` : "";
  if (event && !t.trigger.with_interval) return event;
  // A pattern says itself: "the first Saturday of every month".
  const first = t.rule_text || `${t.interval} ${t.unit}`;
  const timed = t.also_interval ? `${first} or ${t.also_interval} ${t.also_unit}` : first;
  return event ? `${timed} or ${event}` : timed;
}

// Proposed changes to the plan, each with its reason, to accept or reject.
export function Proposals({ proposals, onDecided, showPosition = true }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  if (!proposals?.length) return null;
  const decide = async (p, accept) => {
    setBusy(p.id);
    setError(null);
    try {
      await decideProposal(p.id, accept);
      onDecided?.();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <Panel.Section title="Proposed changes" headingLevel={2} className="maint-card maint-proposals">
      {error && <Callout tone="danger">{error}</Callout>}
      {proposals.map((p) => (
        <div key={p.id} className="maint-proposal">
          <p>
            <strong>{p.task?.name}</strong>
            {showPosition && p.position && <> on <Link to={`/asset-register/positions/${p.position.id}`}>{p.position.name}</Link></>}
            {": "}
            {p.kind === "interval"
              ? <>every {p.current.interval} {p.current.unit} → <strong>every {p.proposed.interval} {p.proposed.unit}</strong></>
              : <strong>stop scheduling it (run to failure)</strong>}
          </p>
          <p className="text-muted">{p.reason}</p>
          <div className="maint-row mt-0">
            <button disabled={busy === p.id} onClick={() => decide(p, true)}>Accept</button>
            <button className="secondary" disabled={busy === p.id} onClick={() => decide(p, false)}>Reject</button>
          </div>
        </div>
      ))}
    </Panel.Section>
  );
}

// Notes on an item or work order: read them, add a dated line without retyping
// the rest (onAppend), and look back at every change (a replaced note included).
export function NotesCard({ notes, history = [], onAppend, title = "Notes", canAppend = true }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const add = async () => {
    setBusy(true); setError(null);
    try { await onAppend(text.trim()); setText(""); } catch (e) { setError(e.message); }
    setBusy(false);
  };
  const changes = [...history].reverse();
  return (
    <Panel.Section title={title} headingLevel={2} className="maint-card">
      {error && <Callout tone="danger">{error}</Callout>}
      {notes ? <p className="maint-notes">{notes}</p> : <EmptyState inline>No notes yet.</EmptyState>}
      {canAppend && (
        <div className="maint-row">
          <TextArea rows={2} value={text} placeholder="Add a note (dated today; the rest is kept)"
                    aria-label="Add a note" onChange={(e) => setText(e.target.value)} style={{ flex: 1 }} />
          <button className="secondary" onClick={add} disabled={busy || !text.trim()}>{busy ? "Adding…" : "Add note"}</button>
        </div>
      )}
      {changes.length > 1 && (
        <Fold className="maint-note-history" title={`Every change, newest first (${changes.length})`}>
          <ul className="maint-list">
            {changes.map((h, i) => (
              <li key={i}>
                <span className="text-muted">{h.on ? fmtDate(h.on) : "date not recorded"} · {h.change === "appended" ? "added" : "set to"}</span>
                <div className="maint-notes">{h.text || <em className="text-muted">(cleared)</em>}</div>
              </li>
            ))}
          </ul>
        </Fold>
      )}
    </Panel.Section>
  );
}

// How something failed: the position's modes, those analysed on the positions
// above it (`aboveModes`, [{position: {id, name}, modes}]: a pump set's FME(C)A
// covers its coupling), those seen at like positions (same class), or
// "something else" typed in. value is { choice, typed } (see
// maintenanceModes.js for turning it into request fields).
export function FailureModePicker({ modes = [], aboveModes = [], classModes = [], value, onChange, noneLabel = "Not known" }) {
  const v = value || { choice: "", typed: "" };
  // Its own id: inside a Field the drop-down takes the field's.
  const typedId = `fm-typed-${useId()}`;
  return (
    <>
      <FormSelect value={v.choice} onChange={(e) => onChange({ ...v, choice: e.target.value })}>
        <option value="">{noneLabel}</option>
        {modes.length > 0 && (
          <optgroup label="This position's failure modes">
            {modes.map((m) => <option key={m.id} value={`id:${m.id}`}>{m.text}</option>)}
          </optgroup>
        )}
        {aboveModes.map((g) => (
          <optgroup key={g.position.id} label={`Analysed on ${g.position.name}`}>
            {g.modes.map((m) => <option key={m.id} value={`id:${m.id}`}>{m.text}</option>)}
          </optgroup>
        ))}
        {classModes.length > 0 && (
          <optgroup label="Seen at like positions">
            {classModes.map((t) => <option key={t} value={`text:${t}`}>{t}</option>)}
          </optgroup>
        )}
        <option value="new">Something else (describe it)…</option>
      </FormSelect>
      {v.choice === "new" && (
        <TextInput id={typedId} autoFocus value={v.typed || ""} placeholder="e.g. Seal leaking" className="mt-1-5"
                   aria-label="Describe the failure mode" onChange={(e) => onChange({ ...v, typed: e.target.value })} />
      )}
    </>
  );
}

export const TASK_SOURCES = {
  manual: "Own practice", oem: "Maker's recommendation (OEM)", statutory: "Law, regulation or standard",
  other: "Other", rcm: "RCM decision",
};
