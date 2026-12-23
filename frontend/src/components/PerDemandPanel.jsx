import { useEffect, useState } from "react";
import { ErrorNotice } from "./StorageCap.jsx";
import { createPerDemandModel, getDataset, listDatasets } from "../api.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import Button from "./ui/Button.jsx";

import { demandPct, successRunReliability } from "../perDemand.js";
import Card from "./ui/Card.jsx";
const isCount = (v, min) => v !== "" && Number.isInteger(Number(v)) && Number(v) >= min;
const pct = demandPct;

// Per-demand (Binomial) reliability for one-shot and protective equipment,
// where "reliability" is per demand, not over time. One count, or several
// batches of demands (sites, lots of different sizes, test campaigns) pooled
// into one failure probability with exact bounds (#233) -- entered here or
// read from a dataset with one row per batch. Rendered as a page panel; calls
// onCreated with the saved model. `initial`: { demands, failures } to start from; `onCounts`: opens a rate per hour instead.
export default function PerDemandPanel({ onCreated, onBack, initial = null, onCounts = null }) {
  const [name, setName] = useState("");
  const [source, setSource] = useState("enter"); // "enter" | "dataset"
  const [rows, setRows] = useState([{ label: "", demands: String(initial?.demands ?? ""), failures: String(initial?.failures ?? "") }]);
  const [conf, setConf] = useState("90"); // confidence % of the exact bounds (the app's 90%)
  const [datasets, setDatasets] = useState(null);
  const [datasetId, setDatasetId] = useState("");
  const [columns, setColumns] = useState([]);
  const [cols, setCols] = useState({ demands: "", failures: "", batch: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (source !== "dataset" || datasets !== null) return;
    listDatasets().then((d) => setDatasets(d.datasets || [])).catch(() => setDatasets([]));
  }, [source, datasets]);

  const pickDataset = async (id) => {
    setDatasetId(id);
    setColumns([]);
    setCols({ demands: "", failures: "", batch: "" });
    if (!id) return;
    try {
      const full = await getDataset(id);
      const c = full.preview_columns || [];
      setColumns(c);
      const find = (re) => c.find((n) => re.test(n)) || "";
      setCols({ demands: find(/demand|trial|test|n$/i), failures: find(/fail|defect|reject/i),
                batch: find(/batch|lot|site|campaign|group/i) });
    } catch (err) {
      setError(err.message);
    }
  };

  const confCheck = readPercents("perDemand", { confidence: conf }).checks.confidence;
  const confValid = confCheck.state === "ok";
  const nc = confValid ? confCheck.percent : Number(conf);
  const rowOk = (r) => isCount(r.demands, 1) && isCount(r.failures, 0) && Number(r.failures) <= Number(r.demands);
  const entered = source === "enter" && rows.every(rowOk);
  const fromData = source === "dataset" && datasetId && cols.demands && cols.failures;
  const valid = name.trim() && confValid && (entered || fromData);

  // Pooled counts for the preview (entered rows only).
  const N = entered ? rows.reduce((s, r) => s + Number(r.demands), 0) : null;
  const F = entered ? rows.reduce((s, r) => s + Number(r.failures), 0) : null;
  // Zero failures: the success run, R >= (1 - C)^(1/n), in closed form.
  const rLower = entered && F === 0 && confValid ? Math.pow(1 - nc / 100, 1 / N) : null;

  const setRow = (i, key, value) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [key]: value } : r)));

  const onSave = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = source === "enter"
        ? { batches: rows.map((r, i) => ({ label: r.label.trim() || (rows.length > 1 ? `Batch ${i + 1}` : ""),
                                          demands: Number(r.demands), failures: Number(r.failures) })) }
        : { dataset_id: datasetId, demands_column: cols.demands, failures_column: cols.failures,
            ...(cols.batch ? { batch_column: cols.batch } : {}) };
      onCreated(await createPerDemandModel(name.trim(), body, nc / 100));
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  };

  return (
    <Card className="per-demand-new">
      <p className="text-muted mt-0">
        For a check that finds something or doesn&apos;t, and for one-shot or protective
        equipment (a valve that must open, a device that must start). Enter how many
        checks or demands there were and how many failed: as one count, or one row per
        batch (sites, lots, test campaigns), which are pooled into one chance
        per check or demand. Bounds are <b>exact</b> at your confidence; with{" "}
        <b>zero failures</b> the lower bound is the success-run demonstration.
        {onCounts && <> For a failure rate per hour from tests a set time apart,{" "}
          <Button variant="link" size="sm" onClick={onCounts}>count failures in a running time</Button> instead.</>}
      </p>

      <Field label="Model name">
        <TextInput autoFocus value={name} placeholder="e.g. Relief valve — open on demand"
                   onChange={(e) => setName(e.target.value)} />
      </Field>

      <SegmentedControl
        label="Source"
        value={source}
        onChange={setSource}
        style={{ margin: "0.9rem 0 0.6rem" }}
        options={[
          { value: "enter", label: "Enter counts" },
          { value: "dataset", label: "From a dataset" },
        ]}
      />

      {source === "enter" ? (
        <div className="stack gap-1-5">
          <div className={"pd-batch pd-batch-head" + (rows.length > 1 ? " multi" : "")} aria-hidden="true">
            {rows.length > 1 && <span>Batch</span>}
            <span>Checks or demands</span><span>Failures or findings</span>{rows.length > 1 && <span />}
          </div>
          {rows.map((r, i) => (
            <div className={"pd-batch" + (rows.length > 1 ? " multi" : "")} key={i}>
              {rows.length > 1 && (
                <TextInput aria-label={`Batch ${i + 1} name`} placeholder={`Batch ${i + 1}`}
                           value={r.label} onChange={(e) => setRow(i, "label", e.target.value)} />
              )}
              <TextInput type="number" inputMode="numeric" min="1" step="1" aria-label="Checks or demands" placeholder="Checks or demands"
                         value={r.demands} onChange={(e) => setRow(i, "demands", e.target.value)} />
              <TextInput type="number" inputMode="numeric" min="0" step="1" aria-label="Failures or findings" placeholder="Failures or findings"
                         value={r.failures} onChange={(e) => setRow(i, "failures", e.target.value)} />
              {rows.length > 1 && (
                <button className="secondary pd-remove" aria-label={`Remove batch ${i + 1}`}
                        onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>×</button>
              )}
            </div>
          ))}
          <button className="secondary pd-add"
                  onClick={() => setRows((rs) => [...rs, { label: "", demands: "", failures: "" }])}>
            + Add a batch
          </button>
        </div>
      ) : (
        <div className="pd-dataset">
          <Field label="Dataset (one row per batch)">
            <Select value={datasetId} onChange={(e) => pickDataset(e.target.value)}>
              <option value="">{datasets === null ? "Loading…" : "Choose a dataset"}</option>
              {(datasets || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
          {columns.length > 0 && (
            <div className="row" style={{ gap: "0.6rem", marginTop: "0.6rem", flexWrap: "wrap" }}>
              {[["demands", "Checks or demands column"], ["failures", "Failures or findings column"], ["batch", "Batch name", true]].map(
                ([key, label, optional]) => (
                  <div key={key} style={{ flex: "1 1 160px" }}>
                    <Field label={label} optional={!!optional}>
                      <Select value={cols[key]} onChange={(e) => setCols((c) => ({ ...c, [key]: e.target.value }))}>
                        <option value="">—</option>
                        {columns.map((c) => <option key={c} value={c}>{c}</option>)}
                      </Select>
                    </Field>
                  </div>
                ))}
            </div>
          )}
        </div>
      )}

      <div className="mt-3">
        <PercentField label="Confidence" value={conf} onChange={setConf} check={confCheck}
                      hint="For both bounds given: the two-sided range and the one-sided bound." />
      </div>

      {entered && (rLower != null ? (
        <p className="text-muted mb-0">
          Success run — {N} check{N === 1 ? "" : "s"} or demand{N === 1 ? "" : "s"}, zero failures: reliability{" "}
          <b>{successRunReliability(rLower, nc)}</b>.
        </p>
      ) : (
        <p className="text-muted mb-0">
          {rows.length > 1 ? <>Pooled: {F} in {N} checks or demands — </> : null}
          chance of a failure or finding per check or demand <b>{pct(F / N)}</b>. Exact {confValid ? `${nc}%` : ""} bounds
          come with the model.
        </p>
      ))}
      <ErrorNotice error={error} />

      <div className="fit-flow-foot">
        <span />
        <div className="row m-0">
          <button className="secondary" onClick={onBack} disabled={busy}>Back</button>
          <button onClick={onSave} disabled={!valid || busy}>{busy ? "Creating…" : "Create model"}</button>
        </div>
      </div>
    </Card>
  );
}
