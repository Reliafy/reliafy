import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import { createTrackedItem, addTrackedMeasurement, trackFittedItems } from "../api.js";
import { pairsIn } from "../pastedPairs.js";
import { unitInText } from "./unitText.js";
import { rulBoundText, rulLowerText, trackedCsvRows } from "../lifeBound.js";
import { csvFileName } from "../csv.js";
import CsvButton from "./CsvButton.jsx";
import Chip from "./ui/Chip.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import { PlusIcon, RowActions } from "./LibRows.jsx";
import { rowOpenProps } from "../rowLinks.js";
import ScrollCue from "./ui/ScrollCue.jsx";
import Button from "./ui/Button.jsx";
import { formatCount, formatWithUnit } from "../format.js";
import { ErrorNotice } from "./StorageCap.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { TextInput } from "./ui/Controls.jsx";

// State badge from a cached prediction: where its chance of having failed sits against the
// fixed thresholds (5% plan, 50% replace). A state, never advice.
export function healthBadge(pred) {
  if (!pred || pred.method === "error") return { label: "Monitoring", tone: "neutral" };
  if ((pred.prob_never_fails ?? 0) > 0.5) return { label: "May never fail", tone: "neutral" };
  const p = pred.prob_failed;
  if (p === null || p === undefined) return { label: "Estimate", tone: "neutral" };
  if (p >= 0.5) return { label: "Past replace threshold", tone: "danger" };
  if (p >= 0.05) return { label: "Past plan threshold", tone: "warning" };
  return { label: "Inside limits", tone: "success" };
}

// Its label: the count starts at the item's last reading, not today, which can be years later.
export const LIFE_LEFT = "Life left after the last reading";

export function rulText(pred, unit) {
  // Life left with its 90% one-sided lower bound (lifeBound.js), never a two-sided range.
  return rulBoundText(pred, unit ? unitInText(unit) : "");
}

