// When each item reaches the threshold (a degradation model's Data tab): soonest first, with the rate its line
// moves at and, for a time of the reader's own (the next shutdown), the chance it has got there by then. Where
// every item's time counts from one day, the times are dates too (degradationDates.js).
import { useEffect, useState } from "react";
import { degradationReachedBy, setDegradationTimeZero } from "../api.js";
import { csvFileName } from "../csv.js";
import { formatDate } from "../dates.js";
import { dateText, datable, keepBy, keptBy, timeAt } from "../degradationDates.js";
import { chanceText, crossingCsvRows, crossingRows, rateUnit } from "../degradationFrame.js";
import { formatCount, formatNumber, formatWithUnit } from "../format.js";
import CsvButton from "./CsvButton.jsx";
import { ScrollCard } from "./model/ModelLayouts.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { unitInText } from "./unitText.js";

// What a crossing time is (CMA-J01): a point on the item's own fitted line, from every reading of it in the
// dataset. A tracked item's remaining life (Condition monitoring) is a different figure: from the readings
// registered there, starting from the spread of the model's paths, with a range. Said here so the two don't
// read as two answers to one question.
const BEST = "Starts from the spread of all the items' paths and moves to the item's own readings, as Condition monitoring does for a tracked item.";
const OWN = "Where the item's fitted line alone reaches the threshold: the life model is fitted to these.";
const NO_RANGE = "Two readings an item leave no scatter to work a range from, so each item has only the point where its own line reaches the threshold.";

// The day the items' times count from (kept with the model: ``timeZero``) and the time asked about (kept in this
// browser). { start, by, time, when, error, setStart, setBy }: ``by`` as typed (a day where there's a start, else
// a number), ``time`` in the model's unit, ``when`` its words. ``setStart`` is null for a model the reader can't
// change, or whose unit isn't calendar time; both are null where there's no saved model (a shared page, a report).
export function useCrossingDates({ modelId, unit, timeZero, readOnly }) {
  const [start, setStart] = useState(timeZero || "");
  const [typed, setTyped] = useState(() => (modelId ? keptBy(modelId) : {}));
  const [error, setError] = useState(null);
  const from = datable(unit) ? start : "";
  const by = (from ? typed.day : typed.time) || "";
  const time = by === "" ? null : from ? timeAt(by, from, unit) : Number(by);
  const ok = time != null && Number.isFinite(time) && time > 0;
  return {
    start: from, by, time: ok ? time : null, error,
    when: !ok ? "" : from ? formatDate(by) : formatWithUnit(time, unit ? unitInText(unit) : ""),
    setBy: modelId ? (value) => {
      const next = { ...typed, [from ? "day" : "time"]: value };
      setTyped(next);
      keepBy(modelId, next);
    } : null,
    setStart: modelId && !readOnly && datable(unit) ? (day) => {
      setStart(day);
      setError(null);
      setDegradationTimeZero(modelId, day).catch((e) => setError(`The day wasn't saved: ${e.message}`));
    } : null,
  };
}

// Each item's chance of having got there by ``time``: { by, chances: {id: chance}, any, error }, asked for once
// the typing stops.
export function useReachedBy(modelId, time) {
  const [out, setOut] = useState(null);
  useEffect(() => {
    if (!modelId || time == null) { setOut(null); return undefined; }
    let live = true;
    const timer = setTimeout(() => {
      degradationReachedBy(modelId, time)
        .then((r) => live && setOut({ by: time, any: r.any, chances: Object.fromEntries(r.items.map((x) => [x.id, x.chance])) }))
        .catch((e) => live && setOut({ by: time, chances: {}, any: null, error: e.message }));
    }, 400);
    return () => { live = false; clearTimeout(timer); };
  }, [modelId, time]);
  return out;
}

