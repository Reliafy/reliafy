import { useState } from "react";
import Modal from "./Modal.jsx";
import { createTrackedItem, addTrackedMeasurement } from "../api.js";
import { unitInText } from "./unitText.js";
import { rulBoundText } from "../lifeBound.js";
import Chip from "./ui/Chip.jsx";
import { CardHeader } from "./ui/Card.jsx";
import { PlusIcon } from "./LibRows.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { formatWithUnit } from "../format.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { TextInput } from "./ui/Controls.jsx";

// Health badge from a cached prediction: how worried should the owner be?
export function healthBadge(pred) {
  if (!pred || pred.method === "error") return { label: "Monitoring", tone: "neutral" };
  if ((pred.prob_never_fails ?? 0) > 0.5) return { label: "May never fail", tone: "neutral" };
  const p = pred.prob_failed;
  if (p === null || p === undefined) return { label: "Estimate", tone: "neutral" };
  if (p >= 0.5) return { label: "Replace now", tone: "danger" };
  if (p >= 0.05) return { label: "Plan replacement", tone: "warning" };
  return { label: "Healthy", tone: "success" };
}

export function rulText(pred, unit) {
  // Life left with its 90% one-sided lower bound (lifeBound.js), never a two-sided range.
  return rulBoundText(pred, unit ? unitInText(unit) : "");
}

// Fleet table for a degradation model's tracked items, plus the register-item
// modal. Selecting a row surfaces its RUL chart in the parent.
export default function TrackedItemsPanel({ model, fleetId, items, selectedId, onSelect, onChanged, onDelete }) {
  const [registering, setRegistering] = useState(false);
  const [measuring, setMeasuring] = useState(null); // item receiving a new reading
  const unit = model?.results?.unit || model?.unit || "";

  return (
    <div className="card mt-4">
      <CardHeader
        title="Tracked items"
        subtitle="Your monitored assets. Add measurements as inspections happen — the prediction updates each time."
        actions={!(model?.read_only && !model?.is_sample) && (
          <button className="secondary sm" onClick={() => setRegistering(true)}>
            <PlusIcon /> Register item
          </button>
        )}
      />

      {items.length === 0 ? (
        <EmptyState title="No tracked items yet" body="Register one to get its first prediction." />
      ) : (
        <ScrollCue className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th>Item</th>
                <th>Health</th>
                <th>Remaining life</th>
                <th>Predicted crossing</th>
                <th style={{ width: 90 }}>Readings</th>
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
                  >
                    {/* No Sample chip: the page is marked; read-only rows have no actions. */}
                    <td><div className="lib-name">{it.name}</div></td>
                    <td><Chip tone={badge.tone}>{badge.label}</Chip></td>
                    <td className="lib-n">{rulText(pred, unit)}</td>
                    <td className="lib-n">
                      {formatWithUnit(pred.failure_time, unit ? unitInText(unit) : "")}
                    </td>
                    <td className="lib-n">{it.n_measurements}</td>
                    <td className="lib-actions">
                      <div className="lib-acts">
                        {!(it.read_only ?? it.is_sample) && (
                          <>
                            <button
                              className="act"
                              title="Add measurement"
                              aria-label="Add measurement"
                              onClick={(e) => { e.stopPropagation(); setMeasuring(it); }}
                            >
                              <PlusIcon />
                            </button>
                            <button
                              className="act del"
                              title="Delete item"
                              aria-label="Delete item"
                              onClick={(e) => { e.stopPropagation(); onDelete(it); }}
                            >
                              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                                <path d="M4 7h16M9 7V5h6v2M7 7l1 13h8l1-13" />
                              </svg>
                            </button>
                          </>
                        )}
                      </div>
                    </td>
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
    </div>
  );
}

function AddMeasurementModal({ model, item, onClose, onAdded }) {
  const [t, setT] = useState("");
  const [y, setY] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const unit = model?.results?.unit || "";
  const mUnit = model?.results?.measurement_unit || "";
  const last = item.measurements?.[item.measurements.length - 1];

  const valid = t !== "" && y !== "" && Number.isFinite(Number(t)) && Number.isFinite(Number(y));

  const onSubmit = async () => {
    setBusy(true);
    setError(null);
    try {
      const updated = await addTrackedMeasurement(model.id, item.id, Number(t), Number(y));
      onAdded(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={`New reading — ${item.name}`}
      className="modal-sm"
      onClose={onClose}
      locked={busy}
      footer={
        <div className="row m-0 ml-auto">
          <button className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
          <button onClick={onSubmit} disabled={!valid || busy}>
            {busy ? "Predicting…" : "Add & re-predict"}
          </button>
        </div>
      }
    >
      {last && (
        <p className="muted-line mt-0">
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
      {error && <Callout tone="danger">{error}</Callout>}
    </Modal>
  );
}

function RegisterItemModal({ model, fleetId, onClose, onCreated }) {
  const [name, setName] = useState("");
  const [rows, setRows] = useState([{ t: "", y: "" }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const unit = model?.results?.unit || "";
  const mUnit = model?.results?.measurement_unit || "";

  const setRow = (idx, key, value) =>
    setRows((rs) => rs.map((r, i) => (i === idx ? { ...r, [key]: value } : r)));

  const valid =
    name.trim() &&
    rows.some((r) => r.t !== "" && r.y !== "") &&
    rows.every((r) => (r.t === "" && r.y === "") || (Number.isFinite(Number(r.t)) && Number.isFinite(Number(r.y))));

  const onSubmit = async () => {
    setBusy(true);
    setError(null);
    try {
      const measurements = rows
        .filter((r) => r.t !== "" && r.y !== "")
        .map((r) => ({ t: Number(r.t), y: Number(r.y) }));
      const item = await createTrackedItem(model.id, { name: name.trim(), measurements, fleetId });
      onCreated(item);
    } catch (err) {
      setError(err.code === "cap" ? `${err.message}` : err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title="Register a tracked item"
      className="modal-sm"
      onClose={onClose}
      locked={busy}
      footer={
        <div className="row m-0 ml-auto">
          <button className="secondary" onClick={onClose} disabled={busy}>Cancel</button>
          <button onClick={onSubmit} disabled={!valid || busy}>
            {busy ? "Predicting…" : "Register & predict"}
          </button>
        </div>
      }
    >
      <Field label="Item name">
        <TextInput value={name} placeholder="e.g. Truck 14 — front left"
                   onChange={(e) => setName(e.target.value)} />
      </Field>

      <div className="trk-readings" role="group" aria-label="Initial measurements">
        <span className="trk-readings-h" id="trk-reg-t">Time{unit ? ` (${unit})` : ""}</span>
        <span className="trk-readings-h" id="trk-reg-y">Measurement{mUnit ? ` (${mUnit})` : ""}</span>
        {rows.map((r, idx) => (
          <div className="trk-readings-row" key={idx}>
            <TextInput type="number" step="any" inputMode="decimal" value={r.t} aria-labelledby="trk-reg-t"
                       onChange={(e) => setRow(idx, "t", e.target.value)} />
            <TextInput type="number" step="any" inputMode="decimal" value={r.y} aria-labelledby="trk-reg-y"
                       onChange={(e) => setRow(idx, "y", e.target.value)} />
          </div>
        ))}
      </div>
      <button
        type="button"
        className="secondary sm"
        style={{ marginTop: "var(--space-3)" }}
        onClick={() => setRows((rs) => [...rs, { t: "", y: "" }])}
      >
        <PlusIcon /> Add measurement
      </button>

      {error && <Callout tone="danger">{error}</Callout>}
    </Modal>
  );
}
