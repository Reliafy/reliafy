import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  addPositionPart, createMaintenancePart, listMaintenanceParts, listMeasurementPoints, recordConsumableUse, removePositionPart,
} from "../api.js";
import { Field, today as workspaceToday } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import Plot from "./Plot.jsx";
import Panel from "./Panel.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { usePanelMenu } from "../panelMenu.js";
import {
  byText, consumableState, lsaComparison, monthlyTotals, qtyText, stockText, yearTotal,
} from "../consumables.js";
import { dayText } from "../measuringPoint.js";
import { ACCENT } from "../plotTheme.js";
import "../views/Maintenance.css";
import "./MeasurementViews.css";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { DateInput } from "./ui/DateTimeInput.jsx";
import Loading from "./ui/Loading.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

import { formatDecimals } from "../format.js";
import LoadFailed from "./LoadFailed.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Button from "./ui/Button.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
// Consumables (salt added to the pool; acid; a stabiliser): the Measurements
// tab's monthly bars, the dialogs to record a use (Record use…: another date,
// the cost, a note) and to add a consumable at a position (Add a consumable…:
// a part from the register, or a new one by name and unit), and a consumable
// in full beside the tab (?consumable=<key>, in the row's Panel): "What's
// been added over time", monthly bars, every addition with its work order or
// "by hand" and cost, the year's total, and the LSA's dose beside what was used.

// The row's trend: the last months' totals as small bars.
export function UseBars({ values = [], unit = "", name = "" }) {
  const W = 120, H = 28;
  const max = Math.max(0, ...values.map((v) => v.value));
  if (!max) return <span className="text-muted sm ms-no-trend" title="Nothing added in these months">—</span>;
  const w = W / values.length;
  return (
    <svg className="ms-trend" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img"
         aria-label={`${name}: added by month, ${values.map((v) => `${v.at} ${qtyText(v.value, unit)}`).join(", ")}`}>
      {values.map((v, i) => {
        const h = v.value ? Math.max(2, (v.value / max) * (H - 4)) : 0;
        return <rect key={v.at} x={i * w + 2} y={H - 1 - h} width={Math.max(2, w - 4)} height={h} rx="1.5" fill="var(--accent)" />;
      })}
      <line x1="0" x2={W} y1={H - 0.5} y2={H - 0.5} stroke="var(--border)" strokeWidth="1" />
    </svg>
  );
}

// Record use…: how much, on which day, its cost (default the part's) and a note.
export function ConsumableUseModal({ consumable: c, onClose, onDone }) {
  const [qty, setQty] = useState("");
  const [on, setOn] = useState(workspaceToday());
  const [cost, setCost] = useState("");
  const [note, setNote] = useState("");
  const n = Number(String(qty).replace(",", "."));
  const unitCost = c.part?.unit_cost;
  const missing = n > 0 ? null : "Say how much was added.";
  return (
    <FormModal title={`Record use: ${c.name}`} submitLabel="Record" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone((await recordConsumableUse(c.position.id, {
                 qty: n, on, note, ...(cost !== "" ? { cost: Number(cost) } : {}),
                 ...(c.part ? { part_id: c.part.id } : { name: c.name, unit: c.unit }),
               })).consumable)}>
      <Field label={`How much${c.unit ? ` (${c.unit})` : ""}`}>
        <QuantityInput label={`How much${c.unit ? ` (${c.unit})` : ""}`} suffix={c.unit || null} min="0" autoFocus value={qty} onChange={setQty} />
      </Field>
      <Field label="Added on"><DateInput value={on} max={workspaceToday()} onChange={(e) => setOn(e.target.value)} /></Field>
      <Field label="Cost" optional>
        <TextInput type="number" inputMode="decimal" step="any" min="0" value={cost} onChange={(e) => setCost(e.target.value)}
                   placeholder={unitCost != null && n > 0 ? `${formatDecimals(n * unitCost, { min: 2, max: 2 })} at ${unitCost} each` : ""} />
      </Field>
      <Field label="Note" optional text={note}><TextInput value={note} placeholder="e.g. after heavy rain" onChange={(e) => setNote(e.target.value)} /></Field>
      <p className="text-muted">{stockText(c)}.</p>
    </FormModal>
  );
}

