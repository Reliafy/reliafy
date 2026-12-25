import { useEffect, useMemo, useState } from "react";
import { getItemReadings, saveItemReadings } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { formatDay } from "../dates.js";
import { formatCount, formatDecimals } from "../format.js";
import { cellKey, pasteBlock, pastedReadings, pasteText, problemsByCell, readOn, typedCells } from "../itemReadings.js";
import { unitWordsOf } from "../lifeUnits.js";
import { workspaceToday } from "../workspaceDate.js";
import { TextInput } from "./ui/Controls.jsx";
import DesignMeters from "./DesignMeters.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Button from "./ui/Button.jsx";
import Field from "./ui/Field.jsx";
import Loading from "./ui/Loading.jsx";
import Reason from "./ui/Reason.jsx";
import Section from "./ui/Section.jsx";

const ROWS = 100; // items drawn at first; a paste reaches them all

// Every built item's meters in one table, on the design's Summary: the items down, their meters across (the
// whole item first, then each part with a counter or a life that counts use). Type or paste what each reads, on
// one day; a box left blank is left as it is. All of them are saved, or, with one to put right, none. Under it,
// the design's own meters (DesignMeters): what each item built from it gets.
//   productId   version (read again when it changes)   onSaved()
export default function ItemReadings({ productId, version = 0, onSaved }) {
  const viewOnly = useViewOnly();
  const [table, setTable] = useState(null);
  const [failed, setFailed] = useState(null);
  const [values, setValues] = useState({});
  const [on, setOn] = useState(workspaceToday());
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState({}); // {cellKey: text}
  const [said, setSaid] = useState(null);
  const [error, setError] = useState(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    let live = true;
    getItemReadings(productId).then((d) => live && setTable(d)).catch((e) => live && setFailed(e.message));
    return () => { live = false; };
  }, [productId, version]);
  const { ready, bad } = useMemo(() => typedCells(table, values), [table, values]);
  if (failed) return <Section title="Readings" id="item-readings"><InlineError>The readings didn&apos;t load: {failed}</InlineError></Section>;
  if (!table) return <Section title="Readings" id="item-readings"><Loading inline as="p" /></Section>;
  const { items, meters } = table;
  const design = <DesignMeters productId={productId} table={table} onChanged={async () => setTable(await getItemReadings(productId))} />;
  if (!items.length || !meters.length) return design;
  const shown = all ? items : items.slice(0, ROWS);
  const type = (next) => {
    setValues((v) => ({ ...v, ...next }));
    setWrong((w) => Object.fromEntries(Object.entries(w).filter(([k]) => !(k in next))));
    setSaid(null);
    setError(null);
  };
  const paste = (atItem, atMeter) => (e) => {
    const block = pasteBlock(e.clipboardData?.getData("text"));
    if (!block) return;
    e.preventDefault();
    const got = pastedReadings(block, { items, meters, atItem, atMeter });
    type(got.values);
    setSaid(pasteText(got) || null);
  };
  const submit = async (e) => {
    e.preventDefault();
    if (!ready.length || bad.size || !on || busy) return;
    setBusy(true);
    setSaid(null);
    setError(null);
    try {
      const out = await saveItemReadings(productId, { on, readings: ready.map(({ position_id, unit, value }) => ({ position_id, unit, value })) });
      if (!out.ok) {
        setWrong(problemsByCell(table, out.problems));
        setError(`Nothing saved yet: ${out.problems.length === 1 ? "1 reading" : `${formatCount(out.problems.length)} readings`} to put right in the table.`);
        return;
      }
      setValues({});
      setWrong({});
      setSaid(out.saved ? `Saved ${formatCount(out.saved)} reading${out.saved === 1 ? "" : "s"} on ${formatDay(on)}.` : "Already recorded: nothing to change.");
      setTable(await getItemReadings(productId));
      onSaved?.();
    } catch (err) {
      setError(saveErrorText(err, { what: "save the readings", offline: navigator.onLine === false }));
    } finally {
      setBusy(false);
    }
  };
  const day = readOn(items); // one day for all of them: said once, so the parts fit across
  const nameOf = (mt) => (mt.whole ? "Whole item" : mt.name);
  return (
    <>
    <Section title="Readings" id="item-readings"
             tip="What each meter reads: the use since it was new. The whole item's meter ages every part with no counter of its own; a part changed since it was built takes its own.">
      <form className="stack gap-3" onSubmit={submit} aria-label="Readings of the built items">
        {!viewOnly && (
          <p className="text-muted sm m-0">Type each meter&apos;s reading, or paste a block from a spreadsheet: it goes by serial when the first column has
            them and by part when the first row has them, else right and down from the box. Boxes left blank stay as they are.</p>
        )}
        {day && <p className="m-0">{viewOnly ? "What each read" : "Under each box, what it read"} on {formatDay(day)}.</p>}
        <div className="maint-scroll item-readings">
          <table className="table">
            <thead>
              <tr><th scope="col">Item</th>
                {meters.map((mt) => (
                  <th key={mt.key} scope="col" className="num">{nameOf(mt)}<span className="th-unit">{unitWordsOf(mt.unit)}</span></th>
                ))}</tr>
            </thead>
            <tbody>
              {shown.map((it, i) => (
                <tr key={it.top_position_id}>
                  <th scope="row">{it.serial || it.name}</th>
                  {meters.map((mt, j) => {
                    const cell = it.cells[mt.key], key = cellKey(it, mt);
                    if (!cell) return <td key={mt.key} className="num text-muted">Not on it</td>;
                    const last = cell.value != null ? day ? formatDecimals(cell.value) : `${formatDecimals(cell.value)} on ${formatDay(cell.on)}` : "No reading yet";
                    const problem = bad.has(key) ? "Type a number, 0 or more." : wrong[key];
                    return (
                      <td key={mt.key} className="num">
                        {!cell.fed && !viewOnly && (
                          <TextInput size="compact" className="cell-input" type="text" inputMode="decimal" value={values[key] ?? ""} disabled={busy}
                                     aria-label={`${it.serial || it.name}, ${nameOf(mt)}, ${unitWordsOf(mt.unit)}`} aria-invalid={problem ? true : undefined}
                                     onChange={(e) => type({ [key]: e.target.value })} onPaste={paste(i, j)} />
                        )}
                        <span className={problem ? "field-error td-sub" : "text-muted sm td-sub"}>{problem || (cell.fed ? `${last}, by its feed` : last)}</span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {items.length > shown.length && (
          <button type="button" className="link" onClick={() => setAll(true)}>Show all {formatCount(items.length)} items</button>
        )}
        {table.left_out > 0 && (
          <p className="text-muted sm m-0">{formatCount(table.left_out)} more meters aren&apos;t shown: parts with a life and no counter on any item yet. They&apos;re on
            the Built items sheet of the tree&apos;s Excel export.</p>
        )}
        {!viewOnly && (
          <Field label="Read on">
            <DateInput value={on} max={table.today} onChange={(e) => setOn(e.target.value)} disabled={busy} />
          </Field>
        )}
        {error && <InlineError>{error}</InlineError>}
        {said && <p className="m-0" role="status">{said}</p>}
        {!viewOnly && (
          <div className="cluster">
            <Button type="submit" variant="primary" size="sm" disabled={!ready.length || bad.size > 0 || !on || busy}>
              {busy ? "Saving…" : ready.length > 1 ? `Save ${formatCount(ready.length)} readings` : "Save readings"}</Button>
            {!busy && !ready.length && !bad.size && <Reason>Type or paste a reading to save.</Reason>}
          </div>
        )}
      </form>
    </Section>
    {design}
    </>
  );
}
