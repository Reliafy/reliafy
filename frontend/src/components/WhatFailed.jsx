import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getMaintenancePosition, sayWhatFailed } from "../api.js";
import { explorerPath } from "../assetTree.js";
import { KINDS } from "./WorkDoneForm.jsx";
import { changesText, modesToOffer, sayBlocker, startSaying, whatToSend } from "../whatFailed.js";
import { FailureModePicker, Field, fmtDate } from "./MaintenanceParts.jsx";
import Callout from "./ui/Callout.jsx";
import { Select } from "./ui/Controls.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";

// A closed job's page: say what failed, or put it right. about: one of what_failed.can (whatFailed.js): one of the
// job's actions, or the job itself where nothing was recorded.
export function SayWhatFailed({ wo, about, onClose, onDone }) {
  const [form, setForm] = useState(() => startSaying(wo, about));
  const [read, setRead] = useState({ at: null, position: null, error: null });
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  useEffect(() => {
    if (!form.at) return undefined;
    let on = true;
    getMaintenancePosition(form.at).then((position) => on && setRead({ at: form.at, position, error: null }),
                                         (e) => on && setRead({ at: form.at, position: null, error: e.message }));
    return () => { on = false; };
  }, [form.at]);
  const did = wo.actions.find((a) => a.id === about.action_id);
  const ready = !form.at || read.at === form.at;
  const missing = ready ? sayBlocker(wo, about, form) : "Reading the asset's failure modes…";
  return (
    <FormModal title={`What failed: #${wo.number}`} submitLabel="Save" onClose={onClose} canSubmit={!missing && !read.error} missing={missing}
               onSubmit={async () => onDone(await sayWhatFailed(wo.id, whatToSend(about, form)))}>
      <p className="m-0">{did ? `${KINDS.find((k) => k.id === did.kind)?.label || "Done"}${about.places.length === 1 ? ` on ${about.places[0].name}` : ""}, ${fmtDate(wo.closed)}.`
        : `The job was closed on ${fmtDate(wo.closed)} with nothing recorded. Saying what failed records a repair that day.`}
        {" "}It counts as if it had been said then, and the job keeps what it said before.</p>
      {about.places.length > 1 && (
        <Field label="On">
          <Select value={form.at} onChange={(e) => set({ at: e.target.value, mode: { choice: "", typed: "" } })}>
            {!form.at && <option value="">Choose…</option>}
            {about.places.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
      )}
      {about.reason && (
        <Field label="Did it fail?">
          <Select value={form.failed ? "yes" : "no"} onChange={(e) => set({ failed: e.target.value === "yes" })}>
            <option value="yes">Yes, it failed</option>
            <option value="no">No, a planned replacement</option>
          </Select>
        </Field>
      )}
      {!ready && <Loading shape="fields" rows={1} />}
      {ready && read.error && <Callout tone="danger">{read.error}</Callout>}
      {ready && read.position && form.failed !== false && (
        <Field label={about.reason ? "Which way did it fail?" : "Failure mode"}>
          <FailureModePicker modes={modesToOffer(read.position, wo, about, form.at)} classModes={read.position.class_failure_modes}
                             value={form.mode} onChange={(mode) => set({ mode })} />
        </Field>
      )}
    </FormModal>
  );
}

// What was said of one action since the job closed: who, when, and what it said before.
export function WhatFailedChanges({ wo, actionId }) {
  return changesText(wo, actionId, fmtDate).map((text, i) => <div key={i} className="text-muted sm wrap-anywhere">{text}</div>);
}

// The models fitted to what the job used to say. The daily run fits a class's again once it counts a failure more;
// the others wait for someone.
export function OutOfDateSince({ wo }) {
  const models = wo.what_failed?.out_of_date || [];
  if (!models.length) return null;
  return (
    <Callout tone="warning" role={null} title={models.length === 1 ? "A life model is out of date" : `${models.length} life models are out of date`} className="mt-3">
      {models.map((x) => (
        <p key={x.model_id} className="m-0">
          <Link to={explorerPath("positions", { sel: x.position.id, tab: "models" })}>{x.name}</Link>, on {x.position.name}.{" "}
          {x.text}.
          {x.decisions.length > 0 && ` ${x.decisions.length === 1 ? "A decision rests" : `${x.decisions.length} decisions rest`} on it: ${x.decisions.map((d) => `${d.text} (${d.position})`).join(", ")}.`}
        </p>
      ))}
    </Callout>
  );
}
