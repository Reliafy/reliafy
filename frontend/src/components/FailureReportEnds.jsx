import { useEffect, useState } from "react";
import { listFailureReports } from "../api.js";
import { closeReady, ENDS, endOptions, inTheWay } from "../reportEnds.js";
import { ownPart } from "../reportHandover.js";
import { SHORT_TEXT, tooLong } from "../maintenanceText.js";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import { LONG_TEXT } from "./FailureReportForms.jsx";
import { WhoDidWhat } from "./FailureReportCards.jsx";
import Button from "./ui/Button.jsx";
import ChoiceTile from "./ui/ChoiceTile.jsx";
import { Select, TextArea, TextInput } from "./ui/Controls.jsx";

// How a failure report ends: one card with its three ends side by side, each with a line saying when it's the
// one (reportEnds.js), so closing, no fault found and rejecting aren't mistaken for one another. Closing lists
// what's still open, the check included until one says it worked; it can be closed without one, saying why.
export default function Ends({ report, user, today, busy, onGive, onEnd }) {
  const [end, setEnd] = useState(ENDS.closed);
  const props = { report, user, today, busy, onEnd };
  return (
    <div className="stack gap-3">
      <ChoiceTile label="How it ends" options={endOptions(report)} value={end} onChange={setEnd} disabled={busy} />
      {end === ENDS.closed && <Close {...props} onGive={onGive} />}
      {end === ENDS.noFault && <NoFaultFound {...props} />}
      {end === ENDS.rejected && <Reject {...props} />}
    </div>
  );
}

function Close({ report, user, today, busy, onGive, onEnd }) {
  const [note, setNote] = useState("");
  const [why, setWhy] = useState("");
  const look = report.to_look_at;
  const open = inTheWay(report);
  const unchecked = !!report.can?.without_check;
  const own = ownPart(report, user);
  const who = user?.displayName || user?.email || "you";
  return (
    <div className="rcm-form fr-form">
      {open.length > 0 && (
        <div role="note">
          <p className="fr-block">Still open:</p>
          <ul className="fr-still-open">{open.map((line) => <li key={line}>{line}</li>)}</ul>
        </div>
      )}
      {/* Closed without a check: the reason and the button come first, or they're below a long table. */}
      {!look && !unchecked && open.length === 0 && <WhoDidWhat report={report} today={today} />}
      {unchecked && (
        <Field label="Why it's closed without a check that worked" text={why} max={LONG_TEXT} help="Kept on the report. Leave it empty to check first.">
          <TextArea rows={2} value={why} placeholder="e.g. The pump is being replaced in March" onChange={(e) => setWhy(e.target.value)} />
        </Field>
      )}
      <Field label={look ? "What was found or done" : "Sign-off note"} optional={!look} text={note} max={LONG_TEXT}>
        <TextArea rows={2} value={note} placeholder={look ? "e.g. A blown lamp in the panel, changed" : "e.g. Belt and pulleys changed; no stop in 60 days"}
                  onChange={(e) => setNote(e.target.value)} />
      </Field>
      <p className="text-muted m-0">Closing it signs it off as <strong>{who}</strong>, {fmtDate(today)}.{own && !look ? ` You also ${own}.` : ""}</p>
      <div className="actions items-stretch justify-end">
        {onGive && <Button variant="secondary" onClick={onGive} disabled={busy}>Give it back to someone…</Button>}
        <Button disabled={busy || !closeReady(report, note, why) || tooLong(note, LONG_TEXT) || tooLong(why, LONG_TEXT)}
                onClick={() => onEnd({ status: "closed", note: note.trim(), without_check: unchecked ? why.trim() : undefined })}>
          {busy ? "Closing…" : unchecked ? "Close without a check" : "Close report"}
        </Button>
      </div>
      {!look && unchecked && <div className="mt-4"><WhoDidWhat report={report} today={today} /></div>}
    </div>
  );
}

function Reject({ report, busy, onEnd }) {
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
        <Button variant="danger" disabled={busy || !reason.trim()}
                onClick={() => onEnd({ status: "rejected", note: reason.trim(), duplicate_of: duplicateOf || null })}>
          {busy ? "Rejecting…" : "Reject report"}
        </Button>
      </div>
    </div>
  );
}

// The report ends here but is kept as a removal (it used a spare and labour), never a failure.
function NoFaultFound({ busy, onEnd }) {
  const [finding, setFinding] = useState("");
  const [tested, setTested] = useState("");
  return (
    <div className="rcm-form fr-form">
      <Field label="What the test found">
        <TextArea value={finding} placeholder="e.g. Passed every test, no fault found" onChange={(e) => setFinding(e.target.value)} />
      </Field>
      <Field label="How it was tested" optional text={tested} max={SHORT_TEXT}>
        <TextInput value={tested} placeholder="e.g. Bench rig 4, switched on cold, then run for two hours" onChange={(e) => setTested(e.target.value)} />
      </Field>
      <p className="text-muted m-0">In the life data, a life it ended is counted as still working when it came off.</p>
      <div className="actions flex-nowrap items-stretch justify-end">
        <Button variant="secondary" disabled={busy || !finding.trim() || tooLong(tested)}
                onClick={() => onEnd({ status: "no_fault_found", note: finding.trim(), tested_with: tested.trim() || undefined })}>
          {busy ? "Saving…" : "Record no fault found"}
        </Button>
      </div>
    </div>
  );
}
