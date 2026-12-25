import { useState } from "react";
import { acceptTaskLimit, removePackageTask, updatePackage } from "../api.js";
import { acceptedText, askTitle, limitRows, nothingToSay, oftenBody, oftenTitle, taskNamed, taskPlace } from "../packageLimits.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import Button from "./ui/Button.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";
import { TextArea } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import FormModal from "./ui/FormModal.jsx";
import { sendErrorText } from "./ui/useSendOnce.js";
import "./PackageLimits.css";

// A package's tasks against their own limits (packageLimits.js): the ones it visits later than
// they allow, with the choices (take the task out, or accept it with a reason), then the ones it
// visits far more often than they ask, with "do it every 2nd visit". Draws nothing when there's
// nothing to say.
//
// One component, three places: the package's page, the Explorer's package pane, and a task's own
// panel (`tasks` is that one task, and `own` leaves its name out). `pkg` is {id, name}; `live`
// false (a retired package) shows no choices, nor does it to someone who may only read. `onChanged(pkg, said)`: the package as saved, and
// the words for what was done.
export default function PackageLimits({ pkg, tasks, live = true, own = false, onChanged }) {
  const confirm = useConfirm();
  const viewOnly = useViewOnly();
  const can = live && !viewOnly;
  const [accepting, setAccepting] = useState(null); // the task being accepted
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const rows = limitRows(tasks);
  const send = async (fn, said) => {
    setBusy(true);
    setFailed(null);
    try {
      onChanged(await fn(), said);
    } catch (e) {
      setFailed(sendErrorText(e));
    } finally {
      setBusy(false);
    }
  };
  if (nothingToSay(rows)) return null;
  const takeOut = (t) => confirm({
    title: "Take this task out?", body: `“${named(t)}” is raised on its own again, by its own limits.`,
    confirmLabel: "Take it out", pendingLabel: "Taking out…", failedWhat: "take it out",
    run: () => removePackageTask(pkg.id, t.task_id).then((fresh) => { onChanged(fresh, `Took ${named(t)} out of ${pkg.name}.`); return true; }),
  });
  const named = (t) => (own ? t.name : taskNamed(t, pkg));
  const name = (t) => (own ? null : <><strong>{t.name}</strong>{taskPlace(t, pkg) && ` on ${taskPlace(t, pkg)}`}. </>);
  return (
    <div className="stack gap-3 pk-limits-box">
      {rows.ask.length > 0 && (
        <Callout tone="warning" role={null} className="m-0"
                 title={own ? "Its package visits it too late" : askTitle(rows.ask.length)}>
          <ul className="pk-limits">
            {rows.ask.map((t) => (
              <li key={t.task_id}>
                <p className="m-0">{name(t)}{t.own_limit.text}.</p>
                <p className="m-0">{t.own_limit.why}</p>
                {can && (
                  <div className="cluster mt-2">
                    <Button variant="secondary" size="sm" disabled={busy} onClick={() => takeOut(t)}
                            aria-label={`Take ${named(t)} out of ${pkg.name}`}>Take it out…</Button>
                    <Button variant="secondary" size="sm" disabled={busy} onClick={() => setAccepting(t)}
                            aria-label={`Accept the later visit of ${named(t)}`}>Accept with a reason…</Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Callout>
      )}
      {rows.often.length > 0 && (
        <Callout tone="info" className="m-0" title={own ? "Its package visits it more often than it needs" : oftenTitle(rows.often.length)}>
          <ul className="pk-limits">
            {rows.often.map((t) => (
              <li key={t.task_id}>
                <p className="m-0">{name(t)}{t.visited_often.text}.</p>
                {can && (
                  <Button variant="secondary" size="sm" className="mt-2" disabled={busy}
                          aria-label={`Do ${named(t)} ${t.visited_often.offer}`}
                          onClick={() => send(() => updatePackage(pkg.id, oftenBody(t)), `${named(t)} is done ${t.visited_often.offer} now.`)}>
                    Do it {t.visited_often.offer}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Callout>
      )}
      {rows.unknown.map((t) => (
        <p key={t.task_id} className="text-muted sm m-0">{name(t)}{t.own_limit.text}.</p>
      ))}
      {rows.accepted.map((t) => (
        <p key={t.task_id} className="text-muted sm m-0">
          {name(t)}{t.own_limit.text}. {acceptedText(t.own_limit)}.{" "}
          {can && (
            <button type="button" className="link" disabled={busy} aria-label={`Take back the acceptance of ${named(t)}`}
                    onClick={() => send(() => acceptTaskLimit(pkg.id, t.task_id, { accept: false }), `${named(t)}: no longer accepted.`)}>
              Take this back
            </button>
          )}
        </p>
      ))}
      {failed && <InlineError>{failed}</InlineError>}
      {accepting && (
        <AcceptDialog task={accepting} pkg={pkg} place={own ? "" : taskPlace(accepting, pkg)} onClose={() => setAccepting(null)}
                      onDone={(fresh) => { setAccepting(null); onChanged(fresh, `Accepted for ${named(accepting)}.`); }} />
      )}
    </div>
  );
}

function AcceptDialog({ task, pkg, place, onClose, onDone }) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title="Accept the later visit" submitLabel="Accept" pendingLabel="Saving…" canSubmit={!!reason.trim()}
               missing={reason.trim() ? null : "Give a reason to accept it."} onClose={onClose}
               onSubmit={async () => onDone(await acceptTaskLimit(pkg.id, task.task_id, { reason: reason.trim() }))}>
      <p><strong>{task.name}</strong>{place && ` on ${place}`}. {task.own_limit.text}. {task.own_limit.why}</p>
      <Field label="Reason" help="No date moves. It's asked again when the task's interval or the package's changes.">
        <TextArea rows={3} autoFocus value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
      </Field>
    </FormModal>
  );
}
