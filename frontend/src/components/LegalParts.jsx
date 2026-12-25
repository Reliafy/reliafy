import { useState } from "react";
import { Link } from "react-router-dom";
import { addLegalResult } from "../api.js";
import {
  FIELDS, NO_ANSWERS, RESULTS, blanksOf, certificateText, expiresProblem, fillBody, fillLabel, lawText, legalName, notSaidText, oneLaw,
  resultOf, setOwn, setResult, withBlanks, withOwn, NO_PROOF,
} from "../legalWork.js";
import { LEGAL_MARK, workOrderPath } from "../maintenanceOrders.js";
import { AddDocument, Field } from "./MaintenanceParts.jsx";
import Panel from "./Panel.jsx";
import Button from "./ui/Button.jsx";
import Card from "./ui/Card.jsx";
import Chip from "./ui/Chip.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import FormModal from "./ui/FormModal.jsx";
import { Cluster, Stack } from "./ui/Layout.jsx";
import Section from "./ui/Section.jsx";

// Work required by law on a job (docs/design-system/components/LegalParts.md): what its close asks, what a closed
// job says, and adding what was left out. The words and what's sent are in legalWork.js.

// The words an empty box shows when a job's certificate or report is added.
export const CERTIFICATE = { url: "https://example.com/certificate.pdf", title: "Annual inspection certificate" };

// Who inspected it, the result and the certificate: one inspector and one certificate for all the tasks, and a result
// each. A task that had another inspector or certificate says so for itself.
//   rows      [{task_id, name, law, on?}]
//   form      legalWork.js NO_ANSWERS or startAnswers(rows); onChange(form)
//   on        the day the work was done: a certificate can't run out before it
//   ask       row => which of FIELDS to ask of it (a closed job: only what's blank)
//   required  who and the result must be given (a close in the app)
export function LegalFields({ rows, form, onChange, on = "", ask = () => FIELDS, required = false }) {
  const asked = (k) => rows.filter((r) => !form.own[r.task_id]).some((r) => ask(r).includes(k));
  const several = rows.length > 1;
  const results = rows.filter((r) => ask(r).includes("result"));
  const certificate = (
    <Certificate value={form} on={on} number={asked("number")} expires={asked("expires")} onChange={(patch) => onChange({ ...form, ...patch })} />
  );
  return (
    <>
      <Who value={form.who} show={asked("who")} required={required} several={several} onChange={(who) => onChange({ ...form, who })} />
      {/* For several, what goes on all of them comes before what's said of each. */}
      {several && certificate}
      {!several && results.length > 0 && (
        <Field label="Result" optional={!required}>
          <ChoiceChips label="Result" options={RESULTS} value={form.results[rows[0].task_id] || ""} clearable={!required}
                       onChange={(v) => onChange(setResult(form, rows[0].task_id, v))} />
        </Field>
      )}
      {several && (
        <Field as="fieldset" label="Result of each" optional={!required}>
          <Stack gap={3}>
            {rows.map((r) => <OneOfSeveral key={r.task_id} row={r} rows={rows} form={form} onChange={onChange} on={on} ask={ask(r)} required={required} />)}
          </Stack>
        </Field>
      )}
      {!several && certificate}
      {rows.some((r) => form.results[r.task_id] === "failed") && (
        <p className="text-muted sm m-0">A failed inspection was still done, so the next date moves on. The list of work required by
          law says Failed until a later one passes. Once this is closed you can raise the repair from it.</p>
      )}
    </>
  );
}

