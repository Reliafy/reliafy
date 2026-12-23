import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import TrackedItemsPanel, { LIFE_LEFT, rulText } from "../components/TrackedItemsPanel.jsx";
import { unitInText } from "../components/unitText.js";
import RulChart from "../components/RulChart.jsx";
import Select from "../components/Select.jsx";
import {
  getTrackedFleet,
  renameTrackedFleet,
  deleteTrackedItem,
  addTrackedMeasurement,
  getItemPrediction,
} from "../api.js";
import Chip from "../components/ui/Chip.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import ResultSummary from "../components/ui/ResultSummary.jsx";
import { itemName } from "../components/LibRows";
import { useAskText, useConfirm } from "../components/ConfirmProvider.jsx";
import { changedText, deleteConfirm, renamePrompt } from "../confirm.js";
import { PageTitle } from "../components/usePageTitle.js";
import { atLevel, crossingBound, soonestFirst, twoSidedFor } from "../lifeBound.js";
import Loading from "../components/ui/Loading.jsx";
import { formatNumber } from "../format.js";
import Callout from "../components/ui/Callout.jsx";
import Field from "../components/ui/Field.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";

// What the tracked crossing is (CMA-J01), beside the model's own per-item crossing times.
export const TRACKED_BASIS = "From this item's readings registered here, starting from the spread of the model's "
  + "paths (Bayesian). The model's Data tab works out the same for the items it was fitted to, from the dataset's "
  + "readings, beside the point where each one's own line gets there.";

// One-sided levels for the lower bound on the crossing time (a life bound: 90% by default).
const CONFIDENCE_LEVELS = [
  { value: "0.8", label: "80%" },
  { value: "0.9", label: "90%" },
  { value: "0.95", label: "95%" },
  { value: "0.99", label: "99%" },
];
const LIFE_LEVEL = "0.9";

// The tracked item's crossing at 3 significant figures (4.99, 17.2), and its lower bound rounded
// down so it never reads later than it is (4.447 → 4.44), not to whole units (CMA-J01).
const fmt = (v) => formatNumber(v);
const fmtLower = (v) => formatNumber(v, { round: "down" });

