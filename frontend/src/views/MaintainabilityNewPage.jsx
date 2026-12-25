import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import ToolPage, { RunButton } from "../components/ToolPage.jsx";
import { LastPlaceNote, NewCapNotice, usePlaces } from "../components/StorageCap.jsx";
import { capReason } from "../plan.js";
import Button from "../components/ui/Button.jsx";
import Card from "../components/ui/Card.jsx";
import Field from "../components/ui/Field.jsx";
import InputGroup, { Addon } from "../components/ui/InputGroup.jsx";
import { Checkbox, TextArea, TextInput } from "../components/ui/Controls.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import Select from "../components/Select.jsx";
import MaintainabilityResult from "../components/MaintainabilityResult.jsx";
import { PlusIcon } from "../components/LibRows.jsx";
import { useAppConfig } from "../ConfigProvider.jsx";
import {
  analyseMaintainability, getProductMaintainabilityLines, listProducts, saveMaintainabilityPrediction,
} from "../api.js";
import { formatNumber } from "../format.js";
import {
  ELEMENTS, MAINTAINABILITY_GUIDE, MAINTAINABILITY_PATH, RATE_UNITS, UNITS, emptyForm, emptyLine, formProblem,
  fromInputs, hasElements, isBlank, leftOutText, lineColumns, lineMttr, mttrIsSum, linesFromProduct, parsePartsList, rateUnitText, startLevel, toInputs,
} from "../maintainability.js";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { leaveConfirm } from "../confirm.js";
import { useTypedLeaveGuard } from "../useLeaveGuard.js";
import "./Maintainability.css";
import Callout from "../components/ui/Callout.jsx";
import Reason from "../components/ui/Reason.jsx";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import ColumnTip from "../components/ui/ColumnTip.jsx";

const HELP = { guide: MAINTAINABILITY_GUIDE };
// "6 lines": the product's still listed, so removing one is counted.
const linesText = (n) => `${n} line${n === 1 ? "" : "s"}`;

