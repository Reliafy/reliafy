import { useState } from "react";
import ColumnMapper from "./ColumnMapper.jsx";
import { dataStepNotes } from "../lifeData.js";
import {
  ROLES, lateEntryNote, lifeMapping, likelyCounts, oneUnitNote, readingIssues, readingNotes, readingWaiting, setRole, toggleZ, valueKind, withZ, zLine, notUsedReason,
} from "../datasetReading.js";
import { countsFailures } from "../datasetGuess.js";
import { otherLives, setOneStream, spareMode, READING_MAIN, READING_MORE, READINGS_MAIN, READINGS_MORE } from "../datasetReading.js";
import { defaultSecondUnit } from "../twoClocks.js";
import Field from "./ui/Field.jsx";
import InputGroup, { Addon } from "./ui/InputGroup.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import { recordEndIssue } from "../recurrentMapping.js";
import { formatCount } from "../format.js";

// How a dataset's columns are read for modelling (datasetReading.js): the
// shared Data-step selectors (ColumnMapper) for x (with its range xl to xr, folded until it's
// needed) and c (with what each value means), then under "More columns" n, tl, tr, i, m,
// the failure mode, the state and the second clock (with its unit), then
// Z, the covariates: every column not given a role, less the ones guarded as
// "not used" (an id, a date, free text, one value), each one tap to include.
// n is shown with the first rows, not folded, when the file has a count, or a covariate that may be
// one (likelyCounts): a count left unnoticed would make each row one unit.
// Used by New dataset (Data) and by every fit flow's Change.
//
//   <ReadingEditor columns={cols} facts={facts} nRows={n} reading={r} onChange={setR} />
//
// ``onChange`` is a state setter: it is given an updater (cur => next), as
// the selectors can change the unit and the role in one go.
// x and c are required (c: a column, or "every row failed" ticked; a range or
// a table of readings needs none): readingIssues says why beside the selector.
// ``readings``: a table of readings (Measurements: degradation, condition): i, x and m first,
// no failure status needed (c is optional, under More columns) and no "every row failed" tick.
// ``onDates``: the days can be worked out beside it (New dataset), so a column of dates says where.
// ``extra``: issues the dialog found in the rows themselves (rows with no time at all).
// ``onLeaveOut(col, issue)``: leave out the rows with no value in x, or with a cell that isn't a
// number in a number column (the new-dataset dialog reads its file again without them); offered
// beside that note.
// ``need``: roles the fit in hand needs that are usually folded under More columns (i, for a
// condition-and-life fit): shown first, not folded, and not marked optional.
// ``events``: the fit in hand is repairable, so the times are each failure's.
export default function ReadingEditor({ columns, facts, nRows, reading, onChange, disabled = false, readings = false, onLeaveOut = null, onDates = false, need = [], events = false, extra = [] }) {
  // What the rows hold (a life, a failure of a system that keeps failing, a reading, a strength): names the time column.
  const kind = valueKind(reading, facts, nRows, { readings, events });
  const mainRows = readings ? READINGS_MAIN : READING_MAIN;
  const moreRows = readings ? READINGS_MORE : READING_MORE;
  const maybeCounts = readings ? [] : likelyCounts(reading, facts, nRows);
  // Decided for the file in hand, and kept: a row never moves while its column is being picked.
  const file = columns.join("\n");
  const showCount = !!reading.n || maybeCounts.length > 0;
  // The item read from the file is in the open too, so it alone doesn't open every row folded with it;
  // a repairable reading keeps it beside where the record ends.
  // With modes and no item or status, the rows may be one system's failures: the tick that says so is under the item.
  const maybeLog = !reading.i && !reading.c && !reading.m && !reading.e && !!spareMode(reading, facts);
  const showItem = (!!reading.i && kind !== "events") || maybeLog;
  const [kept, setKept] = useState({ file, count: showCount, item: showItem });
  if (kept.file !== file || (maybeCounts.length > 0 && !kept.count)) setKept({ file, count: showCount, item: showItem });
  const promoted = need.filter((r) => moreRows.includes(r));
  const first = readings ? [] : [kept.count && "n", kept.item && "i"].filter((r) => r && !promoted.includes(r));
  const issues = [...readingIssues(reading, facts, nRows, { readings, need, events, dates: onDates }), ...extra].map((i) => (
    (["blank-x", "below-zero", "no-time"].includes(i.kind) || (i.kind === "bad-number" && i.values?.length)) && onLeaveOut && !disabled
      ? { ...i, action: { label: `Leave out ${i.n === 1 ? "that row" : `those ${formatCount(i.n)} rows`}`, onClick: () => onLeaveOut(i.col, i) } }
      : i));
  // A 0 in x, named (a failure there can't be fitted). Readings (m) start at 0 as a matter of course.
  const update = (fn) => onChange((cur) => fn(cur || reading));
  const stands = `how many ${kind === "events" ? "failures" : "units"} each row stands for`;
  const countNote = maybeCounts.length > 0 && {
    col: maybeCounts[0], row: "n",
    text: maybeCounts.length === 1
      ? `“${maybeCounts[0]}” holds whole numbers and is used as a covariate. If it says ${stands}, use it as the count.`
      : `${maybeCounts.map((c) => `“${c}”`).join(", ")} hold whole numbers and are used as covariates. If one of them says ${stands}, pick it here.`,
    ...(maybeCounts.length === 1 && !disabled
      ? { action: { label: "Use it as the count", onClick: () => update((cur) => setRole(cur, "n", maybeCounts[0], facts, nRows)) } } : {}),
  };
  const lateNote = readings ? null : lateEntryNote(reading, columns, facts);
  // Where the item is asked for (need, a table of readings), the issue beside it says so instead.
  const unitNote = readings || need.includes("i") ? null : oneUnitNote(reading, facts, nRows);
  const notes = [...(unitNote ? [{ ...unitNote, ...(unitNote.col && !disabled ? { action: { label: `Use “${unitNote.col}” as the item`,
    onClick: () => update((cur) => setRole(cur, "i", unitNote.col, facts, nRows)) } } : {}) }] : []),
    ...(reading.x && !reading.m ? dataStepNotes(lifeMapping(reading), facts) : []), ...readingNotes(reading),
    ...(countNote ? [countNote] : []),
    ...(lateNote ? [{ ...lateNote, ...(disabled ? {} : { action: { label: "Use it as Observed from",
      onClick: () => update((cur) => setRole(cur, "tl", lateNote.col, facts, nRows)) } }) }] : [])];
  const range = !!(reading.xl || reading.xr);
  // A failure-mode column with no status column says it itself: a blank mode is a unit still running.
  const cMissing = !readings && !reading.c && !range && !reading.m && !reading.e;

  // Under a failure-mode column the tick would contradict it (a blank mode is still running), so it isn't shown.
  const failedTick = (cMissing || (reading.all_failed && !reading.e)) && (
    <Checkbox className="xcn-tick" key="all-failed" checked={!!reading.all_failed} disabled={disabled}
              onChange={(e) => { const on = e.target.checked; update((cur) => ({ ...cur, all_failed: on })); }}
              label={countsFailures(reading.n) ? "No status column: each row counts its failures" : "No status column: every row failed"} />
  );

  // No item column: each row is its own unit, unless every row is one stream
  // of events (one fleet's replacements, one system's failures), said here.
  const streamTick = !readings && !reading.i && !reading.m && (
    <Checkbox className="xcn-tick" key="one-stream" checked={!!reading.one_stream} disabled={disabled}
              onChange={(e) => { const on = e.target.checked; update((cur) => setOneStream(cur, on, facts)); }}
              label="No item column: every row is one stream of events (one fleet or one system)" />
  );

  // Where observation stopped, one number for repairable data (a column of ends is tr).
  // Fits use it as their end of test unless they are given their own.
  const recordEndField = !readings && (reading.i || reading.one_stream) && !reading.tr && !reading.m && !range && (
    <Field label="Where the record ends" optional error={recordEndIssue(reading.record_end)} as="fieldset" key="record-end"
           help="For repairable data: when observation stopped (for example 216,000 fleet hours). Fits use it as the end of test unless they are given their own; leave it empty if it stopped at the last failure.">
      <InputGroup label="Where the record ends, and its unit">
        <TextInput type="number" inputMode="decimal" min="0" step="any" value={reading.record_end ?? ""} disabled={disabled}
                   onChange={(e) => { const v = e.target.value.trim(); update((cur) => ({ ...cur, record_end: v === "" ? null : Number(v) })); }}
                   aria-label="Where the record ends" placeholder="e.g. 216000" />
        {reading.unit && <Addon>{String(reading.unit).toLowerCase()}</Addon>}
      </InputGroup>
    </Field>
  );

  const zCols = reading.z || [];
  const off = reading.not_used || [];
  return (
    <div className="reading-editor" aria-disabled={disabled || undefined}>
      <ColumnMapper
        columns={columns}
        mapping={reading}
        onChange={(next) => update((cur) => {
          // What the selector changed, put over the reading as it now is
          // (the unit may have moved with x in the same click).
          let r = { ...cur };
          for (const k of [...ROLES, "c_invert", "c_map"]) if (next[k] !== reading[k]) r[k] = next[k];
          // A role picked takes its column out of Z and any other role.
          const changed = ROLES.find((k) => next[k] !== reading[k] && next[k]);
          if (changed) r = setRole(r, changed, next[changed], facts, nRows);
          // The second clock's unit follows its column, unless the user typed their own.
          if (next.x2 !== cur.x2 && (!cur.x2_unit || cur.x2_unit === defaultSecondUnit(cur.x2))) {
            r.x2_unit = next.x2 ? defaultSecondUnit(next.x2) : "";
          }
          return withZ(r, cur, facts, nRows);
        })}
        unit={reading.unit}
        onUnitChange={(u) => update((cur) => ({ ...cur, unit: u }))}
        mUnit={reading.m_unit}
        onMUnitChange={(u) => update((cur) => ({ ...cur, m_unit: u }))}
        x2Unit={reading.x2_unit}
        onX2UnitChange={(u) => update((cur) => ({ ...cur, x2_unit: u }))}
        facts={facts}
        rows={[...promoted, ...mainRows, ...first]}
        more={moreRows.filter((r) => !promoted.includes(r) && !first.includes(r))}
        foldRange={!readings}
        lifeRules
        kind={kind}
        words={{
          ...(readings ? { c: "optional, where known" } : {}),
          i: readings ? "which item (unit, pump, tag) each reading belongs to"
            : `${promoted.includes("i") ? "" : "optional: "}which item (unit, pump, tag) each row belongs to`,
          m: readings ? "each reading's value" : "optional: a measured value, for readings",
          e: "optional: each failure's mode (the state entered)",
          s: "optional: the state the unit was in during this row (multi-state data)",
          x2: "optional: a second measure of use, e.g. starts, cycles, landings, shots, km",
        }}
        none={{
          x: "— pick a column —",
          c: readings ? "— none —" : range ? "— none: read from the values —" : reading.e ? "— none: a blank failure mode is still running —" : "— pick a column —",
          i: "— none —", m: "— none —", e: "— none —", s: "— none —", x2: "— none —",
        }}
        issues={issues}
        notes={notes}
        asides={{ c: failedTick ? [failedTick] : [], i: streamTick ? [streamTick] : [], tr: recordEndField ? [recordEndField] : [] }}
      />
      <section className="reading-z" aria-label="Covariates (Z)">
        <div className="reading-z-head cluster items-baseline">
          <span className="xcn-name">Covariates <code className="xcn-letter text-muted">(Z)</code></span>
          <span className="text-muted sm">Every column not used above. A plain life model ignores them; a regression offers them.</span>
        </div>
        {zCols.length + off.length === 0 ? (
          <p className="text-muted sm m-0">Every column has a role.</p>
        ) : (
          <ul className="reading-z-list">
            {zCols.map((c) => (
              <li key={c} className="reading-z-item">
                <Checkbox className="reading-z-pick" checked disabled={disabled} onChange={() => update((cur) => toggleZ(cur, c))}
                          label={c} />
                <TextInput size="compact" className="reading-z-unit" aria-label={`Unit of ${c}`} disabled={disabled}
                           placeholder="unit (optional)" value={reading.z_units?.[c] || ""}
                           onChange={(e) => { const u = e.target.value; update((cur) => ({ ...cur, z_units: { ...(cur.z_units || {}), [c]: u } })); }} />
              </li>
            ))}
            {off.map((c) => (
              <li key={c} className="reading-z-item off">
                <Checkbox className="reading-z-pick" title="Not used: tick to include it as a covariate" checked={false} disabled={disabled}
                          onChange={() => update((cur) => toggleZ(cur, c))} label={c} />
                <span className="text-muted sm">
                  {otherLives(reading).includes(c) ? "another life of each unit: Correlated lives fits the two together"
                    : `not used: ${notUsedReason(c, facts[c], nRows) || "left out"}`}
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className="reading-z-line text-muted sm" role="status">{zLine(reading)}</p>
      </section>
    </div>
  );
}

// Why Save waits, in one line (datasetReading.js).
export { readingWaiting };
