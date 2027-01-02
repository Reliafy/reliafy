import { useEffect, useMemo, useState } from "react";
import {
  attachToFailureReport, getMaintenanceTree, getTeam, giveFailureReport, moveFailureReport, planFailureReportCheck, searchEverything,
  updateCorrectiveAction,
} from "../api.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { ATTACH_KINDS, attachAsk, giveStart, positionPath, sitsIn } from "../reportHandover.js";
import { LONG_TEXT, SHORT_TEXT, lengthMissing, tooLong } from "../maintenanceText.js";
import { positionChoices } from "../positionChoices.js";
import { Field, PositionPicker, fmtDate } from "./MaintenanceParts.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { Radio, Select, TextArea, TextInput } from "./ui/Controls.jsx";

// The dialogs on a failure report that hand it on (FailureReportDetail.jsx): give it to a person,
// attach the analysis behind it, mark an action done (what was done, and when), change an action,
// say what will show the fix worked, and move it to another position. Each sends once and gives the
// report as the server now has it to `onDone(view, said)`.

export { LONG_TEXT };
const SOMEONE_ELSE = "+";

// The people in the active team, to pick one from; null in a personal workspace (a name is typed).
export function useTeamMembers() {
  const { workspace } = useWorkspace() || {};
  const [members, setMembers] = useState(null);
  useEffect(() => {
    setMembers(null);
    if (!workspace || workspace === "personal") return undefined;
    let live = true;
    getTeam(workspace).then((t) => live && setMembers(t.members || [])).catch(() => {}); // a name can still be typed
    return () => { live = false; };
  }, [workspace]);
  return members;
}

// A person: one of the team by name, or somebody else's name typed. `value`: {name, uid}.
// `exact`: only somebody picked is a member (a typed name that reads like one's isn't), and one who has left
// the team stays listed, saying so. `typedHelp`: the line under a typed name.
export function PersonField({ label, value, onChange, members, emptyLabel = "Nobody yet", optional = false, exact = false, groups = [],
  typedHelp = "They have no Home page here to see it on: tell them yourself." }) {
  const known = (members || []).find((m) => (value.uid ? m.uid === value.uid : !exact && m.name && m.name === value.name));
  const group = value.group_id ? groups.find((g) => g.id === value.group_id) : null;
  const gone = value.group_id && !group ? `group:${value.group_id}` : null;
  const left = exact && !!value.uid && !known;
  const [typing, setTyping] = useState(false);
  const typed = !members?.length || typing || (!!value.name && !known && !left && !value.group_id);
  return (
    <>
      {members?.length > 0 && (
        <Field label={label} optional={optional}>
          <Select value={typed ? SOMEONE_ELSE : value.group_id ? `group:${value.group_id}` : known?.uid || (left ? value.uid : "")} onChange={(e) => {
            const v = e.target.value;
            setTyping(v === SOMEONE_ELSE);
            const g = groups.find((x) => `group:${x.id}` === v);
            if (g || (gone && v === gone)) {
              if (g) onChange({ name: g.name, uid: null, group_id: g.id });
              return;
            }
            const m = members.find((x) => x.uid === v);
            if (left && v === value.uid) return;
            onChange(m ? { name: m.name || m.email, uid: m.uid } : { name: "", uid: null });
          }}>
            <option value="">{emptyLabel}</option>
            {members.map((m) => <option key={m.uid} value={m.uid}>{m.name || m.email}</option>)}
            {groups.map((g) => <option key={g.id} value={`group:${g.id}`}>Anyone in {g.name}</option>)}
            {left && <option value={value.uid}>{value.name} (left the team)</option>}
            {gone && <option value={gone}>Anyone in {value.name} (nobody is in it now)</option>}
            <option value={SOMEONE_ELSE}>Someone not in this workspace…</option>
          </Select>
        </Field>
      )}
      {typed && (
        <Field label={members?.length ? "Their name" : label} text={value.name} max={SHORT_TEXT} optional={optional && !members?.length}
               help={members?.length ? typedHelp : null}>
          <TextInput value={value.name} onChange={(e) => onChange({ name: e.target.value, uid: null })} />
        </Field>
      )}
    </>
  );
}

