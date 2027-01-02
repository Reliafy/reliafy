// A list of parts pasted from Excel into the quick Spares forecast, in a pane inside the "Parts worked out here" card
// (as a fleet's items are pasted inside theirs): the columns found by their headings, to change where the guess is
// wrong, a look at what was read, the rows that can't be read by number and name with why, then Calculate works the
// stock to hold out for every part at once. The reading is sparesPaste.js; nothing is saved.
import { useEffect, useMemo, useRef, useState } from "react";
import { quickForecast } from "../api.js";
import { leftOutText, mapColumn } from "../fleetItemsImport.js";
import { MTBF_UNITS, PART_COLUMNS, RATE_BASES, eachOf, lacking, readList, readParts, readWords, typedPart } from "../sparesPaste.js";
import { MOST_PARTS, partRow } from "../sparesParts.js";
import { LENGTH_UNITS, levelText } from "../sparesPlan.js";
import { formatCount, formatNumber } from "../format.js";
import Select from "./Select.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import Card from "./ui/Card.jsx";
import { TextArea } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import Fold from "./ui/Fold.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";

const PREVIEW = 5;
const SKIPPED = 8;
const EXAMPLE = "Part\tUnits\tMTBF (h)\tLead time (weeks)\tIn stock\nFan belt\t50\t14000\t3\t2\nDoor roller\t32\t40000\t5\t1";
const runsText = (f) => (f.runPer === "all" ? "all the time" : f.runHours ? `${f.runHours} hours a ${f.runPer}` : `the hours a ${f.runPer} in the form`);

