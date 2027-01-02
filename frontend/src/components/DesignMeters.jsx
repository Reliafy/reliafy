import { useState } from "react";
import { addDesignMeter, removeDesignMeter } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { formatCount } from "../format.js";
import { COUNTER_UNITS, unitChoices, unitWordsOf } from "../lifeUnits.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { RowMore } from "./LibRows.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import Select from "./Select.jsx";
import Button from "./ui/Button.jsx";
import { InlineError } from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Field from "./ui/Field.jsx";
import Section from "./ui/Section.jsx";

// The meters on a product's design, on its Summary: the counters each item built from it gets (an hour meter on
// the whole truck, one on the engine), so nobody adds them item by item. The items built already keep the
// counters they have; the Readings table over this gives them the same meters to fill in.
//   productId   table (GET …/readings: design_meters, parts, items)   onChanged(design_meters)
export default function DesignMeters({ productId, table, onChanged }) {
  const viewOnly = useViewOnly();
  const { design_meters: meters, parts, items } = table;
  const top = parts[0]?.id;
  const [adding, setAdding] = useState(false);
  const [at, setAt] = useState(top);
  const lifeUnit = (id) => parts.find((p) => p.id === id)?.unit || (id === top && parts.find((p) => p.unit)?.unit) || "hours";
  const [picked, setPicked] = useState(null);
  const unit = picked || lifeUnit(at);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const confirm = useConfirm();
  const change = async (call, what) => {
    setBusy(true);
    setError(null);
    try {
      onChanged((await call()).design_meters);
      return true;
    } catch (e) {
      setError(saveErrorText(e, { what, offline: navigator.onLine === false }));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const add = async (e) => {
    e.preventDefault();
    if (await change(() => addDesignMeter(productId, { position_id: at, unit }), "add the meter")) { setAdding(false); setPicked(null); setAt(top); }
  };
  const remove = async (x) => {
    const ok = await confirm({ title: `Remove the ${unitWordsOf(x.unit)} meter from the design?`, confirmLabel: "Remove",
      body: `Items built from now on won't get it.${items.length ? " The items built already keep their counters and readings." : ""}` });
    if (ok) await change(() => removeDesignMeter(productId, x.id), "remove the meter");
  };
  return (
    <Section title="Meters" count={meters.length || null} id="design-meters"
             action={adding || viewOnly ? null : { label: "Add a meter…", onClick: () => setAdding(true) }}
             tip="Each item built from this design gets these counters, read by hand. A design itself isn't run, so it has no readings.">
      {meters.length > 0 ? (
        <div className="maint-scroll">
          <table className="table table-compact">
            <thead><tr><th scope="col">On</th><th scope="col">Counts</th><th scope="col">Name on the item</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {meters.map((x) => (
                <tr key={x.id}>
                  <td>{x.whole ? "Whole item" : x.position}</td><td>{unitWordsOf(x.unit)}</td><td>{x.name}</td>
                  <td className="num"><RowMore name={`${x.name} on ${x.whole ? "the whole item" : x.position}`} deleteLabel="Remove…" onDelete={viewOnly ? null : () => !busy && remove(x)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : !adding && (
        <EmptyState inline>No meters yet. Add one, such as an hour meter on the whole item, and each item built from this design gets it. A
          part whose life counts use needs none: once an item is built, its box is under Readings here.</EmptyState>
      )}
      {adding && (
        <form className="stack gap-3" onSubmit={add} aria-label="Add a meter to the design">
          <Field label="On" help="The whole item's meter ages every part with no counter of its own.">
            <Select value={at} onChange={(v) => { setAt(v); setPicked(null); }} disabled={busy}
                    options={parts.map((p) => ({ value: p.id, label: p.id === top ? "Whole item" : p.path }))} />
          </Field>
          <Field label="Counts"><Select value={unit} onChange={setPicked} options={unitChoices(COUNTER_UNITS)} disabled={busy} /></Field>
          <div className="cluster">
            <Button type="button" variant="secondary" size="sm" onClick={() => { setAdding(false); setError(null); }} disabled={busy}>Cancel</Button>
            <Button type="submit" variant="primary" size="sm" disabled={busy}>{busy ? "Adding…" : "Add meter"}</Button>
          </div>
        </form>
      )}
      {error && <InlineError>{error}</InlineError>}
      {items.length > 0 && meters.length > 0 && (
        <p className="text-muted sm m-0">The {formatCount(items.length)} built already {items.length === 1 ? "takes" : "take"} a counter the first time a reading is typed for it below.</p>
      )}
    </Section>
  );
}