export function GiveModal({ report, user, today, members, onClose, onDone }) {
  const had = report.with;
  const [start] = useState(() => giveStart(had, user));
  const [to, setTo] = useState(start.to);
  const [note, setNote] = useState(start.note);
  const [due, setDue] = useState(start.due);
  const name = to.name.trim();
  const theirs = !!name && name === start.to.name;
  // Somebody else: what the last person was asked isn't what they're asked.
  const pick = (next) => {
    if (theirs && next.name.trim() !== start.to.name) {
      if (note === start.note) setNote("");
      if (due === start.due) setDue("");
    }
    setTo(next);
  };
  const same = theirs && note.trim() === start.note && due === start.due;
  const submit = async () => onDone(await giveFailureReport(report.id, { to: name, to_uid: to.uid, note: note.trim(), due: due || null }),
    theirs ? "Saved." : name ? `Given to ${name}.` : "Nobody has it now.");
  return (
    <FormModal title={`Give ${report.label} to someone`} submitLabel={theirs ? "Save" : name ? "Give it to them" : had ? "Leave it with nobody" : "Give it to them"}
               canSubmit={!same && (name ? !tooLong(name) : !!had) && !tooLong(note, LONG_TEXT)} missing={same ? "Change who has it, what you're asking or the date." : name || had ? null : "Say who has it next."}
               onClose={onClose} onSubmit={submit}>
      {had?.name && <p className="text-muted m-0">{had.name} has it now.</p>}
      <PersonField label="Who has it next" value={to} onChange={pick} members={members} />
      <Field label="What you're asking" optional text={note} max={LONG_TEXT} help="Such as: is the spare on the shelf the right one?">
        <TextArea rows={3} value={note} disabled={!name} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Field label="By when" optional>
        <DateInput value={due} min={today || undefined} disabled={!name} onChange={(e) => setDue(e.target.value)} />
      </Field>
      <p className="text-muted sm m-0">It goes to the top of their Home page. Reliafy doesn't send an email.</p>
    </FormModal>
  );
}

