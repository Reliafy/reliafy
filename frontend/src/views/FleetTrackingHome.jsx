import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import Modal from "../components/Modal.jsx";
import Select from "../components/Select.jsx";
import { listTrackedFleets, createTrackedFleet, deleteTrackedFleet, listDegradationModels } from "../api.js";
import { relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import Button from "../components/ui/Button.jsx";
import { SectionHeader, SectionList } from "../components/SectionPage.jsx";
import { PlusIcon, RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { unitInText } from "../components/unitText.js";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import { useRoles } from "../RolesProvider.jsx";
import WatchedBandsNote from "../components/WatchedBandsNote.jsx";
import { formatCount } from "../format.js";
import Callout from "../components/ui/Callout.jsx";
import Field from "../components/ui/Field.jsx";
import { TextInput } from "../components/ui/Controls.jsx";


const fmt = (v) => formatCount(v);

// Health-chip strip for one tracked fleet (mirrors the item badges).
function HealthChips({ tracking }) {
  if (!tracking) return <span className="text-muted sm">—</span>;
  const parts = [
    ["replace", tracking.replace, "danger", "replace now"],
    ["plan", tracking.plan, "warning", "plan replacement"],
    ["healthy", tracking.healthy, "success", "healthy"],
    ["monitoring", tracking.monitoring, "neutral", "monitoring"],
  ].filter(([, n]) => n > 0);
  if (!parts.length) return <span className="text-muted sm">No items yet</span>;
  return (
    <span className="chip-row">
      {parts.map(([key, n, tone, label]) => (
        <Chip key={key} tone={tone}>{n} {label}</Chip>
      ))}
    </span>
  );
}

const HELP = { guide: "degradation-modelling" };

// Risk › Condition monitoring: the items in service, tracked against a
// degradation model, a fleet per row with its live health rollup. Opening a
// row goes to that fleet's page (its items, readings and remaining life).
export default function FleetTrackingHome() {
  const navigate = useNavigate();
  const { noteUse } = useRoles();
  const [fleets, setFleets] = useState(null);
  const [models, setModels] = useState([]);
  const [error, setError] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [pickedId, setPickedId] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState(null);
  // Opened from a model page's "Track items": that model ({id, name}), so the list shows only its
  // fleets and the new-fleet dialog says what tracking is (items in service, not the fitted units).
  const [fromModel, setFromModel] = useState(null);

  const [loadError, setLoadError] = useState(null);
  const refresh = useCallback(() => {
    setLoadError(null);
    listTrackedFleets()
      .then((d) => {
        setFleets(d.fleets || []);
        // A workspace with fleets of its own uses Risk: show it in the menu.
        if ((d.fleets || []).some((f) => !f.is_sample)) noteUse("risk");
      })
      .catch(setLoadError);
  }, [noteUse]);
  useEffect(() => refresh(), [refresh]);

  const openCreate = async (presetModel = null, { fromPage = false } = {}) => {
    setFromModel(fromPage && presetModel?.id ? presetModel : null);
    setName(presetModel?.name ? `${presetModel.name} — fleet` : "");
    setPickedId(presetModel?.id || "");
    setCreateError(null);
    setModalOpen(true);
    try {
      const { models: all } = await listDegradationModels();
      setModels(all || []);
    } catch {
      setModels([]);
    }
  };

  const startTracking = async () => {
    if (!name.trim() || !pickedId) return;
    setCreating(true);
    setCreateError(null);
    try {
      const fleet = await createTrackedFleet(name.trim(), pickedId);
      noteUse("risk");
      navigate(`/risk/${fleet.id}`);
    } catch (err) {
      setCreateError(err.message);
    } finally {
      setCreating(false);
    }
  };

  const confirm = useConfirm();
  const onDelete = async (f) => {
    if (!(await confirm(deleteOrRemoveConfirm(f, "fleet", { name: itemName(f), extra: "with its tracked items" })))) return;
    try {
      await deleteTrackedFleet(f.id);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  // ?model=<degradation model id> (a model page's "Track items"): open that
  // model's fleet when it has exactly one, else a new fleet on that model.
  const [params, setParams] = useSearchParams();
  const wantedModel = params.get("model");
  useEffect(() => {
    if (!wantedModel || fleets === null) return;
    setParams({}, { replace: true });
    const on = fleets.filter((f) => f.model_id === wantedModel && !f.is_sample);
    if (on.length === 1) { navigate(`/risk/${on[0].id}`); return; }
    if (on.length > 1) { setFromModel({ id: wantedModel, name: on[0].model_name }); return; }
    listDegradationModels()
      .then(({ models: all }) => openCreate((all || []).find((m) => m.id === wantedModel) || { id: wantedModel }, { fromPage: true }))
      .catch(() => openCreate({ id: wantedModel }, { fromPage: true }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantedModel, fleets]);

  const pathOf = (id) => `/risk/${id}`;
  const newTracked = <button onClick={() => openCreate()}><PlusIcon /> New tracked fleet</button>;

  return (
    <div className="app">
      <SectionHeader
        section="risk"
        title="Condition monitoring"
        purpose="Items in service: latest condition, predicted remaining life and alarms."
        help={HELP}
        primary={newTracked}
      />

      {error && <Callout tone="danger">{error}</Callout>}
      <WatchedBandsNote />
      {fromModel && (
        <p className="text-muted">
          Showing only the fleets tracked against{" "}
          <Link to={`/models/degradation/${encodeURIComponent(fromModel.id)}`} className="evidence-link">
            {fromModel.name || "this model"}
          </Link>
          .{" "}
          <Button variant="link" onClick={() => setFromModel(null)}>Show every fleet</Button>
        </p>
      )}

      <SectionList
        loadError={loadError}
        onRetry={refresh}
        rows={fromModel && fleets ? fleets.filter((f) => f.model_id === fromModel.id) : fleets}
        noun={["tracked fleet", "tracked fleets"]}
        fields={(f) => [f.name, f.model_name]}
        help={HELP}
        empty={{
          title: "Nothing tracked yet",
          body: <>Name a fleet, pick the degradation model it runs against, and register the items you have in
            service — or <Link to="/models/degradation" className="evidence-link">fit a model</Link> first.</>,
          action: newTracked,
        }}
        head={[
          <th key="f" style={{ width: "26%" }}>Tracked fleet</th>,
          <th key="m" className="lib-opt" style={{ width: "20%" }}>Model</th>,
          <th key="i" className="lib-opt" style={{ width: 70 }}>Items</th>,
          <th key="h">Health</th>,
          <th key="n" className="lib-opt" style={{ width: 160 }}>Next predicted failure</th>,
          <th key="u" className="lib-opt">Updated</th>,
          <th key="a"><span className="sr-only">Actions</span></th>,
        ]}
        render={(f) => (
          <tr key={f.id} className="is-clickable" onClick={rowOpen(navigate, pathOf(f.id))}>
            <td>
              <div className="lib-name">
                <RowLink to={pathOf(f.id)}>{itemName(f)}</RowLink>
                {f.shared_by && <Chip title={`Shared by ${f.shared_by}`}>Shared</Chip>}
              </div>
            </td>
            <td className="text-muted sm lib-opt">
              {f.model_name
                ? itemName({ name: f.model_name, is_sample: f.is_sample || String(f.model_id).startsWith("sample-") })
                : "—"}
            </td>
            <td className="lib-n lib-opt">{f.n_items}</td>
            <td><HealthChips tracking={f.tracking} /></td>
            <td className="lib-n lib-opt">
              {f.tracking?.next_crossing != null
                ? `${fmt(f.tracking.next_crossing)}${f.unit ? ` ${unitInText(f.unit)}` : ""}`
                : "—"}
            </td>
            <td className="text-muted sm lib-opt">{relativeTime(f.updated_at || f.created_at)}</td>
            <RowActions item={f} to={pathOf(f.id)} onDelete={() => onDelete(f)} />
          </tr>
        )}
      />
      {modalOpen && (
        <Modal
          title="New tracked fleet"
          className="modal-sm"
          onClose={() => setModalOpen(false)}
          footer={
            <>
              <button className="secondary" onClick={() => setModalOpen(false)}>Cancel</button>
              <button onClick={startTracking} disabled={creating || !name.trim() || !pickedId}>
                {creating ? "Creating…" : "Start tracking"}
              </button>
            </>
          }
        >
          {createError && <Callout tone="danger">{createError}</Callout>}
          <div className="rcm-form">
            <Field label="Fleet name">
              <TextInput
                autoFocus
                value={name}
                placeholder="e.g. Sydney trucks — brake pads"
                onChange={(e) => setName(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && startTracking()}
              />
            </Field>
            <Field label="Degradation model">
              <Select
                value={pickedId}
                onChange={setPickedId}
                placeholder="Choose a model…"
                options={models.map((m) => ({
                  value: m.id,
                  label: m.name,
                  hint: `${m.path_model || ""} · threshold ${m.threshold}${m.measurement_unit ? " " + m.measurement_unit : ""}`,
                }))}
              />
            </Field>
            {fromModel && (
              <p className="text-muted">
                Nothing is tracked against this model yet. A fleet holds the items in service now, with their
                latest readings; the units the model was fitted on, each with the time it reaches the threshold,
                are under Crossing times on{" "}
                <Link to={`/models/degradation/${encodeURIComponent(fromModel.id)}?tab=data`} className="evidence-link"
                      onClick={() => setModalOpen(false)}>
                  the model's Data tab
                </Link>
                .
              </p>
            )}
            <p className="text-muted">
              One model can back any number of fleets. Don't have a model yet?{" "}
              <Link to="/models/degradation" className="evidence-link" onClick={() => setModalOpen(false)}>
                Fit a degradation model
              </Link>{" "}
              from your inspection history first.
            </p>
          </div>
        </Modal>
      )}
    </div>
  );
}