// One tracked fleet: its items against the fleet's degradation model, each
// with a live RUL outlook. Several fleets can share one model.
export default function StrategyTracking() {
  const { fleetId } = useParams();
  const navigate = useNavigate();
  const [fleet, setFleet] = useState(null);
  const [error, setError] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [mt, setMt] = useState("");
  const [my, setMy] = useState("");
  const [adding, setAdding] = useState(false);
  const [measureError, setMeasureError] = useState(null);
  // Per-item crossing confidence (one-sided, for the lower bound): the level, the recomputed
  // prediction, and which item it belongs to (so a stale preview never bleeds across items).
  const [confidence, setConfidence] = useState(LIFE_LEVEL);
  const [preview, setPreview] = useState(null); // { itemId, prediction }
  const [previewBusy, setPreviewBusy] = useState(false);

  const refresh = useCallback(() => {
    if (!fleetId) {
      navigate("/risk", { replace: true });
      return;
    }
    getTrackedFleet(fleetId)
      .then((f) => {
        const items = soonestFirst(f.items || []);
        setFleet({ ...f, items });
        setSelectedId((cur) => (cur && items.some((it) => it.id === cur) ? cur : (items[0]?.id ?? null)));
      })
      .catch((e) => setError(e.message));
  }, [fleetId, navigate]);
  useEffect(() => { setFleet(null); refresh(); }, [refresh]);
  const confirm = useConfirm();
  const askText = useAskText();

  // Recompute the selected item's crossing prediction at the chosen confidence (a one-sided
  // lower bound: the two-sided interval asked for is 2c - 1). Where the stored prediction is
  // already at that level (90%, as stored), no round-trip is needed.
  useEffect(() => {
    const sel = (fleet?.items || []).find((it) => it.id === selectedId) || null;
    setPreview(null);
    if (!sel || sel.prediction?.method !== "bayesian") return;
    if (atLevel(sel.prediction, Number(confidence))) {
      setPreview({ itemId: sel.id, prediction: sel.prediction });
      return;
    }
    let cancelled = false;
    setPreviewBusy(true);
    getItemPrediction(sel.model_id, sel.id, twoSidedFor(confidence))
      .then((p) => { if (!cancelled) setPreview({ itemId: sel.id, prediction: p }); })
      .catch(() => { if (!cancelled) setPreview(null); })
      .finally(() => { if (!cancelled) setPreviewBusy(false); });
    return () => { cancelled = true; };
  }, [fleet, selectedId, confidence]);

  if (error && !fleet) return <div className="app"><LoadFailed header onRetry={() => { setError(null); refresh(); }} error={error} notFound="Tracked fleet not found." to="/risk" label="See condition monitoring" /></div>;
  if (!fleet) return <div className="app"><Loading card /></div>;

  const model = fleet.model || null;
  const items = fleet.items || [];
  const selected = items.find((it) => it.id === selectedId) || null;
  const unit = model?.results?.unit || "";
  const mUnit = model?.results?.measurement_unit || "";

  // TrackedItemsPanel expects a model-like object; carry the fleet's
  // writability so the register affordance behaves.
  const panelModel = model
    ? { ...model, read_only: fleet.read_only, is_sample: fleet.is_sample }
    : null;

  const onRename = async () => {
    const name = changedText(await askText(renamePrompt({ kind: "fleet", name: fleet.name })), fleet.name);
    if (!name) return;
    try {
      const updated = await renameTrackedFleet(fleetId, name);
      setFleet((f) => ({ ...f, name: updated.name }));
    } catch (err) {
      setError(err.message);
    }
  };

  const onDeleteItem = async (it) => {
    if (!(await confirm(deleteConfirm({ kind: "tracked item", name: it.name })))) return;
    await deleteTrackedItem(it.model_id, it.id);
    refresh();
  };

  const onAddMeasurement = async () => {
    if (!selected || mt === "" || my === "") return;
    setAdding(true);
    setMeasureError(null);
    try {
      await addTrackedMeasurement(selected.model_id, selected.id, Number(mt), Number(my));
      setMt("");
      setMy("");
      refresh();
    } catch (err) {
      setMeasureError(err.message);
    } finally {
      setAdding(false);
    }
  };

  // The prediction shown for the selected item: the confidence-adjusted preview
  // when it matches the selection, else the stored (90% lower bound) one.
  const activePred =
    preview && preview.itemId === selectedId ? preview.prediction : selected?.prediction || null;
  const bound = crossingBound(activePred);
  const ut = unit ? ` ${unitInText(unit)}` : "";

  return (
    <div className="app">
      <PageTitle name={fleet && itemName(fleet)} />
      <PageHeader
        className="trk-header"
        crumbs={[{ label: "Condition monitoring", to: "/risk" }]}
        title={itemName(fleet)}
        badges={fleet.is_sample && <Chip>Sample</Chip>}
        meta={
          <>
            {model ? (
              <>
                Against{" "}
                <Link to={`/models/degradation/${model.id}`} className="link">
                  {itemName({ name: model.name, is_sample: fleet.is_sample || String(model.id).startsWith("sample-") })}
                </Link>
                {" "}· limit {model.threshold}{mUnit ? ` ${mUnit}` : ""}{unit ? ` · time in ${unitInText(unit)}` : ""}
              </>
            ) : (
              "The linked degradation model is unavailable."
            )}
            {fleet.updated_by ? ` · last edited by ${fleet.updated_by}` : ""}
          </>
        }
        id={fleet.id}
        menu={!fleet.read_only && <button className="ovm-item" onClick={onRename}>Rename…</button>}
      >
        {fleet.is_sample && (
          <div className="ph-meta">
            A shared sample: items you register here are yours. For real assets,{" "}
            <Link to="/risk" className="link">create your own fleet</Link>.
          </div>
        )}
      </PageHeader>

      {error && <Callout tone="danger">{error}</Callout>}

      {panelModel && (
        <TrackedItemsPanel
          model={panelModel}
          fleetId={fleet.id}
          name={fleet.name}
          items={items}
          selectedId={selectedId}
          onSelect={setSelectedId}
          onChanged={() => refresh()}
          onDelete={onDeleteItem}
        />
      )}

      {selected && (
        <Card className="mt-4">
          <CardHeader
            title={selected.name}
            actions={activePred?.method === "bayesian" && (
              <label className="trk-conf">
                <span>Confidence</span>
                <div style={{ width: 96 }}>
                  <Select value={confidence} onChange={setConfidence} options={CONFIDENCE_LEVELS} />
                </div>
              </label>
            )}
          />
          {selected.prediction?.method === "error" && (
            <p className="text-muted">
              Not enough data to predict yet ({selected.prediction.detail}) — add
              more measurements below.
            </p>
          )}

          {activePred?.method === "bayesian" ? (
            <ResultSummary
              stats={[
                { label: "Expected limit crossing", value: `${fmt(activePred.failure_time)}${ut}` },
                bound && { label: `Crossing, lower bound (${bound.level} one-sided)`, value: `${fmtLower(bound.lower)}${ut}` },
              ]}
            >
              {TRACKED_BASIS}
              {previewBusy && " Calculating…"}
            </ResultSummary>
          ) : (
            activePred && activePred.method !== "error" && (
              <ResultSummary stats={[{ label: LIFE_LEFT, value: rulText(activePred, unit) }]} />
            )
          )}

          <RulChart
            item={{ ...selected, prediction: activePred }}
            threshold={model?.results?.threshold}
            unit={unit}
            measurementUnit={mUnit}
          />
          {!(selected.read_only ?? selected.is_sample) && (
            <div className="row" style={{ gap: "0.6rem", alignItems: "flex-end" }}>
              <Field label="New reading — time">
                <QuantityInput label={`New reading — time${unit ? ` (${unit})` : ""}`} suffix={unit || null} value={mt} onChange={setMt} />
              </Field>
              <Field label="Measurement">
                <QuantityInput label={`Measurement${mUnit ? ` (${mUnit})` : ""}`} suffix={mUnit || null} value={my} onChange={setMy} />
              </Field>
              <button onClick={onAddMeasurement} disabled={adding || mt === "" || my === ""}>
                {adding ? "Predicting…" : "Add & re-predict"}
              </button>
            </div>
          )}
          {(selected.read_only ?? selected.is_sample) && (
            <p className="text-muted">{selected.is_sample ? "Sample items are read-only — register your own item to add measurements." : "This item is read-only in your workspace."}</p>
          )}
          {measureError && <Callout tone="danger">{measureError}</Callout>}
        </Card>
      )}
    </div>
  );
}