export default function DegradationCrossings({ r, name, dates, reached }) {
  const rows = crossingRows(r);
  const ranged = rows.some((x) => x.time != null);
  const unit = r.unit ? unitInText(r.unit) : "";
  const { start, time: by, when, setBy, setStart } = dates;
  const asks = ranged && !!setBy;
  const chances = asks && by != null ? (reached?.by === by ? reached.chances : {}) : null;
  const before = (x) => by != null && x.lower != null && x.lower <= by;
  const due = rows.filter(before).length;
  const number = (v, opts) => (v == null ? "—" : formatNumber(v, opts));
  const dated = (v, opts) => (
    <>{number(v, opts)}{v != null && start && <div className="text-muted xs">{dateText(v, start, r.unit)}</div>}</>
  );
  const rate = rateUnit(r);
  return (
    <ScrollCard className="deg-crossings" title={unit ? `When each item reaches the threshold, in ${unit}` : "When each item reaches the threshold"}
                sub={ranged ? "Soonest first." : NO_RANGE}
                actions={rows.length > 0 && (
                  <CsvButton rows={() => crossingCsvRows(r, { start, chances, when })}
                             filename={csvFileName(name || "Degradation model", "items")} what="the items' times" />
                )}>
      {(setStart || asks) && (
        <div className="mf-pad stack gap-2">
          <div className="cluster gap-3 items-end">
            {asks && (start ? (
              <Field size="compact" label="Reached by">
                <TextInput type="date" value={dates.by} onChange={(e) => setBy(e.target.value)} />
              </Field>
            ) : (
              <Field size="compact" label="Reached by">
                <QuantityInput min="0" chars={7} value={dates.by} suffix={unit || null} onChange={setBy} />
              </Field>
            ))}
            {setStart && (
              <Field size="compact" label="Time 0 is" optional>
                <TextInput type="date" value={start} onChange={(e) => setStart(e.target.value)} />
              </Field>
            )}
          </div>
          <p className="text-muted sm m-0">
            {start ? `The dates count every item's time from ${formatDate(start)}.` : setStart
              ? "Where every item's time counts from the same day, give it to see the times as dates."
              : "The chance each item has reached the threshold by a time of your own: the next shutdown, say."}
          </p>
          {dates.error && <InlineError className="m-0">{dates.error}</InlineError>}
          {reached?.error && by != null && <InlineError className="m-0">{reached.error}</InlineError>}
          {chances && !reached?.error && (
            <p className="m-0" role="status">
              {reached?.by !== by ? <span className="text-muted">Calculating…</span> : (
                <>By {when}: chance at least one has reached it <b>{chanceText(reached.any)}</b>
                  {" "}· 90% lower bound before then (shaded) <b>{formatCount(due)} of {formatCount(rows.length)} items</b></>
              )}
            </p>
          )}
        </div>
      )}
      <table className="table table-compact">
        <thead><tr><th>Item</th>
          {ranged && <><th className="mf-num">Best estimate <ColumnTip about="Best estimate">{BEST}</ColumnTip></th><th className="mf-num">At least (90%)</th></>}
          {chances && <th className="mf-num">Chance by {when}</th>}
          <th className="mf-num">Its own line <ColumnTip about="Its own line">{OWN}</ColumnTip></th>
          <th className="mf-num">Rate{rate ? ` (${rate})` : ""} <ColumnTip about="Rate">How fast the item's own fitted line moves at its last reading</ColumnTip></th>
          <th className="mf-num">Last read at</th><th className="mf-num">Readings</th></tr></thead>
        <tbody>
          {rows.map((x) => (
            <tr key={x.id} className={before(x) ? "is-highlighted" : undefined}>
              <td className="deg-item">{x.id}</td>
              {ranged && (
                <>
                  <td className="mf-num">{dated(x.time, { sig: 4 })}</td>
                  <td className="mf-num">{dated(x.lower, { sig: 4, round: "down" })}</td>
                </>
              )}
              {chances && <td className="mf-num">{chanceText(chances[x.id])}</td>}
              <td className="mf-num">{x.own == null ? "never reaches it" : dated(x.own, { sig: 4 })}</td>
              <td className="mf-num">{number(x.rate, { sig: 3 })}</td>
              <td className="mf-num">{number(x.last, { sig: 4 })}</td>
              <td className="mf-num">{x.readings ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollCard>
  );
}