// Fleet table for a degradation model's tracked items, plus the register-item
// modal. Selecting a row surfaces its RUL chart in the parent.
export default function TrackedItemsPanel({ model, fleetId, items, selectedId, onSelect, onChanged, onDelete, name = "" }) {
  const [registering, setRegistering] = useState(false);
  const [measuring, setMeasuring] = useState(null); // item receiving a new reading
  const [bringing, setBringing] = useState(false);
  const [problem, setProblem] = useState(null);
  const unit = model?.results?.unit || model?.unit || "";
  const u = unit ? unitInText(unit) : "";
  const writable = !(model?.read_only && !model?.is_sample);
  // The items the model was fitted to that aren't here yet: one press, not a form for each.
  const held = new Set(items.map((it) => it.name));
  const fitted = model?.is_sample ? [] : (model?.results?.units || []).filter((u) => !held.has(u.id));
  const bring = async () => {
    setBringing(true);
    setProblem(null);
    try {
      await trackFittedItems(model.id, fleetId);
      onChanged();
    } catch (err) {
      setProblem(err);
    } finally {
      setBringing(false);
    }
  };

  return (
    <Card className="mt-4">
      <CardHeader
        title="Tracked items"
        subtitle="Your monitored assets. Add measurements as inspections happen — the prediction updates each time."
        actions={(writable || items.length > 0) && (
          <>
            {items.length > 0 && (
              <CsvButton rows={() => trackedCsvRows(items, u, (p) => healthBadge(p).label)}
                         filename={csvFileName(name || model?.name || "Tracked items", "tracked items")} what="the tracked items" />
            )}
            {writable && fitted.length > 0 && (
              <Button variant="secondary" size="sm" onClick={bring} disabled={bringing}>
                {bringing ? "Adding…" : fitted.length === 1 ? `Track ${fitted[0].id} from the model` : `Track the model's ${formatCount(fitted.length)} items`}
              </Button>
            )}
            {writable && (
              <button className="secondary sm" onClick={() => setRegistering(true)}>
                <PlusIcon /> Register item
              </button>
            )}
          </>
        )}
      />
      <ErrorNotice error={problem} />

      {items.length === 0 ? (
        <EmptyState title="No tracked items yet" body={fitted.length > 0 ? "Track the ones the model was fitted to, with their readings, or register another." : "Register one to get its first prediction."} />
      ) : (
        <ScrollCue className="table-scroll trk-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>Item</th>
                <th>Health</th>
                <th>{LIFE_LEFT}</th>
                <th>At least (90%)</th>
                <th>Predicted crossing</th>
                <th>Last read at</th>
                <th>Readings</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {items.map((it) => {
                const badge = healthBadge(it.prediction);
                const pred = it.prediction || {};
                return (
                  <tr
                    key={it.id}
                    className={"is-clickable" + (selectedId === it.id ? " is-selected" : "")}
                    onClick={() => onSelect(it.id)}
                    {...rowOpenProps(() => onSelect(it.id))}
                  >
                    {/* No Sample chip: the page is marked; read-only rows have no actions. */}
                    <td className="trk-item"><div className="lib-name">{it.name}</div></td>
                    <td><Chip tone={badge.tone}>{badge.label}</Chip></td>
                    <td className="lib-n">{formatWithUnit(pred.method === "error" ? null : pred.rul, u)}</td>
                    <td className="lib-n">{rulLowerText(pred, u)}</td>
                    <td className="lib-n">{formatWithUnit(pred.failure_time, u)}</td>
                    <td className="lib-n">{formatWithUnit(pred.last_t ?? it.measurements?.at(-1)?.t, u)}</td>
                    <td className="lib-n">{it.n_measurements}</td>
                    {(it.read_only ?? it.is_sample) ? <td /> : (
                      <RowActions item={it} onDelete={() => onDelete(it)}
                                  actions={[{ id: "measure", label: "Add measurement…", onSelect: () => setMeasuring(it) }]} />
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </ScrollCue>
      )}

      {registering && (
        <RegisterItemModal
          model={model}
          fleetId={fleetId}
          onClose={() => setRegistering(false)}
          onCreated={(item) => { setRegistering(false); onChanged(item); }}
        />
      )}

      {measuring && (
        <AddMeasurementModal
          model={model}
          item={measuring}
          onClose={() => setMeasuring(null)}
          onAdded={(item) => { setMeasuring(null); onSelect(item.id); onChanged(item); }}
        />
      )}
    </Card>
  );
}

function AddMeasurementModal({ model, item, onClose, onAdded }) {
  const [t, setT] = useState("");
  const [y, setY] = useState("");
  const unit = model?.results?.unit || "";
  const mUnit = model?.results?.measurement_unit || "";
  const last = item.measurements?.[item.measurements.length - 1];

  const valid = t !== "" && y !== "" && Number.isFinite(Number(t)) && Number.isFinite(Number(y));
  const missing = t === "" || y === "" ? "Give the time and the measurement to add the reading."
    : !valid ? "The time and the measurement must be numbers." : null;

  return (
    <FormModal
      title={`New reading — ${item.name}`}
      className="modal-sm"
      onClose={onClose}
      submitLabel="Add & re-predict"
      pendingLabel="Predicting…"
      canSubmit={valid}
      missing={missing ?? ""}
      onSubmit={async () => onAdded(await addTrackedMeasurement(model.id, item.id, Number(t), Number(y)))}
    >
      {last && (
        <p className="text-muted m-0">
          Last reading: {last.y}{mUnit ? ` ${mUnit}` : ""} at {last.t}{unit ? ` ${unitInText(unit)}` : ""}.
        </p>
      )}
      <div className="row gap-2">
        <Field label="Time">
          <QuantityInput label={`Time${unit ? ` (${unit})` : ""}`} suffix={unit || null} value={t} onChange={setT} autoFocus />
        </Field>
        <Field label="Measurement">
          <QuantityInput label={`Measurement${mUnit ? ` (${mUnit})` : ""}`} suffix={mUnit || null} value={y} onChange={setY} />
        </Field>
      </div>
    </FormModal>
  );
}

function RegisterItemModal({ model, fleetId, onClose, onCreated }) {
  const [name, setName] = useState("");
  const [rows, setRows] = useState([{ t: "", y: "" }]);
  const unit = model?.results?.unit || "";
  const mUnit = model?.results?.measurement_unit || "";

  const setRow = (idx, key, value) =>
    setRows((rs) => rs.map((r, i) => (i === idx ? { ...r, [key]: value } : r)));
  // Two columns copied from a spreadsheet fill the rows from here on, not one box with every digit in it.
  const pasteRows = (idx) => (e) => {
    const pairs = pairsIn(e.clipboardData?.getData("text"));
    if (!pairs) return;
    e.preventDefault();
    setRows((rs) => [...rs.slice(0, idx), ...pairs, ...rs.slice(idx + pairs.length)]);
  };

  const hasReading = rows.some((r) => r.t !== "" && r.y !== "");
  const numbers = rows.every((r) => (r.t === "" && r.y === "") || (Number.isFinite(Number(r.t)) && Number.isFinite(Number(r.y))));
  const valid = !!name.trim() && hasReading && numbers;
  const missing = !name.trim() ? "Give the item a name to register it."
    : !hasReading ? "Give at least one measurement, with its time."
      : !numbers ? "Each measurement needs its time, both as numbers." : null;

  const onSubmit = async () => {
    const measurements = rows
      .filter((r) => r.t !== "" && r.y !== "")
      .map((r) => ({ t: Number(r.t), y: Number(r.y) }));
    onCreated(await createTrackedItem(model.id, { name: name.trim(), measurements, fleetId }));
  };

  return (
    <FormModal
      title="Register a tracked item"
      className="modal-sm"
      onClose={onClose}
      submitLabel="Register & predict"
      pendingLabel="Predicting…"
      canSubmit={valid}
      missing={missing ?? ""}
      onSubmit={onSubmit}
    >
      <Field label="Item name">
        <TextInput value={name} placeholder="e.g. Truck 14 — front left"
                   onChange={(e) => setName(e.target.value)} />
      </Field>

      <div>
        <div className="trk-readings" role="group" aria-label="Initial measurements">
          <span className="trk-readings-h" id="trk-reg-t">Time{unit ? ` (${unit})` : ""}</span>
          <span className="trk-readings-h" id="trk-reg-y">Measurement{mUnit ? ` (${mUnit})` : ""}</span>
          {rows.map((r, idx) => (
            <div className="trk-readings-row" key={idx} onPaste={pasteRows(idx)}>
              <TextInput type="number" step="any" inputMode="decimal" value={r.t} aria-labelledby="trk-reg-t"
                         onChange={(e) => setRow(idx, "t", e.target.value)} />
              <TextInput type="number" step="any" inputMode="decimal" value={r.y} aria-labelledby="trk-reg-y"
                         onChange={(e) => setRow(idx, "y", e.target.value)} />
            </div>
          ))}
        </div>
        <p className="text-muted sm mt-2 mb-0">Two columns copied from a spreadsheet paste into the rows.</p>
        <Button variant="secondary" size="sm" className="trk-readings-add" onClick={() => setRows((rs) => [...rs, { t: "", y: "" }])}>
          <PlusIcon /> Add measurement
        </Button>
      </div>
    </FormModal>
  );
}