// Find an analysis in the workspace by name, or paste its address (an analysis open on the screen: copy it
// from the browser's address bar; a comparison keeps its choices in it).
export function AttachModal({ report, onClose, onDone }) {
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [picked, setPicked] = useState("");
  const [found, setFound] = useState(null);
  const [error, setError] = useState(null);
  const ask = useMemo(() => attachAsk(text, window.location.origin), [text]);
  useEffect(() => {
    setPicked("");
    setFound(null);
    setError(null);
    if (ask.q.length < 2) return undefined;
    const stop = new AbortController();
    const t = setTimeout(() => {
      searchEverything(ask.q, { kinds: ATTACH_KINDS, limit: 6, signal: stop.signal })
        .then((d) => setFound((d.groups || []).flatMap((g) => g.results || [])))
        .catch((e) => { if (e.name !== "AbortError") setError(e.message); });
    }, 250);
    return () => { clearTimeout(t); stop.abort(); };
  }, [ask.q]);
  const url = ask.url || picked;
  const submit = async () => onDone(await attachToFailureReport(report.id, { url, title: title.trim() }), "Attached.");
  return (
    <FormModal title="Attach an analysis" submitLabel="Attach" pendingLabel="Attaching…" canSubmit={!!url && !tooLong(title)}
               missing={url ? null : found?.length ? "Pick one from the list." : "Find it by name, or paste its address."}
               onClose={onClose} onSubmit={submit}>
      <Field label="Find it by name, or paste its address" help="A comparison or a calculator: copy the address from your browser while it's on the screen.">
        <TextInput autoFocus value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      {error && <InlineError>Couldn't search: {error}</InlineError>}
      {ask.q.length >= 2 && !found && !error && <Loading inline />}
      {found && !found.length && <p className="text-muted m-0">Nothing here is called that.</p>}
      {found?.length > 0 && (
        <div className="fr-found" role="radiogroup" aria-label="Found">
          {found.map((r) => (
            <Radio key={r.path} name="fr-attach" value={r.path} checked={picked === r.path} onChange={() => setPicked(r.path)}
                   label={<span>{r.name} <span className="text-muted sm">{r.context}</span></span>} />
          ))}
        </div>
      )}
      <Field label="What it shows" optional text={title} max={SHORT_TEXT} help="Left empty, it takes the analysis's own name.">
        <TextInput value={title} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <p className="text-muted sm m-0">Everyone in this workspace can open it from the report.</p>
    </FormModal>
  );
}

// Dropped: it isn't needed any more, or it wasn't done and won't be. The reason stays on the action.
export function DropModal({ report, action, onClose, onDone }) {
  const [note, setNote] = useState("");
  const submit = async () => onDone(await updateCorrectiveAction(report.id, action.id, { status: "dropped", done_note: note.trim() }), "Dropped.");
  return (
    <FormModal title="Drop this action" submitLabel="Drop it" canSubmit={!tooLong(note, LONG_TEXT)} missing={lengthMissing(note, "the reason", LONG_TEXT)} onClose={onClose} onSubmit={submit}>
      <p className="fr-pre">{action.what}</p>
      <Field label="Why it isn't needed any more" optional text={note} max={LONG_TEXT} help="It stays on the report as dropped, not as done.">
        <TextArea rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </FormModal>
  );
}

// Done: when it was done (often not today) and what was done. The repeat check counts from the day given.
export function DoneModal({ report, action, today, onClose, onDone }) {
  const [on, setOn] = useState(today || "");
  const [note, setNote] = useState("");
  const submit = async () => onDone(await updateCorrectiveAction(report.id, action.id, { status: "done", done_on: on, done_note: note.trim() }), on === today ? "Marked done." : `Marked done, on ${fmtDate(on)}.`, note.trim());
  return (
    <FormModal title="Mark this action done" submitLabel="Mark done" canSubmit={!!on && !tooLong(note, LONG_TEXT)}
               missing={on ? null : "Say the day it was done."} onClose={onClose} onSubmit={submit}>
      <p className="fr-pre">{action.what}</p>
      <Field label="Done on" help={`The day the work was done, not the day you record it${report.check?.since ? `. Repeat failures are counted from ${fmtDate(report.check.since)}, as the check says.` : ": repeat failures are counted from it."}`}>
        <DateInput value={on} max={today || undefined} onChange={(e) => setOn(e.target.value)} />
      </Field>
      <Field label="What was done, and how it was checked" text={note} max={LONG_TEXT}>
        <TextArea rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
    </FormModal>
  );
}

export function EditActionModal({ report, action, members, onClose, onDone }) {
  const [what, setWhat] = useState(action.what || "");
  const [owner, setOwner] = useState({ name: action.owner || "", uid: null });
  const [due, setDue] = useState(action.due || "");
  const [ref, setRef] = useState(action.work_order_ref || "");
  const submit = async () => onDone(await updateCorrectiveAction(report.id, action.id,
    { what: what.trim(), owner: owner.name.trim(), due: due || null, work_order_ref: ref.trim() }), "Action changed.");
  return (
    <FormModal title="Edit this action" submitLabel="Save" canSubmit={!!what.trim() && !tooLong(what, LONG_TEXT) && !tooLong(owner.name) && !tooLong(ref)}
               missing={what.trim() ? null : "Say what will be done."} onClose={onClose} onSubmit={submit}>
      <Field label="What will be done" text={what} max={LONG_TEXT}>
        <TextArea rows={2} value={what} onChange={(e) => setWhat(e.target.value)} />
      </Field>
      <PersonField label="Owner" value={owner} onChange={setOwner} members={members} optional />
      <Field label="Due" optional><DateInput value={due} onChange={(e) => setDue(e.target.value)} /></Field>
      <Field label="A reference kept elsewhere" optional text={ref} max={SHORT_TEXT}>
        <TextInput value={ref} onChange={(e) => setRef(e.target.value)} />
      </Field>
    </FormModal>
  );
}

// What will show the fix worked, said before it's checked.
export function CheckModal({ report, onClose, onDone }) {
  const had = report.check;
  const [text, setText] = useState(had?.text || "");
  const [due, setDue] = useState(had?.due || "");
  const [since, setSince] = useState(had?.since || "");
  const wrong = due && since && due < since ? "This is before the day it counts from." : null;
  const submit = async () => onDone(await planFailureReportCheck(report.id, { text: text.trim(), due: due || null, since: since || null }), "Saved.");
  return (
    <FormModal title="What will show it worked" submitLabel="Save" canSubmit={!wrong && !tooLong(text, LONG_TEXT)}
               missing={wrong ? "Look on a day after the one it counts from." : lengthMissing(text, "how long it must run", LONG_TEXT)} onClose={onClose} onSubmit={submit}>
      <Field label="How long, and how hard, it must run without failing again" text={text} max={LONG_TEXT} help="Such as: one whole harvest without another one.">
        <TextArea autoFocus rows={2} value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <div className="fr-modal-row">
        <Field label="Counted from" optional help="The day the whole fix was in. Repeat failures are counted from it.">
          <DateInput value={since} onChange={(e) => setSince(e.target.value)} />
        </Field>
        <Field label="Look on" optional error={wrong}><DateInput value={due} onChange={(e) => setDue(e.target.value)} /></Field>
      </div>
    </FormModal>
  );
}

// A report filed on the wrong part. Its item becomes the one fitted there the day it occurred.
export function MoveModal({ report, onClose, onDone }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);
  const [id, setId] = useState(null);
  const positions = useMemo(() => rows && positionChoices(rows), [rows]);
  const where = sitsIn(rows, id);
  useEffect(() => {
    let live = true;
    getMaintenanceTree().then((d) => live && setRows(d.positions || [])).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, []);
  const submit = async () => onDone(await moveFailureReport(report.id, id), "Moved.");
  return (
    <FormModal title={`Move ${report.label}`} submitLabel="Move" pendingLabel="Moving…" canSubmit={!!id && id !== report.position?.id}
               missing={id ? null : "Pick the position it's really about."} onClose={onClose} onSubmit={submit}>
      <p className="text-muted m-0">It's at {positionPath(report.position)} now.</p>
      {error ? <InlineError>Couldn't read the positions: {error}</InlineError> : (
        <Field label="Position" help={where ? `In ${where}` : null}><PositionPicker positions={positions} value={id} onChange={setId} emptyLabel="Choose a position…" /></Field>
      )}
      <p className="text-muted sm m-0">The item on the report becomes the one fitted there on the day it happened. A failure mode that position doesn't have is cleared.</p>
    </FormModal>
  );
}
