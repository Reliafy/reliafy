import { useEffect, useState } from "react";
import { previewClose } from "../api.js";
import usePreview from "../usePreview.js";
import Section from "./ui/Section.jsx";
import Fold from "./ui/Fold.jsx";
import { Checkbox } from "./ui/Controls.jsx";
import RestartRows, { OpenJobs } from "./RestartRows.jsx";
import { LaterNote } from "./CountsFrom.jsx";
import { formatDate } from "../dates.js";
import {
  alsoDidMeta, alsoDidOpen, alsoDidSummary, chooseVisit, countFromDone, hasRestarts, previewBody, restNotes, stillOffered, tickAlsoDid, tickCancel,
} from "../restarts.js";

// What closing this job does to other work, in the close form (WorkDoneForm.jsx), before it's closed:
// the planned tasks here it may have done as well, to tick ("This also did"), with the choice to count
// from the day it was done for one required by law whose next date falls late; what it restarts, each
// with the date before and after; and the open jobs of those, to cancel at the same time. Nothing
// shows when there's nothing to say. The server's preview runs the same close on a throwaway copy.
//
//   wo      the work order
//   body    what the form would send ({actions, on, not_done})
//   value   the ticks (NO_RESTARTS to start); onChange(value)
//   onTicked(rows)  the planned tasks ticked, as the preview has them (which a law requires: LegalParts.jsx)
//   busy    the close is on its way: nothing more is asked about a job that's closing
const FEW = 6;

export default function CloseRestarts({ wo, body, value, onChange, onTicked, busy = false }) {
  const { shown, error, retry } = usePreview((b) => previewClose(wo.id, b), busy ? null : previewBody(body, value));
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!shown) return;
    const kept = stillOffered(value, shown);
    if (kept !== value) onChange(kept);
  }, [shown]); // only when a new answer comes: the ticks it no longer offers go
  useEffect(() => {
    onTicked?.((shown?.also_did || []).filter((r) => value.also_did.includes(r.id)));
  }, [shown, value.also_did, onTicked]);
  // Someone who may only view (402, 403) can't close it either: nothing to say here.
  if (error && !shown && [402, 403].includes(error.status)) return null;
  if (error && !shown) {
    return (
      <p className="text-muted sm" role="status">
        Couldn&apos;t work out what closing this moves: {error.message}{" "}
        <button type="button" className="link" onClick={retry}>Try again</button>. It can still be closed.
      </p>
    );
  }
  if (!shown) return null;
  const rows = shown.also_did || [];
  const ticked = rows.filter((r) => value.also_did.includes(r.id));
  const list = all ? rows : rows.filter((r, i) => i < FEW || value.also_did.includes(r.id));
  const notes = restNotes(shown);
  return (
    <>
      {error && (
        <p className="text-muted sm" role="status">
          Couldn&apos;t check this again: {error.message} <button type="button" className="link" onClick={retry}>Try again</button>
        </p>
      )}
      {rows.length > 0 && (
        <Fold title="This also did" summary={alsoDidSummary(rows, ticked)} defaultOpen={alsoDidOpen(wo, rows)}>
          <div className="stack gap-1">
            <p className="text-muted sm m-0">
              Planned tasks here that aren&apos;t on this job. Tick any it did as well: each is recorded as done by this job, on its day.
            </p>
            {list.map((r) => (
              <Checkbox key={r.id} checked={value.also_did.includes(r.id)} onChange={(e) => onChange(tickAlsoDid(value, r.id, e.target.checked))}
                        label={<>{r.name}{alsoDidMeta(r, wo.subject?.id) && <span className="text-muted sm"> · {alsoDidMeta(r, wo.subject?.id)}</span>}</>} />
            ))}
            {list.length < rows.length && <p className="m-0"><button type="button" className="link" onClick={() => setAll(true)}>Show all {rows.length}</button></p>}
          </div>
        </Fold>
      )}
      {(shown.later || []).filter((x) => value.also_did.includes(x.task_id)).map((x) => (
        <LaterNote key={x.task_id} later={x} named chosen={value.from_done.includes(x.task_id)} disabled={busy}
                   after={`Next due ${formatDate(x.if_done)}: from now on it counts from the day it was done.`}
                   onChoose={(yes) => onChange(countFromDone(value, x.task_id, yes))} />
      ))}
      {hasRestarts(shown) && (
        <Section title="Closing this moves" count={shown.restarted.length || null}>
          {shown.restarted.length > 0 && (
            <RestartRows rows={shown.restarted} choices={value.choices} onChoice={(id, v) => onChange(chooseVisit(value, id, v))} />
          )}
          {notes.map((t) => <p key={t} className="text-muted sm m-0">{t}</p>)}
        </Section>
      )}
      <OpenJobs jobs={shown.open_jobs} cancel={value.cancel} onTick={(job, on) => onChange(tickCancel(value, job, on))} />
    </>
  );
}