//   like     the form: how its units run, and its service level, go for every part here
//   start    today where the user is (an ISO date)
//   onAdd    the rows worked out (sparesParts.js), all at once
//   onClose  puts the pane away
export default function SparesPaste({ like, start, onAdd, onClose }) {
  const [text, setText] = useState("");
  const [picked, setPicked] = useState({}); // what was changed from the first guess: mapping, mtbfUnit, leadUnit, basis
  const [columns, setColumns] = useState(false); // the columns open to change; a list with one missing opens them itself
  const [busy, setBusy] = useState(null); // {done, of} while they're worked out
  const [failed, setFailed] = useState(null); // {added, rows: [{row, name, why}]} the server wouldn't work out
  const gone = useRef(false); // put away while they were being worked out: nothing is added
  useEffect(() => { gone.current = false; return () => { gone.current = true; }; }, []);
  const list = useMemo(() => readList(text), [text]);
  const mapping = picked.mapping || list.mapping;
  const { mtbfUnit, leadUnit, basis } = { ...list, ...picked };
  const lacks = list.rows.length ? lacking(mapping) : [];
  const read = useMemo(() => (list.rows.length && !lacks.length ? readParts(list, mapping, { mtbfUnit, leadUnit, basis }) : null),
    [list, mapping, mtbfUnit, leadUnit, basis, lacks.length]);
  const pick = (patch) => { setPicked((p) => ({ ...p, ...patch })); setFailed(null); };
  const has = (key) => mapping.includes(key);
  const leftOut = list.rows.length ? leftOutText(list.headers, mapping, []) : null;
  const n = read?.parts.length || 0;
  const skipped = failed?.rows || read?.skipped || [];

  const calculate = async () => {
    if (busy || !n) return;
    setFailed(null);
    setBusy({ done: 0, of: n });
    const got = await eachOf(read.parts, async (part) => {
      const { form, model, body, problem } = typedPart(part, like, start);
      if (problem) throw new Error(problem);
      const out = await quickForecast(body);
      const row = partRow(out, { form, model });
      if (!row) throw new Error(out?.part?.spares?.reason || out?.reason || "no stock to hold could be worked out");
      return row;
    }, { onDone: (done) => setBusy({ done, of: n }) });
    if (gone.current) return;
    setBusy(null);
    const rows = got.filter((x) => x.value).map((x) => x.value);
    if (rows.length) onAdd(rows);
    const bad = read.parts.flatMap((p, i) => (got[i].error ? [{ row: p.row, name: p.name, why: got[i].error }] : []));
    // The rows left out stay on show with why; with none, the list below says it all.
    if (bad.length || read.skipped.length) setFailed({ added: rows.length, rows: [...bad, ...read.skipped].sort((a, b) => a.row - b.row) });
    else onClose();
  };

  return (
    <Card as="section" size="inner" pad="sm" className="fleet-import" aria-label="Paste a list of parts" data-testid="spares-paste">
      <Field className="fleet-import-paste" label="Paste rows from Excel or a CSV: part, units, MTBF or failure rate, lead time and stock on hand; a heading row optional">
        <TextArea rows={6} value={text} spellCheck={false} autoFocus placeholder={EXAMPLE}
                  onChange={(e) => { setText(e.target.value); setPicked({}); setFailed(null); }} />
      </Field>
      <p className="text-muted sm mt-2 mb-0">Each part running {runsText(like)}, at a {levelText(like.spares?.service_level || 0.95)} service level: both as the form has them.</p>
      {list.cut > 0 && (
        <Callout tone="warning">The list here holds {MOST_PARTS} parts, so the first {MOST_PARTS} rows are read and the last {formatCount(list.cut)} are not.</Callout>
      )}
      {list.rows.length > 0 && (
        <div className="fleet-import-map">
          <Fold title="How the columns were read" open={columns || lacks.length > 0} onToggle={setColumns}><div className="alt-map">
            {list.headers.map((h, j) => (
              <div className="alt-map-row" key={`${h}-${j}`}>
                <span className="alt-map-k" title={h}>{h}</span>
                <Select value={mapping[j] || ""} ariaLabel={`Column ${h}`} onChange={(v) => { setColumns(true); pick({ mapping: mapColumn(mapping, j, v, PART_COLUMNS) }); }}
                        options={[{ value: "", label: "Leave out" }, ...PART_COLUMNS.map((t) => ({ value: t.key, label: t.label }))]} />
              </div>
            ))}
          </div></Fold>
          {leftOut && <p className="text-muted sm mt-1 mb-0">{leftOut}</p>}
          <div className="ft-fields mt-3">
            {has("mtbf") && <Field label="MTBF in"><Select value={mtbfUnit} options={MTBF_UNITS} onChange={(v) => pick({ mtbfUnit: v })} /></Field>}
            {has("rate") && !has("mtbf") && <Field label="Failure rate is"><Select value={basis} options={RATE_BASES} onChange={(v) => pick({ basis: v })} /></Field>}
            {has("lead_time") && <Field label="Lead time in"><Select value={leadUnit} options={LENGTH_UNITS} onChange={(v) => pick({ leadUnit: v })} /></Field>}
          </div>
        </div>
      )}
      {lacks.length > 0 && <Callout tone="warning">No column found for {lacks.join(" or for ")}: choose it above, or add it to the list.</Callout>}
      {read && (
        <div className="fleet-import-preview">
          <p className="fleet-import-sum" role="status"><b>{failed ? `${formatCount(failed.added)} added below; ${formatCount(failed.rows.length)} left out` : readWords(read)}</b>{skipped.length > 0 && ":"}</p>
          {skipped.length > 0 && (
            <ul className="fleet-import-skipped">
              {skipped.slice(0, SKIPPED).map((s) => <li key={s.row}>Row {s.row}{s.name ? `, ${s.name}` : ""}: {s.why}</li>)}
              {skipped.length > SKIPPED && <li>and {formatCount(skipped.length - SKIPPED)} more</li>}
            </ul>
          )}
          {n > 0 && !failed && (
            <ScrollCue className="table-scroll">
              <table className="table table-compact">
                <caption className="sr-only">The first parts as they were read</caption>
                <thead><tr><th scope="col">Part</th><th scope="col" className="num">Units</th><th scope="col" className="num">MTBF</th>
                  <th scope="col" className="num">Lead time</th><th scope="col" className="num">In stock</th></tr></thead>
                <tbody>{read.parts.slice(0, PREVIEW).map((p) => (
                  <tr key={p.row}>
                    <td>{p.name}</td><td className="num">{formatCount(p.units)}</td><td className="num">{formatNumber(p.mtbf, { sig: 4 })} {p.mtbfUnit}</td>
                    <td className="num">{formatNumber(p.lead, { sig: 4 })} {p.leadUnit}</td><td className="num">{p.stock == null ? "—" : formatNumber(p.stock)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </ScrollCue>
          )}
          {n > PREVIEW && !failed && <p className="text-muted">and {formatCount(n - PREVIEW)} more.</p>}
        </div>
      )}
      <div className="fleet-import-acts cluster">
        {!failed && <Button onClick={calculate} disabled={!n} aria-busy={!!busy || undefined}>
          {busy ? `Calculating… ${busy.done} of ${busy.of}` : n ? `Calculate ${n === 1 ? "1 part" : `${formatCount(n)} parts`}` : "Calculate"}
        </Button>}
        <Button variant="secondary" onClick={onClose}>{failed ? "Close" : "Cancel"}</Button>
      </div>
    </Card>
  );
}
