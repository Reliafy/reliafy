import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { correctClose, getCloseAnswers, reopenWorkOrder } from "../api.js";
import { correctingMissing, correctionBody, startCorrecting } from "../jobRecord.js";
import { expiresProblem, legalPutRight, startAnswers } from "../legalWork.js";
import { LEGAL_MARK, workOrderPath } from "../maintenanceOrders.js";
import { workspaceToday } from "../workspaceDate.js";
import { LegalFields } from "./LegalParts.jsx";
import { Field, fmtDate } from "./MaintenanceParts.jsx";
import WorkActions, { actionBodies, actionsBlocker } from "./WorkActions.jsx";
import Callout from "./ui/Callout.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { TextArea } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";
import Section from "./ui/Section.jsx";

const HOW = [{ value: "correct", label: "Something in it is wrong" }, { value: "reopen", label: "It isn't done: open it again" }];

// Put a closed job's close right (docs/design-system/components/JobRecord.md): the form it was closed with, filled in
// as it was, and why. Or open the job again. When something recorded since rests on the close it says what, and only
// the notes, and who inspected work required by law with its result and certificate, can be changed.
export default function CorrectClose({ wo, onClose, onDone }) {
  const [read, setRead] = useState(null);
  const [failed, setFailed] = useState(null);
  const [form, setForm] = useState(null);
  const [start, setStart] = useState(null);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  // What it says of the work a law requires: a row a task, and the answers being changed.
  const rows = wo.legal || [];
  const [legal, setLegal] = useState(() => startAnswers(rows));
  const answers = rows.length ? legalPutRight(rows, legal) : null;
  const said = (f) => JSON.stringify([f.on, f.notes.trim(), actionBodies(wo, f.actions)]);
  useEffect(() => {
    let on = true;
    getCloseAnswers(wo.id).then((d) => {
      if (!on) return;
      const as = startCorrecting(d, wo.type);
      setRead(d); setForm(as); setStart(as);
    }, (e) => on && setFailed(e.message));
    return () => { on = false; };
  }, [wo.id, wo.type]);
  const runsOut = form && [legal, ...Object.values(legal.own)].some((x) => expiresProblem(x.expires, form.on));
  const missing = failed ? null : !form ? "Reading what the job was closed with…"
    : correctingMissing(form, read, actionsBlocker(wo, form.actions), !!answers || said(form) !== said(start),
      runsOut ? "Check when the certificate runs out." : null);
  const reopening = form?.how === "reopen";
  return (
    <FormModal title={`Correct the close of #${wo.number}`} submitLabel={reopening ? "Open it again" : "Correct the close"}
               onClose={onClose} canSubmit={!failed && !missing} missing={missing}
               onSubmit={async () => onDone(reopening ? await reopenWorkOrder(wo.id, form.reason.trim())
                 : await correctClose(wo.id, correctionBody(form, actionBodies(wo, form.actions), answers)))}>
      {failed && <Callout tone="danger">{failed}</Callout>}
      {!form && !failed && <Loading shape="fields" rows={3} />}
      {form && !read.can && <InTheWay ways={read.in_the_way} legal={rows.length > 0} />}
      {form && read.can && (
        <Field label="What's wrong with it?">
          <ChoiceChips label="What's wrong with it?" value={form.how} options={HOW} onChange={(how) => set({ how })} />
        </Field>
      )}
      {form && reopening && (
        <p className="m-0">Everything recorded when it was closed is undone, and the job is open as it was before: what was fitted,
          when its tasks were last done, readings and parts. The first close stays in the job&apos;s history.</p>
      )}
      {form?.how === "correct" && (
        <>
          <p className="m-0">It was closed as done on {fmtDate(read.said.on)}. Change what was wrong and leave the rest. What was fitted,
            due dates, readings, parts and life data follow, and the first version stays in the job&apos;s history.</p>
          {wo.package && <p className="m-0 text-muted">To change what a line says, open the job again instead.</p>}
          <WorkActions wo={wo} actions={form.actions} correcting names={read.names}
                       onActions={(next) => setForm((f) => ({ ...f, actions: typeof next === "function" ? next(f.actions) : next }))} />
          <Field label="Done on"><DateInput value={form.on} max={workspaceToday()} onChange={(e) => set({ on: e.target.value })} /></Field>
        </>
      )}
      {form && !reopening && rows.length > 0 && (
        <Section title={LEGAL_MARK}>
          <div className="rcm-form">
            {rows.length === 1 && <p className="text-muted m-0 wrap-anywhere">{rows[0].name}{rows[0].law ? ` · ${rows[0].law}` : ""}</p>}
            <LegalFields rows={rows} form={legal} onChange={setLegal} on={form.on} />
          </div>
        </Section>
      )}
      {form && !reopening && (
        <Field label="Closing notes"><TextArea rows={2} value={form.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
      )}
      {form && (
        <Field label="Why" help="Kept with the first version in the job's history.">
          <TextArea rows={2} value={form.reason} onChange={(e) => set({ reason: e.target.value })} />
        </Field>
      )}
    </FormModal>
  );
}

// What has been recorded since that rests on the close: each, with its job, and what to do.
function InTheWay({ ways, legal }) {
  const jobs = ways.some((w) => w.work_order);
  return (
    <Callout tone="warning" role={null} title={legal ? "Only the closing notes and what's said of work required by law can be changed now" : "Only the closing notes can be changed now"}>
      <ul className="maint-list">
        {ways.map((w) => (
          <li key={w.text}>{w.text[0].toUpperCase() + w.text.slice(1)}.
            {w.work_order && <> <Link to={workOrderPath(w.work_order.id)}>Go to #{w.work_order.number}</Link></>}</li>
        ))}
      </ul>
      <p className="m-0">{jobs ? "To change more, open the later job again first, the latest before the others." : "To change more, put that right first."}
        {" "}What failed can be changed on the job&apos;s page.</p>
    </Callout>
  );
}