// Add a consumable…: a part from the register, or a new one by name and unit
// (added to the register); it goes on the position's parts list as a consumable.
export function AddConsumableModal({ position, onClose, onDone }) {
  const [parts, setParts] = useState(null);
  const [mode, setMode] = useState("pick");
  const [partId, setPartId] = useState("");
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("kg");
  const [cost, setCost] = useState("");
  useEffect(() => {
    listMaintenanceParts().then((d) => {
      const list = d.parts || [];
      setParts(list);
      if (!list.length) setMode("new");
    }).catch(() => { setParts([]); setMode("new"); });
  }, []);
  const missing = mode === "new" ? (name.trim() ? null : "Name it to add it.")
    : partId ? null : parts ? "Choose the part it is." : "Reading the parts register…";
  const submit = async () => {
    let id = partId;
    let label = parts?.find((p) => p.id === partId)?.name;
    if (mode === "new") {
      const made = await createMaintenancePart({ part_number: name.trim(), name: name.trim(), unit: unit.trim() || "each",
        ...(cost !== "" ? { unit_cost: Number(cost) } : {}) });
      id = made.id;
      label = made.name;
    }
    await addPositionPart(position.id, { part_id: id, role: "consumable", quantity: 1 });
    onDone(`${label} is a consumable at ${position.name}: type how much was added in its Record box.`);
  };
  return (
    <FormModal title="Add a consumable" submitLabel="Add" canSubmit={!missing} missing={missing} onClose={onClose} onSubmit={submit}>
      <p className="text-muted">Something added at {position.name} that gets used up: salt, acid, a stabiliser. Each addition is kept, and comes out of stock where the part is held.</p>
      {parts && parts.length > 0 && (
        <Field label="It is">
          <Select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="pick">A part in the parts register</option>
            <option value="new">A new one (added to the register)</option>
          </Select>
        </Field>
      )}
      {mode === "pick" && parts && (
        <Field label="Part">
          <Select value={partId} onChange={(e) => setPartId(e.target.value)} autoFocus>
            <option value="">Choose…</option>
            {parts.map((p) => <option key={p.id} value={p.id}>{p.part_number === p.name ? p.name : `${p.part_number} ${p.name}`}{p.unit ? ` (${p.unit})` : ""}</option>)}
          </Select>
        </Field>
      )}
      {mode === "new" && (
        <>
          <Field label="Name" text={name}><TextInput value={name} autoFocus placeholder="e.g. Pool salt" onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Counted in"><TextInput value={unit} placeholder="kg, L, mL, bags" onChange={(e) => setUnit(e.target.value)} /></Field>
          <Field label="Cost of one" optional><TextInput type="number" inputMode="decimal" step="any" min="0" value={cost} onChange={(e) => setCost(e.target.value)} /></Field>
        </>
      )}
    </FormModal>
  );
}