function Who({ value, show, required, several, onChange }) {
  if (!show) return null;
  return (
    <Field label={several ? "Who inspected or did them" : "Who inspected or did it"} optional={!required} help="A person or a company, such as an outside inspector.">
      <TextInput value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

function Certificate({ value, on, number, expires, onChange }) {
  if (!number && !expires) return null;
  return (
    <Cluster gap={3} align="start">
      {number && (
        <Field label="Certificate or report number" optional>
          <TextInput value={value.number} onChange={(e) => onChange({ number: e.target.value })} />
        </Field>
      )}
      {expires && (
        <Field label="Certificate runs out" optional error={expiresProblem(value.expires, on) || null}>
          <DateInput value={value.expires} min={on || undefined} onChange={(e) => onChange({ expires: e.target.value })} />
        </Field>
      )}
    </Cluster>
  );
}

function OneOfSeveral({ row, rows, form, onChange, on, ask, required }) {
  const own = form.own[row.task_id];
  const name = legalName(row, rows);
  const others = ask.some((k) => k !== "result");
  return (
    <Stack gap={1} data-testid="legal-line">
      <span className="wrap-anywhere">{name}{row.law && !oneLaw(rows) && <span className="text-muted sm"> · {row.law}</span>}</span>
      <Cluster>
        {ask.includes("result") && (
          <ChoiceChips label={`Result: ${name}`} options={RESULTS} value={form.results[row.task_id] || ""} clearable={!required}
                       onChange={(v) => onChange(setResult(form, row.task_id, v))} />
        )}
        {others && (
          <Button variant="link" size="sm" className="quiet" aria-label={`${own ? "Same inspector and certificate as the others" : "Different inspector or certificate"}: ${name}`}
                  onClick={() => onChange(withOwn(form, row.task_id, !own))}>
            {own ? "Same as the others" : "Different inspector or certificate"}</Button>
        )}
      </Cluster>
      {own && (
        <Card size="inner" pad="sm" role="group" aria-label={`Its own inspector and certificate: ${name}`}>
          <div className="rcm-form">
            <Who value={own.who} show={ask.includes("who")} required={required} onChange={(who) => onChange(setOwn(form, row.task_id, { who }))} />
            <Certificate value={own} on={on} number={ask.includes("number")} expires={ask.includes("expires")}
                         onChange={(patch) => onChange(setOwn(form, row.task_id, patch))} />
          </div>
        </Card>
      )}
    </Stack>
  );
}

// What closing a job asks of the work a law requires (WorkDoneForm.jsx).
//   rows    the tasks asked about; again: those that failed on the job this one was raised from, to tick if they were
//           inspected again here
//   onFile  a file or link was added to the job
export function LegalClosing({ wo, rows, again = [], form, onChange, on, onFile }) {
  if (!rows.length && !again.length) return null;
  const ticked = again.filter((r) => form.again.includes(r.task_id));
  const all = [...rows, ...ticked];
  return (
    <Section title={LEGAL_MARK} data-testid="legal-closing">
      <div className="rcm-form">
        {again.map((r) => (
          <Checkbox key={r.task_id} checked={form.again.includes(r.task_id)}
                    onChange={(e) => onChange({ ...form, again: e.target.checked ? [...form.again, r.task_id] : form.again.filter((x) => x !== r.task_id) })}
                    label={<>{r.name} was inspected again <span className="text-muted sm">· it failed{wo.raised_from ? ` on #${wo.raised_from.number}` : ""}</span></>} />
        ))}
        {all.length === 1 && <p className="text-muted m-0 wrap-anywhere">{all[0].name}{all[0].law ? ` · ${all[0].law}` : ""}</p>}
        {all.length > 1 && <p className="text-muted m-0 wrap-anywhere">This job does {all.length} tasks required by law{oneLaw(all) ? `: ${oneLaw(all)}` : ""}.</p>}
        {all.length > 0 && <LegalFields rows={all} form={form} onChange={onChange} on={on} required />}
        {all.length > 0 && <Proof wo={wo} onFile={onFile} />}
      </div>
    </Section>
  );
}

// The certificate or report itself, added to the job there and then: there's nothing to lose if it isn't closed.
function Proof({ wo, onFile }) {
  const [adding, setAdding] = useState(null);
  const files = wo.documents || [];
  return (
    <Field as="fieldset" label="Certificate or report" optional help={files.length ? null : "A PDF or a link. It can be added after the job is closed."}>
      {files.length > 0 && <p className="text-muted m-0 wrap-anywhere">On this job: {files.map((d) => d.title).join(", ")}</p>}
      {adding ? (
        <AddDocument which={adding} target={{ target_id: wo.id }} kind="certificate" example={CERTIFICATE} onCancel={() => setAdding(null)}
                     onAdded={() => { setAdding(null); onFile?.(); }} />
      ) : (
        <Cluster>
          <Button variant="secondary" size="sm" onClick={() => setAdding("link")}>Add a link</Button>
          <Button variant="secondary" size="sm" onClick={() => setAdding("pdf")}>Add a PDF</Button>
        </Cluster>
      )}
    </Field>
  );
}

// What an open job says of it, near its top: which law, and what closing it will ask.
export function LegalNote({ wo }) {
  const rows = (wo.legal || []).filter((r) => !r.again);
  if (!rows.length) return null;
  return (
    <p className="text-muted">
      {rows.length === 1 ? `${lawText(rows[0].law)}.` : `${rows.length} of its tasks are required by law.`} Closing it asks who inspected
      {" "}{rows.length === 1 ? "it" : "them"} and the result.
    </p>
  );
}

// What a closed job says of each task required by law, with what's missing, and the way to add it.
//   onChanged(work order)  something was added
export function LegalSaid({ wo, viewOnly = false, onChanged }) {
  const [adding, setAdding] = useState(false);
  const rows = wo.legal || [];
  if (wo.status !== "closed" || !rows.length) return null;
  const add = viewOnly ? null : fillLabel(rows);
  return (
    <Panel.Section title={LEGAL_MARK} headingLevel={2} page aside={add && <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>{add}</Button>}>
      <ul className="maint-list" data-testid="legal-said">
        {rows.map((r) => <Said key={r.task_id} row={r} rows={rows} from={wo.raised_from} />)}
      </ul>
      {adding && <AddWhatsMissing wo={wo} rows={withBlanks(rows)} onClose={() => setAdding(false)} onDone={(d) => { setAdding(false); onChanged(d); }} />}
    </Panel.Section>
  );
}

function Said({ row, rows, from }) {
  const result = resultOf(row.result);
  const line = [row.who && `Inspected by ${row.who}`, certificateText(row), notSaidText(row.missing)].filter(Boolean).join(" · ");
  return (
    <li>
      <Stack gap={1}>
        <Cluster>
          <span className="wrap-anywhere">{legalName(row, rows)}</span>
          {result && <Chip tone={result.tone}>{result.label}</Chip>}
          {row.missing.includes("proof") && <Chip tone="warning">{NO_PROOF}</Chip>}
          {row.expired && <Chip tone="danger">Certificate run out</Chip>}
        </Cluster>
        {line && <span className="wrap-anywhere">{line}</span>}
        {(row.law || row.again) && (
          <span className="text-muted sm wrap-anywhere">{row.law}
            {row.again && <>{row.law ? " · inspected" : "Inspected"} again after it failed{from && <> on <Link to={workOrderPath(from.id)}>#{from.number}</Link></>}</>}</span>
        )}
      </Stack>
    </li>
  );
}

function AddWhatsMissing({ wo, rows, onClose, onDone }) {
  const [form, setForm] = useState(NO_ANSWERS);
  const body = fillBody(rows, form);
  const late = [form, ...Object.values(form.own)].some((x) => expiresProblem(x.expires, wo.closed));
  const missing = late ? "Check when the certificate runs out." : body.length ? null : "Give at least one of these.";
  return (
    <FormModal title={`Add to #${wo.number}`} submitLabel="Add" onClose={onClose} canSubmit={!missing} missing={missing}
               onSubmit={async () => onDone(await addLegalResult(wo.id, body))}>
      <p className="m-0">Only what the job doesn&apos;t say yet is here. To change something it does say, use Correct this close.</p>
      {rows.length === 1 && <p className="text-muted m-0 wrap-anywhere">{rows[0].name}{rows[0].law ? ` · ${rows[0].law}` : ""}</p>}
      <LegalFields rows={rows} form={form} onChange={setForm} on={wo.closed} ask={blanksOf} />
      <p className="text-muted sm m-0">A PDF or a link goes under Documents on the job&apos;s page.</p>
    </FormModal>
  );
}