// Modelling › Maintainability prediction › New: a parts list (a product's,
// pasted, or typed), each line's repair time by element and its failure
// rate, then Compute (nothing saved) and Save.
export default function MaintainabilityNewPage() {
  const { maintenance } = useAppConfig();
  const { state } = useLocation();
  const [form, setForm] = useState(() => (state?.inputs ? fromInputs(state.inputs) : emptyForm()));
  const [result, setResult] = useState(null);
  const [ranWith, setRanWith] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [paste, setPaste] = useState(null); // the pasted text while the dialog is open
  const [products, setProducts] = useState(null);
  const [productNote, setProductNote] = useState(null);
  const [levels, setLevels] = useState(null); // the product's indenture levels, and the one its lines stop at
  const [saving, setSaving] = useState(null); // { name } while the save dialog is open
  const [savedId, setSavedId] = useState(null);
  const room = usePlaces("maintainability_predictions", savedId); // the Free plan's places
  const confirm = useConfirm();
  const typed = useTypedLeaveGuard(".mp-new", () => confirm(leaveConfirm("prediction"))); // lines typed and not saved
  // The five element columns show only when asked for (or when a line has
  // them): the common case is one repair time per line, in a short table.
  const [split, setSplit] = useState(() => (state?.inputs?.lines || []).some((l) => l.elements && Object.keys(l.elements).length));

  useEffect(() => {
    if (!maintenance) return;
    listProducts().then((d) => setProducts(d.products || [])).catch(() => setProducts([]));
  }, [maintenance]);
  const anyElements = form.lines.some(hasElements);
  useEffect(() => {
    if (anyElements) setSplit(true);
  }, [anyElements]);

  const problem = useMemo(() => formProblem(form), [form]);
  const leftOut = useMemo(() => leftOutText(form), [form]);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const setLine = (i, patch) => setForm((f) => {
    const lines = f.lines.map((l, k) => (k === i ? { ...l, ...patch } : l));
    // Always a blank row at the end to type into.
    if (i === lines.length - 1 && !isBlank(lines[i])) lines.push(emptyLine());
    return { ...f, lines };
  });
  const setElement = (i, key, value) => setForm((f) => {
    const lines = f.lines.map((l, k) => (k === i ? { ...l, elements: { ...l.elements, [key]: value } } : l));
    if (i === lines.length - 1 && !isBlank(lines[i])) lines.push(emptyLine());
    return { ...f, lines };
  });
  const removeLine = (i) => setForm((f) => {
    const lines = f.lines.filter((_, k) => k !== i);
    return { ...f, lines: lines.length ? lines : [emptyLine()] };
  });
  const replaceLines = (lines) => setForm((f) => ({ ...f, lines: [...lines, emptyLine()] }));

  // level: which of its parts are the lines, an indenture level ("LRU") or "" for the lowest.
  // Picked for the first time (null): the units changed on site (LRUs), when its parts list has that level.
  const pickProduct = async (id, level = null) => {
    const product = (products || []).find((p) => p.id === id) || null;
    setProductNote(null);
    setLevels(null);
    if (!product) {
      set({ product: null, rated: null });
      return;
    }
    try {
      let data = await getProductMaintainabilityLines(id, level || "");
      const at = level ?? startLevel(data.levels);
      if (level === null && at) data = await getProductMaintainabilityLines(id, at);
      // At another level, a part listed before keeps what was typed for it.
      const typedFor = new Map((id === form.product?.id ? form.lines : []).filter((l) => l.ref).map((l) => [l.ref, l]));
      const lines = linesFromProduct(data).map((l) => typedFor.get(l.ref) || l);
      if (data.levels?.length > 1 || at) setLevels({ options: data.levels, value: at });
      set({ product: { id: product.id, name: product.name }, rated: new Set(Object.keys(data.rates?.by_ref || {})), lines: [...lines, emptyLine()] });
      const refs = new Set(lines.map((l) => l.ref));
      if (data.note) setProductNote({ text: data.note });
      else if (data.rates?.source === "reliability_prediction") {
        setProductNote({ refs, text: ` from ${product.name}'s parts list; the parts count “${data.rates.prediction?.name}” has a failure rate for ${data.rates.matched} of them, matched by part number. Leave a line's rate blank to take it from the parts count, or type your own.` });
      } else setProductNote({ refs, text: ` from ${product.name}'s parts list. Type each line's repair times; add failure rates to weight them.` });
    } catch (e) {
      setError(e.message);
    }
  };

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const inputs = toInputs(form);
      setResult(await analyseMaintainability(inputs));
      setRanWith(inputs);
      setSavedId(null);
    } catch (e) {
      setError(e.message);
      setResult(null);
    } finally {
      setBusy(false);
    }
  };

  // A refusal, the Free plan's limit with its upgrade link included, shows in the dialog.
  const onSave = async () => {
    const doc = await saveMaintainabilityPrediction(saving.name.trim(), ranWith);
    setSavedId(doc.id);
    typed.current = false;
    setSaving(null);
  };

  const defaultName = form.product?.name ? `${form.product.name} — maintainability` : (state?.name || "Maintainability prediction");
  const unitWord = form.unit === "hours" ? "h" : "min";
  // The header and every row take their columns from one list (lineColumns), so with the
  // split on each step has a box on every line, a line with none typed yet included.
  const showSplit = split || anyElements;
  const columns = lineColumns(showSplit);
  const element = (c) => ELEMENTS.find((e) => `element:${e.key}` === c);
  // Plain functions, not components: a component made in render would remount its inputs
  // (and lose focus) on every keystroke.
  const head = (col) => {
    const e = element(col);
    if (e) return <th className="mp-el">{e.short} ({unitWord}) <ColumnTip about={e.short}>{`${e.label}: ${e.help}`}</ColumnTip></th>;
    if (col === "ref") return <th>Ref</th>;
    if (col === "name") return <th>Name</th>;
    if (col === "assembly") return <th>Assembly</th>;
    if (col === "quantity") return <th className="mp-el">Qty</th>;
    if (col === "failure_rate") return <th className="mp-el">Failure rate<span className="th-unit">{rateUnitText(form.failure_rate_unit)}</span></th>;
    if (col === "mttr") return <th className="mp-el">MTTR ({unitWord}) <ColumnTip about="MTTR">{showSplit ? "The line's mean repair time: the sum of its elements, or typed when they're blank" : "The line's mean time to repair"}</ColumnTip></th>;
    if (col === "maximum") return <th className="mp-el">Most done by ({unitWord}) <ColumnTip about="Most done by">Optional: the time most (95%) of this line's repairs are done by. It gives the spread, which M_max needs.</ColumnTip></th>;
    return <th><span className="sr-only">Remove</span></th>;
  };
  const cell = (col, l, i) => {
    const e = element(col);
    if (e) {
      return (
        <td className="mp-cell">
          <TextInput size="compact" inputMode="decimal" aria-label={`Line ${i + 1} ${e.label.toLowerCase()}`} value={l.elements[e.key]}
            onChange={(ev) => setElement(i, e.key, ev.target.value)} />
        </td>
      );
    }
    if (col === "ref") return <td className="mp-ref"><TextInput size="compact" aria-label={`Line ${i + 1} ref`} value={l.ref} onChange={(ev) => setLine(i, { ref: ev.target.value })} placeholder="Part no." /></td>;
    if (col === "name") return <td className="mp-text"><TextInput size="compact" aria-label={`Line ${i + 1} name`} value={l.name} onChange={(ev) => setLine(i, { name: ev.target.value })} placeholder="What can fail" /></td>;
    if (col === "assembly") return <td className="mp-text"><TextInput size="compact" aria-label={`Line ${i + 1} assembly`} value={l.assembly} onChange={(ev) => setLine(i, { assembly: ev.target.value })} placeholder="Propulsion › Arm 1" /></td>;
    if (col === "quantity") return <td className="mp-cell mp-qty"><TextInput size="compact" inputMode="decimal" aria-label={`Line ${i + 1} quantity`} value={l.quantity} onChange={(ev) => setLine(i, { quantity: ev.target.value })} /></td>;
    if (col === "failure_rate") return <td className="mp-cell"><TextInput size="compact" inputMode="decimal" aria-label={`Line ${i + 1} failure rate`} value={l.failure_rate} onChange={(ev) => setLine(i, { failure_rate: ev.target.value })} placeholder="optional" /></td>;
    if (col === "mttr") {
      const t = lineMttr(l);
      return (
        <td className="mp-cell">
          {mttrIsSum(l)
            ? <span className="mp-sum" title="The sum of the elements">{t != null && !Number.isNaN(t) ? formatNumber(t, { sig: 4 }) : "—"}</span>
            : <TextInput size="compact" inputMode="decimal" aria-label={`Line ${i + 1} MTTR`} value={l.mttr} onChange={(ev) => setLine(i, { mttr: ev.target.value })} />}
        </td>
      );
    }
    if (col === "maximum") return <td className="mp-cell"><TextInput size="compact" inputMode="decimal" aria-label={`Line ${i + 1} most done by`} value={l.maximum} onChange={(ev) => setLine(i, { maximum: ev.target.value })} placeholder="optional" /></td>;
    return (
      <td>
        {!isBlank(l) && (
          <button type="button" className="ghost sm" aria-label={`Remove line ${i + 1}`} title="Remove" onClick={() => removeLine(i)}>×</button>
        )}
      </td>
    );
  };
  const productOptions = [{ value: "", label: "Start from a product…" },
    ...(products || []).map((p) => ({ value: p.id, label: p.name, hint: p.part?.part_number || "" }))];

  return (
    <ToolPage
      section="maintainability"
      className="mp-new"
      title="New maintainability prediction"
      purpose="List what can fail and how long each repair takes; Reliafy works out the mean repair time, the time most repairs are done by, availability and what drives them."
      help={HELP}
    >
      <NewCapNotice kind="maintainability_predictions" can="work one out here" hit={room.hit} />

      <Card>
        <div className="mp-start cluster gap-3">
          {maintenance && products && products.length > 0 && (
            <Select ariaLabel="Start from a product" value={form.product?.id || ""} onChange={(id) => pickProduct(id)} options={productOptions} />
          )}
          {levels && (
            <Select ariaLabel="Which parts are the lines" value={levels.value} onChange={(v) => pickProduct(form.product.id, v)}
                    options={[{ value: "", label: "Lowest-level parts" }, ...levels.options.map((l) => ({ value: l, label: `Parts at ${l} level` }))]} />
          )}
          <button type="button" className="secondary" onClick={() => setPaste("")}>Paste a parts list</button>
          {!form.lines.some((l) => !isBlank(l)) && <span className="text-muted">…or type the lines below.</span>}
          {form.product && <span className="text-muted">Product: <Link to={`/products/${encodeURIComponent(form.product.id)}`}>{form.product.name}</Link></span>}
        </div>
        {productNote && <p className="text-muted">{productNote.refs ? linesText(form.lines.filter((l) => l.ref && productNote.refs.has(l.ref)).length) : ""}{productNote.text}</p>}

        <div className="mp-settings">
          <Field label="Repair times in" help="Every time below, and the results.">
            <Select ariaLabel="Repair times in" value={form.unit} onChange={(v) => set({ unit: v })} options={UNITS} />
          </Field>
          <Field label="Failure rates in" help="How often each line fails: its weight. Leave the column blank for equal weights.">
            <Select ariaLabel="Failure rate unit" value={form.failure_rate_unit} onChange={(v) => set({ failure_rate_unit: v })} options={RATE_UNITS} />
          </Field>
          <Field label="Most repairs done by" help="M_max is the time this share of repairs are done by; 95 is usual.">
            <InputGroup label="Most repairs done by">
              <TextInput inputMode="decimal" value={form.percentile} onChange={(e) => set({ percentile: e.target.value })} />
              <Addon>%</Addon>
            </InputGroup>
          </Field>
          <Field label="System MTBF" optional help="For availability, instead of 1 ÷ the summed failure rates.">
            <InputGroup label="System MTBF">
              <TextInput inputMode="decimal" value={form.mtbf} onChange={(e) => set({ mtbf: e.target.value })} />
              <Addon>hours</Addon>
            </InputGroup>
          </Field>
        </div>

        <Checkbox className="mp-split"
                  checked={split || anyElements} disabled={anyElements} onChange={(e) => setSplit(e.target.checked)}
                  label={<>Split repair times into elements (isolate, access, replace, restore, check out)
                    {anyElements && <Reason under>Some lines have elements: clear them to give one time per line.</Reason>}</>} />

        <ScrollCue className={"mp-lines maint-scroll" + (showSplit ? " is-split" : "")}>
          <table className="table">
            <thead>
              <tr>{columns.map((c) => <Fragment key={c}>{head(c)}</Fragment>)}</tr>
            </thead>
            <tbody>
              {form.lines.map((l, i) => (
                <tr key={i}>{columns.map((c) => <Fragment key={c}>{cell(c, l, i)}</Fragment>)}</tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
        <div className="mp-add cluster gap-3">
          <button type="button" className="secondary sm" onClick={() => setForm((f) => ({ ...f, lines: [...f.lines, emptyLine()] }))}><PlusIcon /> Add line</button>
          <span className="text-muted">
            {split || anyElements
              ? "Enter each step of a repair; its MTTR is their sum. "
              : "Give each line its mean time to repair (MTTR). "}
            “Most done by” is optional: the time 95% of that line's repairs are done by, which is what gives M_max.
          </span>
        </div>

        <RunButton onClick={run} busy={busy} reason={problem || null}>
          {!problem && leftOut && <span className="text-muted sm" role="status">{leftOut}</span>}
        </RunButton>

        {error && <Callout tone="danger">{error}</Callout>}

        {result && (
          <MaintainabilityResult
            result={result}
            actions={savedId ? (
              <span className="saved-note text-muted sm" role="status">
                <span className="saved-note-tick" aria-hidden="true">✓</span> Saved ·{" "}
                <Link to={`${MAINTAINABILITY_PATH}/${savedId}`}>Open prediction</Link>
              </span>
            ) : (
              <Button variant="secondary" onClick={() => setSaving({ name: defaultName })} disabled={!!room.hit}
                      reason={capReason("maintainability_predictions", room.hit) || null}>Save prediction</Button>
            )}
          />
        )}
      </Card>

      {paste !== null && (
        <FormModal title="Paste a parts list" submitLabel="Use these lines" onClose={() => setPaste(null)}
                   canSubmit={parsePartsList(paste).length > 0}
                   missing={parsePartsList(paste).length ? null : "Paste or type at least one line."}
                   onSubmit={() => { replaceLines(parsePartsList(paste)); setPaste(null); setProductNote(null); setLevels(null); }}>
          <div className="mp-paste">
            <p className="text-muted">
              One line per row, from a spreadsheet or typed: <code>part number, name, quantity</code> (or just the
              name). A header row names the columns, so a sheet with <code>failure rate</code>, <code>mttr</code> or
              the elements fills those too.
            </p>
            <TextArea value={paste} onChange={(e) => setPaste(e.target.value)} aria-label="Parts list"
              placeholder={"SQ-M2210, Brushless motor, 4\nSQ-ESC30, Speed controller, 4\nFlight controller, 1"} autoFocus />
            <p className="text-muted">{parsePartsList(paste).length} lines found. These replace the lines in the table.</p>
          </div>
        </FormModal>
      )}

      {saving && (
        <FormModal title="Save this prediction" className="modal-sm" submitLabel="Save" submitOnEnter
                   canSubmit={!!saving.name.trim()} missing={saving.name.trim() ? null : "Give the prediction a name to save it."}
                   onClose={() => setSaving(null)} onSubmit={onSave}>
          <LastPlaceNote last={room.last} />
          <Field label="Name">
            <TextInput value={saving.name} autoFocus onChange={(e) => setSaving({ name: e.target.value })} />
          </Field>
          <p className="text-muted m-0">The lines are kept with the result, computed again on the server when saved.</p>
        </FormModal>
      )}
    </ToolPage>
  );
}
