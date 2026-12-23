import { readingParts } from "../datasetReading.js";
import ReadingEditor, { readingWaiting } from "./ReadingEditor.jsx";
import { ErrorNotice } from "./StorageCap.jsx";
import { InlineError } from "./ui/Callout.jsx";

import Card from "./ui/Card.jsx";
// A fit flow's one line for a saved dataset's reading, in place of the column
// questions: "Time to failure (x) = Age (hours) · Failed or still running (c) = Status · Item (i) = Tag ·
// Failure mode = Mode · Covariates (Z): Load, Site", with Change (edit the dataset's reading). A reading the app
// guessed (a dataset saved before readings) says "guessed — check it" with
// "Looks right", which keeps it (the user's own action), until it's confirmed.
//
// ``use``: what this model takes from it, [role] (e.g. ["x", "c", "z"]): the
// other roles are shown quieter. ``note``: a line under it (what this model
// does with the reading, e.g. one life per item). ``readOnly``: a sample or a
// view-only share — Change then edits a copy used for this fit only. ``kind``: what the rows hold
// (datasetReading.valueKind), so the time is called what it is.
export default function ReadingSummary({
  name, reading, source = "saved", use = null, note = null, onChange, onConfirm, confirming = false, readOnly = false,
  kind = undefined,
}) {
  const parts = readingParts(reading, kind);
  // "once": changed for this fit only (the dataset keeps its own reading).
  const once = source === "once";
  const guessed = source !== "saved" && !once;
  const used = (key) => !use || use.includes(key) || ((key === "xl" || key === "xr") && use.includes("x"));
  return (
    <Card size="inner" pad="sm" className={"reading-summary" + (guessed ? " guessed" : "")} data-wt="reading-summary">
      <div className="reading-summary-line">
        <span className="text-muted">{name ? <>How “{name}” is read:</> : "How the columns are read:"}</span>
        <span className="reading-summary-parts">
          {parts.map((p, i) => (
            <span key={p.key} className={"reading-part" + (used(p.key) ? "" : " unused")}>
              {i > 0 && <span className="reading-sep" aria-hidden="true"> · </span>}
              <span className="reading-word">{p.label}</span>
              {p.letter && <> <code className="text-muted">({p.letter})</code></>}
              {p.list ? ": " : " = "}{p.value}
            </span>
          ))}
        </span>
        {guessed && (
          <span className="reading-badge" role="status"
                title="Read from the column names and values, not set by anyone yet: check each role, then press Looks right (or Change)">
            guessed — check it
          </span>
        )}
        {once && <span className="reading-badge" role="status">this fit only</span>}
        <span className="reading-summary-actions">
          {guessed && onConfirm && !readOnly && (
            <button type="button" className="secondary sm" onClick={onConfirm} disabled={confirming}>
              {confirming ? "Saving…" : "Looks right"}
            </button>
          )}
          {onChange && <button type="button" className="link" onClick={onChange}>Change</button>}
        </span>
      </div>
      {note && <p className="reading-summary-note text-muted sm">{note}</p>}
    </Card>
  );
}

// Change: the dataset's reading edited with the upload's selectors, kept for
// the dataset (later fits use it; models already made keep the reading they
// were fitted with). ``rd``: useDatasetReading. A sample or view-only share
// can't keep one: the change is used for this fit only, and says so.
// ``fit``: false on the dataset's own page (no fit to use it for only). ``events``: for a repairable fit.
export function ReadingChange({ name, rd, onDone, fit = true, need = [], events = false }) {
  if (!rd.editing) return null;
  const waiting = readingWaiting(rd.draft, rd.facts, rd.nRows, { need, events });
  const save = async () => {
    if (await rd.keep(rd.draft)) onDone?.();
  };
  return (
    <Card as="section" size="inner" pad="sm" className="reading-change" aria-label="Change how the columns are read">
      <h3 className="reading-change-h">Change how “{name}” is read</h3>
      <p className="text-muted m-0">
        {rd.readOnly
          ? "This dataset isn't yours to change, so this reading is used for this fit only."
          : `Save keeps it with the dataset: later models use it (models already made keep the reading they were fitted with). The rows themselves never change.${fit ? " Use for this fit only leaves the dataset as it is." : ""}`}
      </p>
      <ReadingEditor columns={rd.cols.columns} facts={rd.facts} nRows={rd.nRows} reading={rd.draft}
                     onChange={rd.setDraft} disabled={rd.saving} need={need} events={events} />
      <ErrorNotice error={rd.error} />
      <div className="row reading-change-foot m-0">
        <button type="button" className="secondary" onClick={rd.cancelChange} disabled={rd.saving}>Cancel</button>
        {waiting && <InlineError as="span" warning className="ds-next-why">{waiting}</InlineError>}
        {!rd.readOnly && fit && (
          <button type="button" className="secondary" onClick={() => { rd.useOnce(rd.draft); onDone?.(); }}
                  disabled={!!waiting || rd.saving}
                  title="Fit with this reading without changing the dataset's (one clock of two, or no failure mode, say)">
            Use for this fit only
          </button>
        )}
        <button type="button" onClick={save} disabled={!!waiting || rd.saving}>
          {rd.saving ? "Saving…" : rd.readOnly ? "Use this reading" : "Save the reading"}
        </button>
      </div>
    </Card>
  );
}
