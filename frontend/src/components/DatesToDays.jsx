import { useEffect, useMemo, useState } from "react";
import { addDays, inBefore, repeatedItem } from "../datesToDays.js";
import { formatDate } from "../dates.js";
import { parseDayText } from "../dateFields.js";
import { formatCount } from "../format.js";
import { workspaceToday } from "../workspaceDate.js";
import Button from "./ui/Button.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import { looksLikeYear } from "../datasetGuess.js";
import { Select } from "./ui/Controls.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { InlineError } from "./ui/Callout.jsx";

const FROM_COLUMN = "col:";

// New dataset, a file with dates and no lengths of time: works out the days between them and
// adds them as a column (datesToDays.js), rather than sending the person back to the spreadsheet.
//   text, noHeader   the file or paste as CSV
//   dates            its columns of dates (dateColumns)
//                    (calendar years are dates too: the ages are then counted in years)
//   readings         the rows are readings taken on units, not failures: no "failure before", no end of record
//   picked           the date column picked as the time, to start from; items: the columns that may name the unit
//   events           the data is for a repairable fit: its failures along one time line, from a start date
//   onAdd(out, how)  the file with the days ({ text, column, status, ... }) and how: { item } for the reading
//   onReady(add)     the same as the button, once nothing more is asked (else null), so the form's own button can
//                    add the days and go on; it returns what couldn't be worked out, or null
export default function DatesToDays({ text, noHeader = false, dates, picked = "", items = [], readings = false, events = false, disabled = false, onAdd, onReady = null }) {
  const [date, setDate] = useState(picked || dates[dates.length - 1].name);
  const shown = dates.some((d) => d.name === date) ? date : dates[dates.length - 1].name;
  const years = !!dates.find((d) => d.name === shown).years;
  // A year counted from a day, or a day from a year, is no age: only columns of the same kind.
  const others = dates.filter((d) => d.name !== shown && !!d.years === years);
  const item = useMemo(() => items.map((c) => repeatedItem(text, c, noHeader)).find(Boolean) || null, [text, noHeader, items]);
  // Counted from, to start with: the other date on the row; with one date and the same item down the file (one
  // machine's failures), the failure before it, which the file says; else a start date, which has to be typed.
  const [from, setFrom] = useState("");
  const source = from && (!from.startsWith(FROM_COLUMN) || others.some((d) => FROM_COLUMN + d.name === from)) ? from
    : others.length ? FROM_COLUMN + others[0].name : item && !readings && !events ? "previous" : "start";
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [record, setRecord] = useState("");
  const [until, setUntil] = useState(() => workspaceToday());
  const today = years ? workspaceToday().slice(0, 4) : workspaceToday();
  const upTo = years ? until.slice(0, 4) : until;
  const [monthFirst, setMonthFirst] = useState(false);
  const [problem, setProblem] = useState(null);
  const col = dates.find((d) => d.name === shown);
  const kind = source.startsWith(FROM_COLUMN) ? "column" : source;
  const fromCol = kind === "column" ? dates.find((d) => FROM_COLUMN + d.name === source) : null;
  const either = [col, fromCol].some((d) => d?.order === null);
  const order = col.order || fromCol?.order || (monthFirst ? "mdy" : "dmy");
  // Units already in service before the first one came out: others may have come and gone before the file starts.
  const before = useMemo(() => (kind === "column" && !years && !readings && fromCol
    ? inBefore(text, { date: shown, column: fromCol.name, order, noHeader }) : null), [text, noHeader, kind, years, readings, shown, fromCol, order]);
  const set = (fn) => (v) => { setProblem(null); fn(v); };
  const add = () => {
    const out = addDays(text, {
      date: shown, order, noHeader, years,
      from: kind === "column" ? { kind, column: fromCol.name } : kind === "start" ? { kind, day: start } : { kind, item: item?.column || "" },
      end: kind === "start" && !readings ? end : "",
      until: kind === "column" && col.blanks > 0 && !readings ? upTo : "", record: before?.n ? record : "",
    });
    if (out.problem) setProblem(out.problem);
    else onAdd(out, { item: item?.column || "", kind, years });
    return out.problem || null;
  };
  const started = years ? looksLikeYear(start) : !!parseDayText(start);
  const waiting = kind === "start" && !started;
  // Dates that read both ways are the reader's to settle, so those are added with the button here.
  useEffect(() => { onReady?.(waiting || either ? null : add); }); // every render: ``add`` reads what's typed now
  useEffect(() => () => onReady?.(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  const say = years ? String : formatDate;
  // A day is picked from the calendar; a year is typed.
  const when = (value, fn) => (years
    ? <QuantityInput chars={5} min="1900" max="2100" step="1" value={value} disabled={disabled} onChange={set(fn)} />
    : <DateInput value={value} disabled={disabled} onChange={(e) => set(fn)(e.target.value)} />);
  const which = item ? (item.one ? item.one : `each ${item.column}`) : "it";
  return (
    <Card as="section" size="inner" pad="sm" className="stack gap-3" aria-labelledby="d2d-title">
      <CardHeader id="d2d-title" level={3} title={years ? "Get the ages from the years" : "Get the days from the dates"}
                  subtitle={years ? "A model is built on how long something ran, and this file gives calendar years. The ages are added as a column; your own columns stay as they are."
                    : "A model is built on how long something ran, and this file gives dates. The days are added as a column; your own columns stay as they are."} />
      <div className="cluster items-start gap-3">
        <Field label={years ? "Years up to" : "Days up to"}>
          <Select value={shown} disabled={disabled} onChange={(e) => set(setDate)(e.target.value)}>
            {dates.map((d) => <option key={d.name} value={d.name}>{d.name}</option>)}
          </Select>
        </Field>
        <Field label="Counted from" help={fromCol?.atFirst?.n > 1 ? `Rows with ${fromCol.name} ${fromCol.first}, its first year: ${formatCount(fromCol.atFirst.n)} of ${formatCount(fromCol.atFirst.of)}.` : undefined}>
          <Select value={source} disabled={disabled} onChange={(e) => set(setFrom)(e.target.value)}>
            {others.map((d) => <option key={d.name} value={FROM_COLUMN + d.name}>{d.name}, on the same row</option>)}
            <option value="start">{years ? "One start year" : "One start date"}</option>
            {!readings && <option value="previous">{item ? `The failure before it, for the same ${item.column}` : "The failure before it"}</option>}
          </Select>
        </Field>
        {kind === "start" && (
          <Field label={years ? "Start year" : "Start date"} help={`When ${readings ? "they all" : which} went into service${readings ? "" : ", or the record starts"}. The first ${years ? "year" : "date"} in the file is ${say(col.first)}.`}>
            {when(start, setStart)}
          </Field>
        )}
        {kind === "start" && !readings && (
          <Field label={years ? "Last year of the record" : "Last day of the record"} optional help={`If it ran on after the last failure (${say(col.last)}): the ${years ? "year" : "day"} you stopped counting.`}>
            {when(end, setEnd)}
          </Field>
        )}
        {kind === "column" && col.blanks > 0 && !readings && (
          <Field label={years ? "Still running in" : "Still running on"} help={`${col.blanks === 1 ? "1 row has" : `${col.blanks} rows have`} no ${col.name}: read as still running ${years ? "in this year" : "on this day"}.`}>
            {when(upTo, setUntil)}
          </Field>
        )}
        {before?.n > 0 && (
          <Field label="First day of the record" optional help={`If units that came out before then aren't in the file. Each unit's age that day goes in “Observed from” (late entry).`}>
            {when(record, setRecord)}
          </Field>
        )}
      </div>
      <p className="text-muted sm m-0">
        {readings ? "Each reading's age: how long the item had been in service when it was taken."
          : kind === "column" ? "For units that run once: each row is one unit's life (a non-repairable model)."
          : kind === "start" ? "For something repaired and put back to work: its failures along one time line (a repairable model)."
          : `Each gap between failures is read as a life of its own, as if every repair left it as new (a non-repairable model). ${item && !item.one ? `The first failure of each ${item.column}` : "The first failure"} has nothing before it, so it's left out.`}
      </p>
      {before?.n > 0 && (
        <p className="text-muted sm m-0" role="note" data-testid="d2d-in-before">
          Went in before the first {shown} on file ({say(before.first)}): {formatCount(before.n)} of {formatCount(before.of)}.
        </p>
      )}
      {/* A planned day read as if it had come: the row would count time that hasn't run. */}
      {String(col.last) > today && (
        <p className="text-muted sm m-0" role="note" data-testid="d2d-after-today">
          The last {col.name} is {say(col.last)}, after {years ? "this year" : "today"}: a row ending on it counts {years ? "years" : "days"} that haven&apos;t run yet.
        </p>
      )}
      {either && (
        <p className="text-muted sm m-0">
          Dates are read {monthFirst ? "month first" : "day first"}: 03/04/2026 is {monthFirst ? "4 Mar" : "3 Apr"} 2026.{" "}
          <Button variant="link" size="sm" disabled={disabled} onClick={() => set(setMonthFirst)(!monthFirst)}>
            {monthFirst ? "Read them day first" : "Read them month first"}
          </Button>
        </p>
      )}
      {problem && <InlineError>{problem}</InlineError>}
      <div>
        <Button variant="secondary" onClick={add} disabled={disabled || waiting}
                reason={kind === "start" && !start ? `Give the start ${years ? "year" : "date"}` : null}>
          Add the {years ? "ages" : "days"}
        </Button>
      </div>
    </Card>
  );
}