// A consumable in full: its key is "<position id>:part:<id>" or "<position id>:name:<name>".
export function ConsumablePane({ id, today = workspaceToday(), onBack, onMenu = null }) {
  const confirm = useConfirm();
  const workOrders = useWorkManagementOn();
  const positionId = String(id).split(":")[0];
  const [state, setState] = useState({ row: null, error: null, loaded: false });
  const [modal, setModal] = useState(null);
  const load = useCallback(() => listMeasurementPoints({ positionIds: [positionId] })
    .then((d) => setState({ row: (d.consumables || []).find((c) => c.key === id) || null, error: null, loaded: true }))
    .catch((e) => setState({ row: null, error: e.message, loaded: true })), [id, positionId]);
  useEffect(() => { load(); }, [load]);
  const c = state.row;
  const viewOnly = useViewOnly();
  usePanelMenu(onMenu, c && !viewOnly ? [
    { id: "use", label: "Record use…", onSelect: () => setModal("use") },
    c.listing_id ? { id: "retire", label: "Retire…", onSelect: () => confirm({
      title: `Retire ${c.name} here?`, body: `It comes off ${c.position.name}'s parts list. What was added stays in its history.`,
      confirmLabel: "Retire", pendingLabel: "Retiring…", failedWhat: "retire it",
      run: () => removePositionPart(c.listing_id).then(() => { onBack?.(); return true; }),
    }) } : null,
  ].filter(Boolean) : []);
  const months = useMemo(() => (c ? monthlyTotals(c.uses, today, 12) : []), [c, today]);
  if (!state.loaded) return <div className="td-tab-page mv-view"><Loading /></div>;
  if (!c) {
    return (
      <div className="td-tab-page mv-view">
        <LoadFailed what="Couldn't load it." error={state.error || "Not found"} notFound="Consumable not found here. It may have been retired." />
      </div>
    );
  }
  const last = c.uses[0];
  const st = consumableState(c, today);
  const lsa = lsaComparison(c, today);
  const inStock = (c.part?.stock || []).filter((x) => x.on_hand > 0);
  return (
    <div className="td-tab-page mv-view">
      
      <p className="text-muted mv-meta">{["Consumable", c.position.name, c.part?.part_number !== c.name && c.part?.part_number, c.unit].filter(Boolean).join(" · ")}</p>
      <Panel.Facts label="Latest addition and totals" facts={[
        { key: "last", label: "Last added", value: last ? qtyText(last.qty, c.unit) : "Never", bound: last ? `${dayText(last.on)} · ${byText(last)}` : null },
        { key: "90", label: "Last 90 days", value: st.label, bound: st.title || null },
        { key: "stock", label: "Stock",
          value: c.part ? (inStock.map((s) => qtyText(s.on_hand, c.unit)).join(" + ") || "None") : "Not kept",
          bound: c.part ? inStock.map((s) => s.location.name).join(", ") || "a use takes no stock" : "not in the parts register" },
      ]} />

      <Panel.Section className="mv-section" title="What's been added over time">
        <p className="mv-summary">{yearTotal(c, today)}</p>
        {lsa.map((line) => <p key={line} className="text-muted mv-summary">{line}</p>)}
        {c.uses.length > 0 && (
          <Plot data={[{ type: "bar", x: months.map((m) => m.month), y: months.map((m) => m.value), marker: { color: ACCENT },
            hovertemplate: `%{x|%b %Y}: %{y:.4g}${c.unit ? ` ${c.unit}` : ""}<extra></extra>` }]}
                layout={{ height: 240, showlegend: false, margin: { l: 48, r: 16, t: 12, b: 36 }, xaxis: { type: "date", tickformat: "%b" },
                  yaxis: { title: { text: c.unit || "" }, rangemode: "tozero" } }}
                download={`${c.name} added by month`} />
        )}
      </Panel.Section>

      <Panel.Section className="mv-section" title="Additions" count={c.uses.length || null}>
        {c.uses.length ? (
          <ul className="mv-changes">
            {c.uses.map((u) => (
              <li key={u.id}>
                <span className="mv-change-text">{qtyText(u.qty, c.unit)} on {dayText(u.on)}</span>
                {u.work_order && !workOrders ? null
                  : u.work_order ? <> · <Link to={`/maintenance/work-orders/${u.work_order.id}`}>WO {u.work_order.number}</Link></> : <span className="text-muted sm"> · by hand</span>}
                {u.cost != null && <span className="text-muted sm"> · cost {formatDecimals(u.cost, { min: 2, max: 2 })}</span>}
                {u.from_location && <span className="text-muted sm"> · from {u.from_location.name}</span>}
                {u.note && <span className="text-muted sm"> · {u.note}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState inline>Nothing added yet. <Button variant="link" size="sm" onClick={() => setModal("use")}>Record the first addition</Button>.</EmptyState>
        )}
      </Panel.Section>
      {modal === "use" && <ConsumableUseModal consumable={c} onClose={() => setModal(null)} onDone={(row) => { setState((s) => ({ ...s, row })); setModal(null); }} />}
    </div>
  );
}
