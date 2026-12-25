import { Fragment, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import LoadFailed from "../components/LoadFailed.jsx";
import {
  createMaintenancePosition,
  getMaintenanceItem,
  getMaintenanceTree,
  listMaintenanceLocations,
  moveMaintenanceItem,
  placeMaintenanceItem,
  undeleteMaintenanceItem,
  updateMaintenanceItem,
} from "../api.js";
import { useDeleteItem } from "../components/DeleteItem.jsx";
import { deletedBanner } from "../itemDelete.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import MaintenancePhotos from "../components/MaintenancePhotos.jsx";
import { DocumentsCard, Field, LocationPicker, NotesCard, PositionPicker, RoughDateField, fmtDate, fmtDated, roughDate, today } from "../components/MaintenanceParts.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import { positionChoices } from "../positionChoices.js";
import { useCmms } from "../RolesProvider.jsx";
import { costText, costValue, roughDateValue } from "../maintenanceFields.js";
import { itemWhere } from "../maintenanceLocations.js";
import { explorerPath } from "../assetTree.js";
import { EXPLORER_LABEL, EXPLORER_PATH } from "../navigation.js";
import { TasksCard, WorkOrdersCard } from "../components/MaintenanceTasks.jsx";
import { MeasurementsCard } from "./MaintenancePosition.jsx";
import { ItemKindCard, useKinds } from "../components/MaintenanceItemClasses.jsx";
import { ConditionsCard } from "../components/MaintenanceConditions.jsx";
import { ItemPartStructureCard } from "../components/MaintenanceStructure.jsx";
import PhoneAsset from "../components/PhoneAsset.jsx";
import ReportProblem from "../components/ReportProblem.jsx";
import { labelsPath } from "../labels.js";
import "./Maintenance.css";
import "./MaintenanceProducts.css";
import { nameMissing } from "../maintenanceText.js";
import { PageTitle } from "../components/usePageTitle.js";
import { itemTreePath, productPath } from "../products.js";
import { DateInput } from "../components/ui/DateTimeInput.jsx";
import Loading from "../components/ui/Loading.jsx";
import { Checkbox, TextArea, TextInput } from "../components/ui/Controls.jsx";
import Panel from "../components/Panel.jsx";
import { FailedLine } from "../components/ReportedFailure.jsx";
import { TreeCapNotice, useTreeFull } from "../components/StorageCap.jsx";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";

const ITEM_DATES = [
  { key: "purchase_date", label: "Bought" },
  { key: "in_service_date", label: "In service since" },
  { key: "manufacture_date", label: "Made" },
];

// One physical item: its details and nameplate, where it is and has been, its
// own positions, its photos, and its own tasks (they follow it wherever it goes),
// work orders and measurements.
export default function MaintenanceItem() {
  const treeOnly = useViewOnly({ tree: true });
  // With the tree and failure reports alone (RolesProvider useCmms): its details, notes, where it has
  // been and the positions inside it; no classes, conditions, documents, photos, tasks or measurements.
  const cmms = useCmms();
  const { id } = useParams();
  const navigate = useNavigate();
  const deleteItem = useDeleteItem();
  const [item, setItem] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null);

  const refresh = useCallback(() => {
    getMaintenanceItem(id).then(setItem).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => refresh(), [refresh]);
  const [restoring, setRestoring] = useState(false);
  const restore = async () => {
    setRestoring(true);
    try {
      setItem(await undeleteMaintenanceItem(id));
      setError(null);
    } catch (e) {
      setError(`Couldn't restore it: ${e.message}`);
    }
    setRestoring(false);
  };

  if (error && !item) return <div className="app"><LoadFailed header onRetry={() => { setError(null); refresh(); }} error={error} notFound="Item not found." to={EXPLORER_PATH} label="Open the Explorer" /></div>;
  if (!item) return <div className="app"><Loading card /></div>;

  const plate = Object.entries(item.nameplate || {});
  const where = itemWhere(item, fmtDate);
  // Where it's fitted now, when a failure report says it has failed there.
  const now = (item.history || []).find((h) => !h.to && h.failed)?.failed;
  return (
    <div className="app">
      <PageTitle name={item?.name} />
      <PageHeader
        // An item's page is under Assets; one built from a product names it, and its tree.
        crumbs={[{ label: "Assets", to: "/asset-register" },
          item.product ? { label: item.product.name, to: productPath(item.product.id, "items") }
            // In the Explorer: the position it's fitted to, else where it's kept.
            : { label: EXPLORER_LABEL, to: item.fitted_to ? explorerPath("positions", { sel: item.fitted_to.id })
              : explorerPath(item.location ? "locations" : "positions", { sel: item.id }) }]}
        title={item.name}
        meta={[item.manufacturer, item.model, item.serial && `serial ${item.serial}`].filter(Boolean).join(" · ") || "Item"}
        id={item.id}
        actions={item.retired ? null : (
          <>
            {/* A fitted item is where its position is: only an item that isn't fitted is placed. */}
            {item.product?.top_position_id && <Link className="pp-tree-link" to={itemTreePath(item.product.top_position_id)}>Its tree</Link>}
            {!item.fitted_to && <button disabled={!!treeOnly} className="secondary" onClick={() => setModal("place")}>Place at a location</button>}
            <button disabled={!!treeOnly} className="secondary" onClick={() => setModal("move")}>Move to a position</button>
            <button disabled={!!treeOnly} className="secondary" onClick={() => setModal("more")}>Dates, cost and warranty</button>
            <ReportProblem desktop on={item} />
          </>
        )}
        primary={item.retired ? <button onClick={restore} disabled={!!treeOnly || restoring}>{restoring ? "Restoring…" : "Restore"}</button>
          : <button disabled={!!treeOnly} onClick={() => setModal("edit")}>Edit details</button>}
        // Delete… (last in the menu): the item is retired, its history kept; a built item takes its tree.
        menu={item.retired || treeOnly ? null : (<>
          <button type="button" className="ovm-item" onClick={() => navigate(labelsPath({ item: item.id }))}>Print a label…</button>
          <button type="button" className="ovm-item danger" onClick={async () => {
            if (await deleteItem(item)) { refresh(); window.scrollTo?.(0, 0); }
          }}>Delete…</button>
        </>)}
      />
      <ViewOnlyNote report={!item.retired} />
      {!item.retired && <PhoneAsset on={item} view={item} onChanged={refresh} />}
      {error && <Callout tone="danger">{error}</Callout>}
      {/* The record as one Panel at page width: its parts as Panel sections (Panel.jsx). */}
      <Panel mode="inline" bare className="maint-record" ariaLabel={`${item.name}: the item`}>
      {item.retired && (
        <Panel.Section label="Deleted">
          <p className="field-warning" role="status">{deletedBanner(item, fmtDate)}</p>
          <p className="text-muted">Restore brings it back{item.product ? ", with its tree if that went with it" : ""}. It isn't fitted anywhere until you fit or place it.</p>
        </Panel.Section>
      )}

      <Panel.Section title="Details" headingLevel={2} page>
        <dl className="maint-plate">
          <dt>Fitted to</dt>
          <dd>{item.fitted_to ? <Link to={`/asset-register/positions/${item.fitted_to.id}`}>{item.fitted_to.name}</Link> : "Not fitted"}
            {now && <span className="maint-overdue"> · <FailedLine row={now} positionId={item.fitted_to?.id} /></span>}</dd>
          {/* #1011: a life model is the position's (the job it does), not the item's: said where people look. */}
          {cmms && <><dt>Life model and costs</dt>
          <dd>{item.fitted_to ? <>
            On its position, {item.fitted_to.name}, so whatever is fitted there takes them.{" "}
            <Link to={explorerPath("positions", { sel: item.fitted_to.id, tab: "models" })}>Open its life model</Link>
          </> : <span className="text-muted">Kept on a position: fitted, it takes that position&apos;s life model and its class&apos;s costs.</span>}</dd></>}
          <dt>Location</dt>
          <dd>
            {where.locationId ? <Link to={`/asset-register/locations/${where.locationId}`}>{where.label}</Link> : where.label || "—"}
            {where.note && <span className="text-muted"> · {where.note}</span>}
          </dd>
          {item.part_number && <><dt>Part number</dt><dd>{item.part_number}</dd></>}
          {ITEM_DATES.filter((d) => item[d.key]).map((d) => (
            <Fragment key={d.key}>
              <dt>{d.label}</dt>
              <dd>{fmtDated(item[d.key].date, item[d.key].precision)}
                {item[d.key].source && <span className="text-muted"> ({item[d.key].source})</span>}</dd>
            </Fragment>
          ))}
          {(item.replacement_cost || item.class_replacement_cost) && <>
            <dt>Replacement cost</dt>
            <dd>{item.replacement_cost ? costText(item.replacement_cost, fmtDate) : <>
              {costText(item.class_replacement_cost, fmtDate)}
              <span className="text-muted"> (the {item.class_replacement_cost.position_class} default)</span></>}</dd>
          </>}
          {item.warranty && <>
            <dt>Warranty</dt>
            <dd>
              <span className={item.warranty.registration_overdue ? "maint-overdue" : undefined}>{item.warranty.summary}</span>
              {item.warranty.coverage && <div className="text-muted">Covers: {item.warranty.coverage}</div>}
              {item.warranty.terms && <div className="text-muted" style={{ whiteSpace: "pre-wrap" }}>{item.warranty.terms}</div>}
            </dd>
          </>}
          {plate.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}
        </dl>
        {plate.length === 0 && (
          <EmptyState inline>{cmms ? "No nameplate details yet. Add a photo of the nameplate and ask Claude to read it, or edit them here."
            : "No nameplate details yet. Add them under Edit details."}</EmptyState>
        )}
      </Panel.Section>

      {cmms && <>
        <ItemKind item={item} onChanged={setItem} />
        <ItemPartStructureCard part={item.part} />

        <ConditionsCard target={{ id: item.id, name: item.name, kind: "Item" }} view={item} onChanged={refresh}
                        emptyText={`Nothing recorded. Fitted, ${item.name} takes its position's conditions; in a store, the store's. Add what applies to this item itself.`} />
      </>}

      <NotesCard notes={item.notes} history={item.note_history}
                 onAppend={async (text) => setItem(await updateMaintenanceItem(item.id, { append_note: text }))} />
      {cmms && <>
        <DocumentsCard documents={item.documents} target={{ target_id: item.id }} onChanged={refresh} />

        <MaintenancePhotos title="Photos" targetId={item.id} targetKind="Item" targetName={item.name} photos={item.photos} onChanged={refresh}
                           related={[item.fitted_to && { ...item.fitted_to, kind: "Position" },
                             item.location && { ...item.location, kind: "Location" }]} />

        <TasksCard subject={{ kind: "item", id: item.id, name: item.name }} tasks={item.tasks || []}
                   counters={(item.measurements || []).filter((mp) => mp.kind === "counter")} onChanged={refresh}
                   emptyText={"No tasks on this item. Add one that follows this serial number wherever it goes: a statutory "
                     + "inspection or certificate, a calibration, warranty servicing, an overhaul every so many hours, or "
                     + "preserving it while it's a spare. Work on the job it does belongs on its position."} />
        <WorkOrdersCard workOrders={item.work_orders || []} />
        <MeasurementsCard measurements={item.measurements || []} target={{ kind: "item", id: item.id }} onChanged={refresh}
                          tree={item.product?.top_position_id ? itemTreePath(item.product.top_position_id) : null} />
      </>}

      <Panel.Section title="Where it has been" headingLevel={2} page>
        {item.history.length === 0 ? <EmptyState inline>Never fitted.</EmptyState> : (
          <table className="table">
            <thead><tr><th>Position</th><th>In</th><th>Out</th><th>Outcome</th></tr></thead>
            <tbody>
              {item.history.map((h) => (
                <tr key={h.id}>
                  <td>{h.position && <Link to={`/asset-register/positions/${h.position.id}`}>{h.position.name}</Link>}</td>
                  <td className="text-muted sm">{fmtDated(h.from, h.from_precision)}</td>
                  <td className="text-muted sm">{h.to ? fmtDated(h.to, h.to_precision) : "still fitted"}</td>
                  <td className="text-muted sm">{h.failed ? <FailedLine row={h.failed} positionId={h.position?.id} /> : h.end_reason === "failure"
                    ? `failed${h.failure_mode ? `: ${h.failure_mode.text}` : ""}` : h.end_reason || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel.Section>

      <Panel.Section title="Positions inside it" headingLevel={2} page aside={<><button disabled={!!treeOnly} className="secondary" onClick={() => setModal("child")}>Add a position inside it</button></>}>
        {item.positions.length === 0 ? (
          <EmptyState inline>None. For parts that travel with this item (an engine's turbos), add positions here.</EmptyState>
        ) : (
          <ul className="maint-list">
            {item.positions.map((p) => (
              <li key={p.id}>
                <Link to={`/asset-register/positions/${p.id}`}>{p.name}</Link>
                <span className="text-muted"> · {p.item ? p.item.name : "nothing fitted"}</span>
              </li>
            ))}
          </ul>
        )}
      </Panel.Section>

      {modal === "edit" && <EditItemModal item={item} onClose={() => setModal(null)} onDone={(d) => { setItem(d); setModal(null); }} />}
      {modal === "more" && <DetailsModal item={item} onClose={() => setModal(null)} onDone={(d) => { setItem(d); setModal(null); }} />}
      {modal === "move" && <MoveModal item={item} onClose={() => setModal(null)} onDone={(d) => { setItem(d); setModal(null); }} />}
      {modal === "place" && <PlaceModal item={item} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "child" && (
        <ChildModal item={item} onClose={() => setModal(null)} onDone={(p) => navigate(`/asset-register/positions/${p.id}`)} />
      )}
      </Panel>
    </div>
  );
}

// What kind of thing it is: the classes and makers are read only where the card is shown.
function ItemKind({ item, onChanged }) {
  const [kinds] = useKinds();
  return <ItemKindCard item={item} kinds={kinds} onChanged={onChanged} />;
}

function EditItemModal({ item, onClose, onDone }) {
  const [f, setF] = useState({
    name: item.name, manufacturer: item.manufacturer || "", model: item.model || "", serial: item.serial || "",
    part_number: item.part_number || "", notes: item.notes || "",
  });
  const [plate, setPlate] = useState(Object.entries(item.nameplate || {}).map(([k, v]) => ({ k, v })));
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async () => {
    const nameplate = {};
    for (const key of Object.keys(item.nameplate || {})) nameplate[key] = "";  // cleared unless kept below
    for (const { k, v } of plate) if (k.trim()) nameplate[k.trim()] = v;
    onDone(await updateMaintenanceItem(item.id, { ...f, nameplate }));
  };
  return (
    <FormModal title="Edit item" submitLabel="Save" canSubmit={!nameMissing(f.name)} missing={nameMissing(f.name, "the item", "save it")} onClose={onClose} onSubmit={submit}>
      <Field label="Name" text={f.name} hint="put the detail in the notes"><TextInput value={f.name} onChange={set("name")} /></Field>
      <Field label="Manufacturer"><TextInput value={f.manufacturer} onChange={set("manufacturer")} /></Field>
      <Field label="Model"><TextInput value={f.model} onChange={set("model")} /></Field>
      <Field label="Serial"><TextInput value={f.serial} onChange={set("serial")} /></Field>
      <Field label="Part number"><TextInput value={f.part_number} onChange={set("part_number")} /></Field>
      <Field label="Nameplate fields" as="fieldset">
        {plate.map((row, i) => (
          <div key={i} className="maint-row mt-1">
            <TextInput aria-label={`Nameplate field ${i + 1}: name`} placeholder="e.g. Capacity" value={row.k}
                   onChange={(e) => setPlate(plate.map((r, j) => (j === i ? { ...r, k: e.target.value } : r)))} />
            <TextInput aria-label={`Nameplate field ${i + 1}: value`} placeholder="e.g. 315 L" value={row.v}
                   onChange={(e) => setPlate(plate.map((r, j) => (j === i ? { ...r, v: e.target.value } : r)))} />
            <button className="secondary" onClick={() => setPlate(plate.filter((_, j) => j !== i))}>Remove</button>
          </div>
        ))}
        <button className="secondary mt-2" onClick={() => setPlate([...plate, { k: "", v: "" }])}>
          Add a field
        </button>
      </Field>
      <Field label="Notes (to add a line instead, use Add note; earlier versions are kept)">
        <TextArea rows={4} value={f.notes} onChange={set("notes")} />
      </Field>
    </FormModal>
  );
}

// Dates (each with how well it's known and where it came from), replacement cost
// and warranty: fields, not notes.
function DetailsModal({ item, onClose, onDone }) {
  const [dates, setDates] = useState(Object.fromEntries(ITEM_DATES.map(({ key }) => [key, {
    ...roughDate(item[key]?.date, item[key]?.precision), source: item[key]?.source || "",
  }])));
  const rc = item.replacement_cost || {};
  const [cost, setCost] = useState({ amount: rc.amount ?? "", currency: rc.currency || "", source: rc.source || "", as_of: rc.as_of || "" });
  const w = item.warranty || {};
  const [warranty, setWarranty] = useState({
    ends_on: w.ends_on || "", terms: w.terms || "", coverage: w.coverage || "",
    registration_required: !!w.registration_required, registered: !!w.registered, register_by: w.register_by || "",
  });
  const submit = async () => {
    const body = {};
    for (const { key } of ITEM_DATES) {
      const d = dates[key];
      const text = roughDateValue(d.text, d.precision);
      body[key] = text ? { date: text, precision: d.precision, source: d.source } : null;
    }
    body.replacement_cost = costValue(cost);
    body.warranty = warranty.ends_on ? { ...warranty, register_by: warranty.register_by || null } : null;
    onDone(await updateMaintenanceItem(item.id, body));
  };
  const setW = (k) => (e) => setWarranty({ ...warranty, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  return (
    <FormModal title={`${item.name}: dates, cost and warranty`} submitLabel="Save" onClose={onClose} onSubmit={submit}>
      <p className="text-muted">Known only roughly? Say so (a year, a month, or an estimate) rather than guessing a day.</p>
      {ITEM_DATES.map(({ key, label }) => (
        <div key={key}>
          <RoughDateField label={label} value={dates[key]} max={today()}
                          onChange={(v) => setDates({ ...dates, [key]: { ...dates[key], ...v } })} />
          <Field label="Where that came from" optional>
            <TextInput value={dates[key].source} placeholder="e.g. receipt, serial date code, owner's estimate"
                   onChange={(e) => setDates({ ...dates, [key]: { ...dates[key], source: e.target.value } })} />
          </Field>
        </div>
      ))}
      <Field label="Replacement cost" as="fieldset">
        <div className="maint-row mt-0">
          <TextInput type="number" inputMode="decimal" min="0" step="any" value={cost.amount} placeholder="amount" aria-label="Amount"
                 onChange={(e) => setCost({ ...cost, amount: e.target.value })} style={{ width: "8rem" }} />
          <TextInput value={cost.currency} placeholder="AUD" maxLength={3} style={{ width: "5rem" }} aria-label="Currency"
                 onChange={(e) => setCost({ ...cost, currency: e.target.value.toUpperCase() })} />
        </div>
      </Field>
      <Field label="Cost source" optional><TextInput value={cost.source} placeholder="e.g. supplier quote"
             onChange={(e) => setCost({ ...cost, source: e.target.value })} /></Field>
      <Field label="Price as of"><DateInput value={cost.as_of} max={today()}
             onChange={(e) => setCost({ ...cost, as_of: e.target.value })} /></Field>
      <Field label="Warranty ends on (blank: no warranty)"><DateInput value={warranty.ends_on} onChange={setW("ends_on")} /></Field>
      {warranty.ends_on && <>
        <Field label="What it covers"><TextInput value={warranty.coverage} placeholder="e.g. parts and labour, compressor 5 years"
               onChange={setW("coverage")} /></Field>
        <Field label="Terms"><TextArea rows={2} value={warranty.terms} onChange={setW("terms")} /></Field>
        <Checkbox checked={warranty.registration_required} onChange={setW("registration_required")} label="It must be registered" />
        {warranty.registration_required && <>
          <Checkbox checked={warranty.registered} onChange={setW("registered")} label="Registered" />
          {!warranty.registered && <Field label="Register by"><DateInput value={warranty.register_by} onChange={setW("register_by")} /></Field>}
        </>}
      </>}
    </FormModal>
  );
}

function MoveModal({ item, onClose, onDone }) {
  const [positions, setPositions] = useState([]);
  const [to, setTo] = useState(null);
  const [on, setOn] = useState(today());
  useEffect(() => {
    getMaintenanceTree().then((d) => setPositions(positionChoices(d.positions))).catch(() => {});
  }, []);
  return (
    <FormModal title={`Move ${item.name}`} submitLabel="Move" canSubmit={!!to} missing={to ? null : "Choose the position it goes to."} onClose={onClose}
               onSubmit={async () => onDone(await moveMaintenanceItem(item.id, to, on))}>
      <p className="text-muted">
        {item.fitted_to ? `It comes out of ${item.fitted_to.name} (a planned removal) and goes in here.` : "It goes in here."}
        {" "}The position must be empty.
      </p>
      <Field label="To position"><PositionPicker positions={positions} value={to} onChange={setTo} emptyLabel="Choose…" /></Field>
      <Field label="On"><DateInput value={on} onChange={(e) => setOn(e.target.value)} /></Field>
    </FormModal>
  );
}

function PlaceModal({ item, onClose, onDone }) {
  const [locations, setLocations] = useState(null);
  const [to, setTo] = useState("");
  useEffect(() => {
    listMaintenanceLocations().then((d) => setLocations(d.locations || [])).catch(() => setLocations([]));
  }, []);
  return (
    <FormModal title={`Where is ${item.name}?`} submitLabel="Save" canSubmit={!!to} missing={to ? null : locations?.length === 0 ? "Add a location first, under Locations." : "Choose where it is."} onClose={onClose}
               onSubmit={async () => onDone(await placeMaintenanceItem(item.id, to))}>
      <p className="text-muted">For an item that isn't fitted: a spare in a store, or one away for repair.</p>
      <Field label="Location">
        <LocationPicker locations={locations} value={to} onChange={(v) => setTo(v || "")}
                        emptyLabel={locations?.length === 0 ? "No locations yet: add one under Locations" : "Choose…"} />
      </Field>
    </FormModal>
  );
}

function ChildModal({ item, onClose, onDone }) {
  const [name, setName] = useState("");
  const full = useTreeFull();
  return (
    <FormModal title={`A position inside ${item.name}`} submitLabel="Create" canSubmit={!full.why && !nameMissing(name)} missing={full.why || nameMissing(name, "the position")} onClose={onClose}
               onSubmit={async () => onDone(await createMaintenancePosition({ name, parent_id: item.id }))}>
      <TreeCapNotice hit={full.hit} />
      <p className="text-muted">It travels with {item.name}: whatever is fitted to it goes where the item goes.</p>
      <Field label="Name" text={name}><TextInput autoFocus value={name} placeholder="e.g. Turbo 1" onChange={(e) => setName(e.target.value)} /></Field>
    </FormModal>
  );
}
