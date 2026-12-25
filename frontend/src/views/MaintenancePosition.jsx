import { useCallback, useEffect, useState } from "react";
import RedundancyAsk from "../components/RedundancyAsk.jsx";
import { arrangementsFrom, askProblem } from "../redundancyAsk.js";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import LoadFailed from "../components/LoadFailed.jsx";
import {
  addFailureMode,
  addPastFitment,
  fitMaintenanceItem,
  listMaintenanceItems,
  mergeFailureMode,
  updateFailureMode,
  getMaintenanceOverview,
  getMaintenancePosition,
  getMaintenanceTree,
  listMaintenanceLocations,
  listPositionModels,
  addMeasurementPoint,
  addItemMeasurementPoint,
  recordMeasurementReading,
  connectPositions,
  createRedundancyGroup,
  disconnectPositions,
  generatePositionRbd,
  getPositionImpact,
  retireRedundancyGroup,
  setGroupDuty,
  correctMaintenanceFitment,
  removeMaintenanceItem,
  updateMaintenancePosition,
  voidMaintenanceFitment,
  removePositionPart,
} from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import { ShowMe } from "../components/SectionPage.jsx";
import ClampLines from "../components/ui/ClampLines.jsx";
import NewWorkOrderModal from "../components/NewWorkOrderModal.jsx";
import { PlusIcon, RowActions, RowLink, RowMore, rowOpen } from "../components/LibRows.jsx";
import { rowOpenProps } from "../rowLinks.js";
import { DocumentsCard, FailureModePicker, Field, LifeTable, LocationPicker, OUTCOME_LABELS, PositionPicker, RoughDateField, flatten, fmtDate, fmtDated, roughDate, today } from "../components/MaintenanceParts.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import { failureModeBody, failureModeMissing } from "../maintenanceModes.js";
import { positionChoices } from "../positionChoices.js";
import { roughDateValue } from "../maintenanceFields.js";
import { deviceClockDiffers, shouldSuggestTimeZone, workspaceClock, workspaceMoment, workspaceTimeZone, workspaceZoneName } from "../workspaceDate.js";
import { NewPositionModal, TimeZoneNudge } from "./MaintenanceHome.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import Modal from "../components/Modal.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { liveReadings, readingSavedAs, readingTimeFor, readingWhen, readingWhere } from "../maintenanceReadings.js";
import ReadingsTable from "../components/ReadingsTable.jsx";
import { READINGS_INTRO, readingValueText } from "../measuringPoint.js";
import { pointPagePath } from "../measurementsTab.js";
import MaintenancePhotos from "../components/MaintenancePhotos.jsx";
import { PartEntryModal } from "../components/PartForms.jsx";
import { roleLabel, stockText } from "../maintenanceSpares.js";
import { TasksCard } from "../components/MaintenanceTasks.jsx";
import { ConditionsCard, ConnectionConditions } from "../components/MaintenanceConditions.jsx";
import "./Maintenance.css";
import { DESCRIPTION_HINT, lengthMissing, nameMissing } from "../maintenanceText.js";
import { PageTitle } from "../components/usePageTitle.js";
import { productPath } from "../products.js";
import { fitInsideNote } from "../fittingRequest.js";
import { useDeleteTree } from "../components/DeleteTree.jsx";
import RestartDialog from "../components/RestartDialog.jsx";
import { meterReading } from "../restarts.js";
import { explorerPath } from "../assetTree.js";
import { ASSETS_LIST_PATH } from "../maintenanceAssets.js";
import { NO_PARTS_TEXT, partsCatalogueLinked, partsPath } from "../redirects.js";
import { classLabel, isDesignClass } from "../positionClass.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useCmms } from "../RolesProvider.jsx";
import { DateInput, TimeInput } from "../components/ui/DateTimeInput.jsx";
import Loading from "../components/ui/Loading.jsx";
import { Checkbox, Select, TextInput } from "../components/ui/Controls.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import { COUNTER_UNITS, UNIT_LABELS } from "../lifeUnits.js";
import { typedNumber } from "../typedNumber.js";
import { counterName, firstReading, startUnit } from "../addCounter.js";
import Panel from "../components/Panel.jsx";
import { FailedLine, OpenReports } from "../components/ReportedFailure.jsx";
import { TreeCapNotice, useTreeFull } from "../components/StorageCap.jsx";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";
import PhoneAsset from "../components/PhoneAsset.jsx";
import ReportProblem from "../components/ReportProblem.jsx";
import { labelsPath } from "../labels.js";

// One position: what's fitted, its failure modes and tasks (from RCM or added
// here), its work orders, and the life data its fitments give.
export default function MaintenancePosition() {
  const viewOnly = useViewOnly();
  const treeOnly = useViewOnly({ tree: true });
  // With the tree and failure reports alone (RolesProvider useCmms): what's fitted, where it is, its
  // failure modes and its lives; no tasks, parts, measurements, connections, photos or documents.
  const cmms = useCmms();
  // Work management off (workManagement.js): no work orders here; history comes from fitments.
  const workOrders = useWorkManagementOn() && cmms;
  const { id } = useParams();
  const navigate = useNavigate();
  const deleteTree = useDeleteTree();
  const [p, setP] = useState(null);
  const [error, setError] = useState(null);
  const [modal, setModal] = useState(null);
  const [positions, setPositions] = useState(null);

  const refresh = useCallback(() => {
    getMaintenancePosition(id).then(setP).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => refresh(), [refresh]);

  const openChild = () => {
    setPositions(null);
    getMaintenanceTree().then((d) => setPositions(positionChoices(d.positions))).catch(() => {});
    setModal("child");
  };

  if (error && !p) return <div className="app"><LoadFailed header onRetry={() => { setError(null); refresh(); }} error={error} notFound="Position not found." to="/asset-register" label="See all assets" /></div>;
  if (!p) return <div className="app"><Loading card /></div>;

  // The item fitted now, when a failure report says it has failed.
  const failure = (p.life_data || []).find((x) => !x.to && x.report);

  return (
    <div className="app">
      <PageTitle name={p?.name} />
      <PageHeader
        crumbs={[{ label: "Assets", to: "/asset-register" }, ...p.path.map((a) => ({
          label: a.name, to: a.kind === "Item" ? `/asset-register/items/${a.id}` : `/asset-register/positions/${a.id}` }))]}
        title={p.name}
        meta={[p.tag, classLabel(p)].filter(Boolean).join(" · ") || "Position"}
        id={p.id}
        menu={treeOnly ? null : (
          <>
            <button className="ovm-item" onClick={() => setModal("edit")}>Edit position</button>
            {!p.in_design && <button className="ovm-item" onClick={() => navigate(labelsPath({ inside: p.id, only: true }))}>Print a label…</button>}
            {cmms && !viewOnly && !p.in_design && <button className="ovm-item" onClick={() => setModal("restart")}>Restart everything here…</button>}
            <button className="ovm-item danger" onClick={async () => {
              // Gone from the tree with everything inside it: the Explorer shows the toast with Undo.
              const done = await deleteTree({ kind: "position", id: p.id, name: p.name });
              if (done) navigate(ASSETS_LIST_PATH, { state: { deleted: done.toast } });
            }}>Delete…</button>
          </>
        )}
        actions={
          <>
            {/* Back to the tree, this position picked (its tabs: RCM, Modelling, Failure reports…). */}
            <button className="secondary" onClick={() => navigate(explorerPath("positions", { root: p.asset || null, sel: p.id }))}>Open in the Explorer</button>
            <button disabled={!!treeOnly} className="secondary" onClick={openChild}><PlusIcon /> Position inside</button>
            {!p.in_design && <ReportProblem desktop on={p} />}
          </>
        }
        primary={workOrders ? <button disabled={!!viewOnly} onClick={() => setModal("wo")}>New work order</button> : null}
      >
        {/* A long description folds to three lines, with Show all: the actions stay near the top. */}
        {p.description && <ClampLines text={p.description} lines={3} what="the description" className="ph-desc" />}
      </PageHeader>
      <ViewOnlyNote report={!p.in_design} />
      {!p.in_design && <PhoneAsset on={p} view={p} onChanged={refresh} />}
      {error && <Callout tone="danger">{error}</Callout>}
      {/* The record as one Panel at page width: its parts as Panel sections (Panel.jsx). */}
      <Panel mode="inline" bare className="maint-record" ariaLabel={`${p.name}: the position`}>

      <Panel.Section title="Fitted" headingLevel={2} page aside={<>{p.fitted ? (
            <button disabled={!!treeOnly} className="secondary" onClick={() => setModal("remove")}>Remove</button>
          ) : p.in_design ? (
            // A product's design: nothing is fitted here; its items are built from it.
            <Link to={productPath(p.in_design.id, "items")}>The items built from {p.in_design.name}</Link>
          ) : (
            <button disabled={!!treeOnly} className="secondary" onClick={() => setModal("fit")}>Fit an item</button>
          )}</>}>
        {p.fitted ? (
          <p>
            <strong>{p.fitted.item ? <Link to={`/asset-register/items/${p.fitted.item.id}`}>{p.fitted.item.name}</Link> : "?"}</strong>
            {p.fitted.item?.serial && <span className="text-muted"> · serial {p.fitted.item.serial}</span>}
            <span className="text-muted"> · since {fmtDated(p.fitted.from, p.fitted.from_precision)}</span>
            {failure && <span className="maint-overdue"> · <FailedLine row={failure} positionId={p.id} /></span>}
          </p>
        ) : (
          <EmptyState inline>Nothing fitted. Fit the item doing this job, with the date it went in.</EmptyState>
        )}
        {p.open_failure_reports?.length > 0 && (
          <>
            <p className="text-muted m-0">{p.failure_reports.open === 1 ? "Open failure report" : "Open failure reports"}</p>
            <OpenReports reports={p.open_failure_reports} open={p.failure_reports.open} positionId={p.id} />
          </>
        )}
      </Panel.Section>

      <Panel.Section title="Location" headingLevel={2} page aside={<><button disabled={!!treeOnly} className="secondary" onClick={() => setModal("location")}>
            {p.location && !p.location.inherited ? "Change" : "Set location"}
          </button></>}>
        {p.location ? (
          <p>
            <Link to={`/asset-register/locations/${p.location.id}`}>{p.location.display}</Link>
            {p.location.inherited && p.location.inherited_from && (
              <span className="text-muted">
                {" · "}{p.location.inherited_from.kind === "Item" ? "from " : "inherited from "}
                <Link to={`/asset-register/${p.location.inherited_from.kind === "Item" ? "items" : "positions"}/${p.location.inherited_from.id}`}>
                  {p.location.inherited_from.name}</Link>
                {p.location.inherited_from.kind === "Item" ? ", the item it's inside" : ""}
              </span>
            )}
          </p>
        ) : (
          <EmptyState inline>Not set. Say where this position physically is: the positions inside it, and whatever is
            fitted, are there too unless they say otherwise.</EmptyState>
        )}
      </Panel.Section>

      {cmms && <>
        <ConditionsCard target={{ id: p.id, name: p.name, kind: "Position" }} view={p} onChanged={refresh} />

        {p.fitted?.item && (
          <MaintenancePhotos title={`Photos of the ${p.fitted.item.name}`} targetId={p.fitted.item.id} targetKind="Item"
                             targetName={p.fitted.item.name} photos={p.item_photos} onChanged={refresh}
                             related={[{ id: p.id, kind: "Position", name: p.name },
                               p.location && { ...p.location, kind: "Location" }]} />
        )}
        <MaintenancePhotos title={p.fitted?.item ? `Photos of the ${p.name} position` : "Photos"} targetId={p.id} targetKind="Position"
                           targetName={p.name} photos={p.photos} onChanged={refresh}
                           related={[p.location && { ...p.location, kind: "Location" },
                             p.fitted?.item && { ...p.fitted.item, kind: "Item" }]} />
        <DocumentsCard documents={p.documents} target={{ target_id: p.id }} onChanged={refresh}
                       title={p.fitted?.item ? `Documents for the ${p.name} position` : "Documents"} />
      </>}
      {p.coordinates && (
        <p className="text-muted">
          Location: {p.coordinates.lat}, {p.coordinates.lon}
          {p.coordinates.source === "photo" ? " (from a photo)" : ""}
        </p>
      )}

      {cmms && <>
        <PartsListCard p={p} onChanged={refresh} />

        <TasksCard subject={{ kind: "position", id: p.id, name: p.name }} tasks={p.tasks} itemTasks={p.item_tasks || []}
                   modes={p.failure_modes} counters={p.measurements.filter((mp) => mp.kind === "counter")}
                   onChanged={refresh}
                   emptyText="No scheduled tasks on this position itself. Add one (from the maker's manual, a regulation or your own practice), or decide the position's failure modes on the Explorer's RCM tab: a decision with an interval schedules its task." />

        <MeasurementsCard measurements={p.measurements} target={{ kind: "position", id: p.id }} onChanged={refresh} />

        <ConnectionsCard p={p} onChanged={refresh} />
      </>}

      {workOrders && <Panel.Section title="Work orders" headingLevel={2} page>
        {p.work_orders.length === 0 ? (
          <EmptyState inline>None yet.</EmptyState>
        ) : (
          <div className="maint-scroll"><table className="table">
            <thead><tr><th>#</th><th>Title</th><th>Type</th><th>Trade</th><th>Status</th><th>Opened</th><th>Closed</th></tr></thead>
            <tbody>
              {p.work_orders.map((w) => (
                <tr key={w.id} className="is-clickable" onClick={rowOpen(navigate, `/maintenance/work-orders/${w.id}`)}>
                  <td>{w.number}</td>
                  <td><RowLink to={`/maintenance/work-orders/${w.id}`}>{w.title}</RowLink>{w.under_warranty && <> <span className="maint-badge">warranty</span></>}</td>
                  <td>{w.type}</td><td className="text-muted sm">{w.trade || "—"}</td><td>{w.status}</td>
                  <td className="text-muted sm">{fmtDate(w.opened)}</td><td className="text-muted sm">{fmtDate(w.closed)}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </Panel.Section>}

      <Panel.Section title="Failure modes" headingLevel={2} page aside={<><button disabled={!!treeOnly} className="secondary" onClick={() => setModal({ mode: {} })}><PlusIcon /> Add failure mode</button></>}>
        {p.failure_modes.length === 0 ? (
          <EmptyState inline>None yet. They are added here or on the Explorer's {cmms ? "RCM" : "FME(C)A"} tab, or are recorded when
            something fails.</EmptyState>
        ) : (
          <div className="maint-scroll"><table className="table">
            <thead><tr><th>Failure mode</th><th>Functional failure</th><th>Consequence</th>{cmms && <th>Decision</th>}<th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {p.failure_modes.map((m) => (
                <tr key={m.id} {...(treeOnly ? {} : rowOpenProps(() => setModal({ mode: m })))}>
                  <td>{m.text}{m.ad_hoc && <> <span className="maint-badge" title={cmms ? "Recorded at a failure: confirm it or merge it into another" : "Recorded at a failure: confirm it"}>ad hoc</span></>}</td>
                  <td className="text-muted sm">{m.functional_failure?.text || m.failure || "—"}</td>
                  <td className="text-muted sm">{m.consequence || "—"}</td>
                  {cmms && <td className="text-muted sm">{(m.outcomes?.length > 1 ? m.outcomes : [m.outcome]).map((o) => OUTCOME_LABELS[o]).filter(Boolean).join(" + ") || "—"}</td>}
                  <RowActions name={m.text} actions={[!treeOnly && { id: "edit", label: "Edit…", onSelect: () => setModal({ mode: m }) }]} />
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </Panel.Section>

      <Panel.Section title="Life data" headingLevel={2} page aside={<><div className="maint-row mt-0">
            <span className="text-muted">one row per item fitted here</span>
            <button disabled={!!treeOnly} className="secondary" onClick={() => setModal("past")}>Add past fitment</button>
          </div></>}>
        {p.life_data.length === 0 ? (
          <EmptyState inline>No fitments yet.</EmptyState>
        ) : (
          <LifeTable rows={p.life_data} positionId={p.id} onFix={treeOnly ? null : (r) => setModal({ fix: r })} />
        )}
      </Panel.Section>

      {cmms && p.children.length > 0 && <RbdCard p={p} onChanged={refresh} />}
      {p.children.length > 0 && (
        <Panel.Section title="Positions inside" headingLevel={2} page>
          <ul className="maint-list">
            {p.children.map((c) => <li key={c.id}><Link to={`/asset-register/positions/${c.id}`}>{c.name}</Link></li>)}
          </ul>
        </Panel.Section>
      )}

      {modal === "location" && <LocationModal p={p} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "restart" && <RestartDialog kind="position" record={p} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "edit" && <EditPositionModal p={p} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal?.mode && <FailureModeModal p={p} mode={modal.mode} onClose={() => setModal(null)}
                                        onDone={() => { setModal(null); refresh(); }} />}
      {modal === "past" && <PastFitmentModal p={p} onClose={() => setModal(null)} onDone={(d) => { setP(d); setModal(null); }} />}
      {modal?.fix && <FixModal row={modal.fix} onClose={() => setModal(null)} onDone={() => { setModal(null); refresh(); }} />}
      {modal === "fit" && <FitModal positionId={id} position={p} onClose={() => setModal(null)} onDone={(d) => { setP(d); setModal(null); }} />}
      {modal === "remove" && <RemoveModal position={p} onClose={() => setModal(null)} onDone={(d) => { setP(d); setModal(null); }} />}
      {modal === "wo" && (
        <NewWorkOrderModal positionId={id} onClose={() => setModal(null)}
                           onDone={(wo) => navigate(`/maintenance/work-orders/${wo.id}`)} />
      )}
      {modal === "child" && (
        <NewPositionModal positions={positions} parentId={id} parentName={p.name} onClose={() => setModal(null)}
                          onCreated={(c) => { setModal(null); navigate(`/asset-register/positions/${c.id}`); }} />
      )}
      </Panel>
    </div>
  );
}

function FitModal({ positionId, position = null, onClose, onDone }) {
  const cmms = useCmms();
  const [name, setName] = useState("");
  const [serial, setSerial] = useState("");
  const [partNumber, setPartNumber] = useState("");
  const [manufacturer, setManufacturer] = useState("");
  // No default date (planning: a fit left on today counted an old part as new): the date, or "Date unknown".
  const [on, setOn] = useState(roughDate(""));
  const [unknown, setUnknown] = useState(false);
  const onText = roughDateValue(on.text, on.precision);
  const full = useTreeFull();
  return (
    <FormModal title={`Fit an item at ${position?.name || "this position"}`} submitLabel="Fit" canSubmit={!full.why && !!name.trim() && (unknown || !!onText)} missing={full.why} onClose={onClose}
               onSubmit={async () => onDone(await fitMaintenanceItem(positionId, {
                 new_item: { name, serial, part_number: partNumber, manufacturer },
                 ...(unknown ? { date_unknown: true } : { on: onText, from_precision: on.precision }),
               }))}>
      <TreeCapNotice hit={full.hit} />
      {/* The target named (a pump's Fit an item was taken for its impeller's): a part inside goes in at its own position. */}
      {fitInsideNote(position) && <p className="text-muted">{fitInsideNote(position)}</p>}
      {/* Item vs serial (a serial typed into Item became the item's name, with no serial). */}
      <Field label="Item name" help="What the item is, as you'd call it: its make and model or part name. Its serial goes in the next box.">
        <TextInput autoFocus value={name} placeholder="e.g. Cummins QSK19 engine" onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field label="Serial number" optional help="The number on this one unit, such as GBX-2087: it tells this unit apart from others of the same kind.">
        <TextInput value={serial} placeholder="e.g. GBX-2087" onChange={(e) => setSerial(e.target.value)} />
      </Field>
      <Field label="Part or model number" optional><TextInput value={partNumber} onChange={(e) => setPartNumber(e.target.value)} /></Field>
      <Field label="Manufacturer" optional><TextInput value={manufacturer} onChange={(e) => setManufacturer(e.target.value)} /></Field>
      {!unknown && <RoughDateField label="Fitted on" value={on} onChange={setOn} max={today()} />}
      <Checkbox label="Date unknown" checked={unknown} onChange={(e) => setUnknown(e.target.checked)} />
      <p className="text-muted">{unknown
        ? "Its age in days is counted from today, the least it can be; with a counter, the reading is its age. Every forecast says the fitted date is unknown. A fitted date can't be edited afterwards, so find it first if you can."
        : `A new item counts as a renewal: ${cmms ? "this position's tasks count" : "its life counts"} from the day it went in. Known only to the year or month? Say so: its life data becomes a range rather than a guessed day.`}</p>
    </FormModal>
  );
}

function RemoveModal({ position, onClose, onDone }) {
  const cmms = useCmms();
  const workOrders = useWorkManagementOn() && cmms;
  const [on, setOn] = useState(roughDate(today()));
  const [reason, setReason] = useState("planned");
  const [mode, setMode] = useState(null);
  const onText = roughDateValue(on.text, on.precision);
  const missing = !onText ? "Say when it was removed." : reason === "failure" ? failureModeMissing(mode) : null;
  return (
    <FormModal title={`Remove ${position.fitted.item?.name || "the item"}`} submitLabel="Remove" onClose={onClose}
               canSubmit={!missing} missing={missing}
               onSubmit={async () => onDone(await removeMaintenanceItem(position.id, {
                 on: onText, to_precision: on.precision, reason, ...(reason === "failure" ? failureModeBody(mode) : {}),
               }))}>
      <p className="text-muted">{workOrders ? "For corrections and moves. Work done on it belongs on a work order."
        : "Its history: when it came out and how it ended (a failure, with its mode, is life data)."}</p>
      <RoughDateField label="Removed on" value={on} onChange={setOn} />
      <Field label="Why">
        <Select value={reason} onChange={(e) => setReason(e.target.value)}>
          <option value="planned">Planned (still working)</option>
          <option value="failure">It failed</option>
          <option value="other">Other</option>
        </Select>
      </Field>
      {reason === "failure" && (
        <Field label="How it failed">
          <FailureModePicker modes={position.failure_modes} classModes={position.class_failure_modes}
                             value={mode} onChange={setMode} />
        </Field>
      )}
    </FormModal>
  );
}

// Add a failure mode, or edit one added here or recorded at a failure (and
// merge it into another).
function FailureModeModal({ p, mode, onClose, onDone }) {
  // Merging two failure modes is the rest of Maintenance's (it moves their tasks too).
  const cmms = useCmms();
  const adding = !mode.id;
  const [f, setF] = useState({ text: mode.text || "", failure: mode.failure || "", consequence: mode.consequence || "" });
  const [into, setInto] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const others = p.failure_modes.filter((m) => m.id !== mode.id);
  return (
    <FormModal title={adding ? "Add a failure mode" : `Failure mode: ${mode.text}`}
               submitLabel={into ? "Merge" : adding ? "Add" : mode.ad_hoc ? "Confirm" : "Save"}
               canSubmit={!!f.text.trim()} missing={f.text.trim() ? null : "Say how it fails."} onClose={onClose}
               onSubmit={async () => onDone(into ? await mergeFailureMode(mode.id, into)
                 : adding ? await addFailureMode(p.id, f) : await updateFailureMode(mode.id, f))}>
      {mode.ad_hoc && <p className="text-muted">Recorded when something failed. Confirm it (edit the words if
        you like){cmms ? ", or merge it into the failure mode it really is" : ""}.</p>}
      <Field label="How it fails"><TextInput autoFocus value={f.text} placeholder="e.g. Bearing worn" onChange={set("text")} disabled={!!into} /></Field>
      {mode.functional_failure ? (
        <p className="text-muted m-0 wrap-anywhere">Under the functional failure “{mode.functional_failure.text}”: change that on the{" "}
          <Link to={explorerPath("positions", { sel: p.id, tab: cmms ? "rcm" : "fmea" })}>{cmms ? "RCM" : "FME(C)A"} tab</Link>.</p>
      ) : (
        <Field label="Functional failure" optional><TextInput value={f.failure} placeholder="e.g. No flow" onChange={set("failure")} disabled={!!into} /></Field>
      )}
      <Field label="Consequence" optional><TextInput value={f.consequence} placeholder="e.g. operational" onChange={set("consequence")} disabled={!!into} /></Field>
      {cmms && !adding && others.length > 0 && (
        <Field label="Or merge it into (its failures and tasks move across)">
          <Select value={into} onChange={(e) => setInto(e.target.value)}>
            <option value="">Don't merge</option>
            {others.map((m) => <option key={m.id} value={m.id}>{m.text}</option>)}
          </Select>
        </Field>
      )}
    </FormModal>
  );
}

// An earlier item into the history: in and out, with why it came out.
function PastFitmentModal({ p, onClose, onDone }) {
  const cmms = useCmms();
  const [items, setItems] = useState(null);
  const [f, setF] = useState({ item_id: "", name: "", serial: "", reason: "planned" });
  const [start, setStart] = useState(roughDate(""));
  const [end, setEnd] = useState(roughDate(""));
  const [mode, setMode] = useState(null);
  const startText = roughDateValue(start.text, start.precision);
  const endText = roughDateValue(end.text, end.precision);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  useEffect(() => {
    listMaintenanceItems().then((d) => setItems(d.items || [])).catch(() => setItems([]));
  }, []);
  const missing = !f.item_id && !f.name.trim() ? (items?.length ? "Pick the item, or name a new one." : "Name the item.")
    : !startText ? "Say when it went in." : !endText ? "Say when it came out." : f.reason === "failure" ? failureModeMissing(mode) : null;
  return (
    <FormModal title="Add a past fitment" submitLabel="Add" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone(await addPastFitment(p.id, {
                 start: startText, end: endText, from_precision: start.precision, to_precision: end.precision,
                 reason: f.reason, item_id: f.item_id || null,
                 new_item: f.item_id ? null : { name: f.name, serial: f.serial },
                 ...(f.reason === "failure" ? failureModeBody(mode) : {}),
               }))}>
      <p className="text-muted">An item that was here before (from old records). It must not overlap another
        fitment here; {cmms ? "what's fitted now and the tasks stay as they are" : "what's fitted now stays as it is"}.</p>
      {items?.length > 0 && (
        <Field label="Item">
          <Select value={f.item_id} onChange={set("item_id")}>
            <option value="">A new item (below)</option>
            {items.map((i) => <option key={i.id} value={i.id}>{i.name}{i.serial ? ` (${i.serial})` : ""}</option>)}
          </Select>
        </Field>
      )}
      {!f.item_id && <>
        <Field label="New item"><TextInput value={f.name} placeholder="e.g. Astral CTX 280" onChange={set("name")} /></Field>
        <Field label="Serial" optional><TextInput value={f.serial} onChange={set("serial")} /></Field>
      </>}
      <RoughDateField label="Went in" value={start} max={today()} onChange={setStart} />
      <RoughDateField label="Came out" value={end} max={today()} onChange={setEnd} />
      <Field label="Why it came out">
        <Select value={f.reason} onChange={set("reason")}>
          <option value="planned">Planned (still working)</option>
          <option value="failure">It failed</option>
          <option value="other">Other</option>
        </Select>
      </Field>
      {f.reason === "failure" && (
        <Field label="How it failed">
          <FailureModePicker modes={p.failure_modes} classModes={p.class_failure_modes} value={mode} onChange={setMode} />
        </Field>
      )}
    </FormModal>
  );
}

// Where a position physically is: set here, or (not set) the same as the position above it.
function LocationModal({ p, onClose, onDone }) {
  const [locations, setLocations] = useState(null);
  const own = p.location && !p.location.inherited ? p.location.id : "";
  const [to, setTo] = useState(own);
  // A product's design is placed in its own layout only; a built item's positions at
  // the places you look after or the item's own locations.
  const layout = p.layout;
  useEffect(() => {
    const reads = layout?.kind === "design" ? [listMaintenanceLocations(layout.of)]
      : layout?.kind === "unit" ? [listMaintenanceLocations(layout.of), listMaintenanceLocations()] : [listMaintenanceLocations()];
    Promise.all(reads).then((all) => setLocations(all.flatMap((d) => d.locations || []))).catch(() => setLocations([]));
  }, [layout?.kind, layout?.of]);
  const above = p.path.length > 0;
  return (
    <FormModal title={`Where is ${p.name}?`} submitLabel="Save" canSubmit={to !== own}
               missing={to !== own ? null : locations?.length === 0 ? "Add a location first." : "Choose a different location."} onClose={onClose}
               onSubmit={async () => { await updateMaintenancePosition(p.id, { location_id: to || null }); onDone(); }}>
      <p className="text-muted">
        The physical place: a site, area, room or substation. Positions inside it, and the items fitted, are there too
        unless they say otherwise.
      </p>
      <Field label="Location">
        <LocationPicker locations={locations} value={to} onChange={(v) => setTo(v || "")}
                        emptyLabel={above ? "Not set here (where the position above it is)" : "Not set"} />
      </Field>
      {locations?.length === 0 && (
        <p className="text-muted">{layout?.kind === "design"
          ? "No locations in the product's layout yet: add them on the product's page, by Locations."
          : "No locations yet: add them under Locations."}</p>
      )}
    </FormModal>
  );
}

function EditPositionModal({ p, onClose, onDone }) {
  // Built from a product's design: its class is the design position's, so the free-text
  // class isn't offered (nor sent: what's stored is left as it was).
  const built = !!p.implements && isDesignClass(p);
  const [f, setF] = useState({ name: p.name, tag: p.tag || "", position_class: p.position_class || "", description: p.description || "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const changes = built ? Object.fromEntries(Object.entries(f).filter(([k]) => k !== "position_class")) : f;
  return (
    <FormModal title="Edit position" submitLabel="Save" canSubmit={!nameMissing(f.name)} missing={nameMissing(f.name, "the position", "save it")} onClose={onClose}
               onSubmit={async () => onDone(await updateMaintenancePosition(p.id, changes))}>
      <Field label="Name" text={f.name} hint={DESCRIPTION_HINT}><TextInput value={f.name} onChange={set("name")} /></Field>
      <Field label="Tag"><TextInput value={f.tag} onChange={set("tag")} /></Field>
      {built ? (
        <Field label="Class (from its product's design: the same on every item built from it)">
          <TextInput value={classLabel(p)} disabled /></Field>
      ) : (
        <Field label="Class (to compare like positions)"><TextInput value={f.position_class} onChange={set("position_class")} /></Field>
      )}
      <Field label="Description"><TextInput value={f.description} onChange={set("description")} /></Field>
    </FormModal>
  );
}

function FixModal({ row, onClose, onDone }) {
  // A fitted date nobody knew: the field starts empty, and stays unknown unless a date is given.
  const unknownStart = row.from_precision === "unknown";
  const [start, setStart] = useState(unknownStart ? roughDate("") : roughDate(row.from, row.from_precision));
  const [end, setEnd] = useState(roughDate(row.to, row.to_precision));
  const [busy, setBusy] = useState(false);
  const startText = roughDateValue(start.text, start.precision);
  const endText = roughDateValue(end.text, end.precision);
  const missing = !startText && !unknownStart ? "Say when it went in." : row.to && !endText ? "Say when it came out." : null;
  return (
    <FormModal title={`Fix: ${row.item}`} submitLabel="Save dates" canSubmit={!missing} missing={missing}
               onClose={onClose}
               onSubmit={async () => onDone(await correctMaintenanceFitment(row.fitment_id, {
                 ...(startText ? { start: startText, from_precision: start.precision } : {}),
                 ...(row.to ? { end: endText, to_precision: end.precision } : {}),
               }))}>
      <RoughDateField label="Went in" value={start} onChange={setStart} />
      {unknownStart && <p className="text-muted">Went in on an unknown date (recorded {fmtDate(row.from)}). Give the date, or the month or year, if you find it.</p>}
      {row.to && <RoughDateField label="Came out" value={end} onChange={setEnd} />}
      <p className="text-muted">Recorded by mistake (wrong item or position)? Strike it out: it leaves the history and the life data.</p>
      <button className="secondary" disabled={busy} onClick={async () => {
        setBusy(true); await voidMaintenanceFitment(row.fitment_id, "recorded by mistake"); onDone();
      }}>Strike it out</button>
    </FormModal>
  );
}



// Connections in and out, redundancy groups, and what depends on this position.
// The position's parts list (its bill of materials): the part that replaces
// what's fitted, and the components and consumables its maintenance uses, each
// with the stock on hand, what to use if it's been superseded, and alternatives.
// A part's own page holds its stock (Stock…) and lead time.
const partPath = (id) => `/asset-register/parts/${id}`;
function PartsListCard({ p, onChanged }) {
  const viewOnly = useViewOnly();
  const navigate = useNavigate();
  const [modal, setModal] = useState(null); // {} to add, or the entry to change
  const [error, setError] = useState(null);
  // A link to the parts (#parts, from a class's Spares tab) opens the page at them.
  const { hash } = useLocation();
  useEffect(() => { if (hash === "#parts") document.getElementById("parts")?.scrollIntoView({ block: "center" }); }, [hash]);
  const list = p.parts_list || [];
  const confirm = useConfirm();
  const remove = async (entry) => {
    if (!(await confirm({ title: "Remove from the parts list?", body: `${entry.part.part_number}: ${entry.part.name} comes off this position's parts list. The part stays in the catalogue.`, confirmLabel: "Remove part" }))) return;
    setError(null);
    try { await removePositionPart(entry.id); onChanged(); } catch (e) { setError(e.message); }
  };
  return (
    <Panel.Section id="parts" title="Parts" headingLevel={2} page aside={<><ShowMe help={{ guide: "superseded-and-obsolete-parts" }} asHelp />
        <button disabled={!!viewOnly} className="secondary" onClick={() => setModal({})}><PlusIcon /> Add part</button></>}>
      {error && <Callout tone="danger">{error}</Callout>}
      {list.length === 0 ? (
        <EmptyState inline>{NO_PARTS_TEXT}{partsCatalogueLinked()
          ? <>, from the <Link to={partsPath()}>parts catalogue</Link>.</> : "."}</EmptyState>
      ) : (
        <div className="maint-scroll"><table className="table">
          <thead><tr><th>Part</th><th>Role</th><th>Per job</th><th>Stock</th><th>Compatibility notes</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {list.map((e) => (
              <tr key={e.id} {...(viewOnly ? {} : rowOpenProps(() => setModal(e)))}>
                <td><Link to={partPath(e.part.id)}>{e.part.part_number}</Link>: {e.part.name}
                  {e.use_instead && <div className="text-muted sm"><strong>Superseded: use {e.use_instead.part_number}</strong>
                    {` · ${stockText(e.use_instead)}`}</div>}
                  {e.alternatives.length > 0 && (
                    <div className="text-muted sm">Alternatives: {e.alternatives.map((a) => `${a.part_number}: ${stockText(a)}`).join("; ")}</div>
                  )}
                </td>
                <td>{roleLabel(e.role)}{e.critical && <div><span className="maint-badge">critical spare</span></div>}</td>
                <td>{e.quantity}</td>
                <td className="text-muted sm">{stockText(e.part)}
                  {e.critical && <div className={e.short ? "maint-overdue" : "text-muted sm"}>
                    {e.critical_text || `Critical spare · keep ${e.min_on_hand} · usable ${e.usable_on_hand}`}</div>}</td>
                <td className="text-muted sm" style={{ whiteSpace: "pre-wrap" }}>{e.notes || "—"}</td>
                <RowActions name={`${e.part.part_number}: ${e.part.name}`} deleteLabel="Remove from parts list…" onDelete={viewOnly ? null : () => remove(e)}
                            actions={[!viewOnly && { id: "edit", label: "Edit…", onSelect: () => setModal(e) },
                              { id: "part", label: "Stock and lead time", onSelect: () => navigate(partPath(e.part.id)) }]} />
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
      {modal && <PartEntryModal p={p} entry={modal.id ? modal : null} onClose={() => setModal(null)}
                                onDone={() => { setModal(null); onChanged(); }} />}
    </Panel.Section>
  );
}

function ConnectionsCard({ p, onChanged }) {
  const viewOnly = useViewOnly();
  const [modal, setModal] = useState(null);
  const [impact, setImpact] = useState(null);
  const [positions, setPositions] = useState([]);
  const [error, setError] = useState(null);
  const open = (kind) => {
    getMaintenanceOverview().then((d) => setPositions(flatten(d.tree).filter((x) => x.id !== p.id))).catch(() => {});
    setModal(kind);
  };
  const act = async (fn) => {
    setError(null);
    try { await fn(); onChanged(); } catch (e) { setError(e.message); }
  };
  const confirm = useConfirm();
  const disconnect = async (c, from, to) => {
    if (!(await confirm({ title: "Disconnect?", body: `${from} no longer feeds ${to}. The generated RBD and the impact stop using this connection.`, confirmLabel: "Disconnect" }))) return;
    act(() => disconnectPositions(c.id));
  };
  const { upstream, downstream } = p.connections;
  return (
    <Panel.Section title="Connections and redundancy" headingLevel={2} page aside={<><div className="maint-row mt-0">
          <button className="secondary" onClick={() => getPositionImpact(p.id).then(setImpact).catch((e) => setError(e.message))}>
            What depends on it?
          </button>
          <button disabled={!!viewOnly} className="secondary" onClick={() => open("group")}>Redundancy group</button>
          <button disabled={!!viewOnly} className="secondary" onClick={() => open("connect")}>Connect</button>
        </div></>}>
      {error && <Callout tone="danger">{error}</Callout>}
      {upstream.length + downstream.length === 0 ? (
        <EmptyState inline>Not connected. Say what feeds it and what it feeds (water, power, signals): the generated RBD and the impact use it.</EmptyState>
      ) : (
        <ul className="maint-list">
          {upstream.map((c) => (
            <li key={c.id}>From <Link to={`/asset-register/positions/${c.from.id}`}>{c.from.name}</Link>
              <span className="text-muted"> · {c.kind}{c.medium ? `, ${c.medium}` : ""}</span>{" "}
              <ConnectionConditions connection={c} name={`${c.from.name} → ${p.name}`} onChanged={onChanged} />{" "}
              <RowMore name={`${c.from.name} → ${p.name}`} deleteLabel="Disconnect…" onDelete={viewOnly ? null : () => disconnect(c, c.from.name, p.name)} /></li>
          ))}
          {downstream.map((c) => (
            <li key={c.id}>To <Link to={`/asset-register/positions/${c.to.id}`}>{c.to.name}</Link>
              <span className="text-muted"> · {c.kind}{c.medium ? `, ${c.medium}` : ""}</span>{" "}
              <ConnectionConditions connection={c} name={`${p.name} → ${c.to.name}`} onChanged={onChanged} />{" "}
              <RowMore name={`${p.name} → ${c.to.name}`} deleteLabel="Disconnect…" onDelete={viewOnly ? null : () => disconnect(c, p.name, c.to.name)} /></li>
          ))}
        </ul>
      )}
      {p.groups.map((g) => (
        <Callout key={g.id} tone="info" role={null} actions={viewOnly ? null : <>
          {g.mode === "standby" && g.duty !== p.id && (
            <button className="secondary" onClick={() => act(() => setGroupDuty(g.id, p.id))}>Put {p.name} on duty</button>
          )}
          <button className="secondary" onClick={() => act(() => retireRedundancyGroup(g.id))}>Remove the group</button>
        </>}>
          <strong>{g.name}</strong>: {g.k} of {g.n} needed{g.mode === "standby" ? ` (${g.standby} standby)` : ""}.
          {" "}Members: {g.members.map((mm) => mm.name).join(", ")}.
          {g.mode === "standby" && <> On duty: {g.members.find((mm) => mm.id === g.duty)?.name || "not set"}.</>}
        </Callout>
      ))}
      {impact && <p className="text-muted mt-3">{impact.summary}
        {impact.downstream.length > 0 && <> ({impact.downstream.map((d) => d.name).join(", ")})</>}</p>}
      {modal === "connect" && <ConnectModal p={p} positions={positions} onClose={() => setModal(null)}
                                            onDone={() => { setModal(null); onChanged(); }} />}
      {modal === "group" && <GroupModal p={p} positions={positions} onClose={() => setModal(null)}
                                        onDone={() => { setModal(null); onChanged(); }} />}
    </Panel.Section>
  );
}

function ConnectModal({ p, positions, onClose, onDone }) {
  const [other, setOther] = useState(null);
  const [direction, setDirection] = useState("out");
  const [kind, setKind] = useState("flow");
  const [medium, setMedium] = useState("");
  return (
    <FormModal title={`Connect ${p.name}`} submitLabel="Connect" canSubmit={!!other} missing={other ? null : "Choose the position to connect it to."} onClose={onClose}
               onSubmit={async () => onDone(await connectPositions({
                 from_id: direction === "out" ? p.id : other, to_id: direction === "out" ? other : p.id, kind, medium,
               }))}>
      <Field label="Direction">
        <Select value={direction} onChange={(e) => setDirection(e.target.value)}>
          <option value="out">{p.name} feeds…</option>
          <option value="in">{p.name} is fed by…</option>
        </Select>
      </Field>
      <Field label="Position"><PositionPicker positions={positions} value={other} onChange={setOther} emptyLabel="Choose…" /></Field>
      <Field label="What passes">
        <Select value={kind} onChange={(e) => setKind(e.target.value)}>
          {["flow", "electrical", "mechanical", "signal", "data", "other"].map((k) => <option key={k} value={k}>{k}</option>)}
        </Select>
      </Field>
      <Field label="Medium or rating" optional><TextInput value={medium} placeholder="e.g. water, 240 V, 4-20 mA" onChange={(e) => setMedium(e.target.value)} /></Field>
    </FormModal>
  );
}

function GroupModal({ p, positions, onClose, onDone }) {
  const [chosen, setChosen] = useState([]);
  const [k, setK] = useState(1);
  const [mode, setMode] = useState("active");
  const [name, setName] = useState("");
  const n = chosen.length + 1;
  const missing = !chosen.length ? "Tick at least one other position."
    : k >= 1 && k < n ? null : n === 2 ? "Of 2, 1 can be needed." : `Say how many are needed: 1 to ${n - 1}.`;
  return (
    <FormModal title="Redundancy group" submitLabel="Create" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone(await createRedundancyGroup({ name, member_ids: [p.id, ...chosen], k, mode }))}>
      <p className="text-muted">Positions doing the same job as {p.name}, where only some are needed (two pumps, either will do).</p>
      <Field label="With" as="fieldset">
        {positions.map((x) => (
          <Checkbox key={x.id} checked={chosen.includes(x.id)}
                    onChange={(e) => setChosen(e.target.checked ? [...chosen, x.id] : chosen.filter((c) => c !== x.id))}
                    label={<>{"\u00a0\u00a0".repeat(x.depth)}{x.name}</>} />
        ))}
      </Field>
      <Field label={`How many of the ${n} are needed`}><TextInput type="number" inputMode="numeric" min="1" max={Math.max(1, n - 1)} value={k}
             onChange={(e) => setK(Number(e.target.value))} /></Field>
      <Field label="The others">
        <Select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="active">run all the time (active)</option>
          <option value="standby">wait to take over (standby)</option>
        </Select>
      </Field>
      <Field label="Name" optional><TextInput value={name} placeholder="e.g. Pool pumps" onChange={(e) => setName(e.target.value)} /></Field>
    </FormModal>
  );
}

function RbdCard({ p, onChanged }) {
  const viewOnly = useViewOnly();
  const confirm = useConfirm();
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  // Look-alikes inside with no set and no answer: asked about first (RedundancyAsk), the answers
  // saved as sets on the tree, as every other way of building an RBD from the plant does.
  const [sets, setSets] = useState(null);
  const [answers, setAnswers] = useState({});
  const [tried, setTried] = useState(false);
  const make = async () => {
    // One made before is never overwritten unasked: rebuilding it replaces its edits.
    const had = result?.rbd_id || p.rbd_id;
    if (sets === null && had && !(await confirm({
      title: "Regenerate the RBD from the plant?",
      body: "The diagram is drawn again from the positions inside. Everything changed on it since it was made is "
        + "lost: repairable or not, repair times, costs, models set on blocks, wiring and layout.",
      confirmLabel: "Regenerate and replace my edits",
    }))) return;
    setBusy(true); setError(null);
    try {
      if (sets === null) {
        const asked = await generatePositionRbd(p.id, { check: true });
        if (asked.ask?.length) { setSets(asked.ask); setBusy(false); return; }
      } else {
        setTried(true);
        if (askProblem(sets, answers)) { setBusy(false); return; }
      }
      const arrangements = sets ? arrangementsFrom(sets, answers) : [];
      setResult(await generatePositionRbd(p.id, { ...(had ? { existing: "rebuild" } : {}), ...(arrangements.length ? { arrangements } : {}) }));
      setSets(null); setAnswers({}); setTried(false);
      onChanged();
    }
    catch (e) { setError(e.message); }
    setBusy(false);
  };
  const rbdId = result?.rbd_id || p.rbd_id;
  return (
    <Panel.Section title="Reliability block diagram" headingLevel={2} page aside={<><div className="maint-row mt-0">
          {rbdId && <Link to={`/systems/b/${rbdId}`}>Open the RBD</Link>}
          <button className="secondary" onClick={make} disabled={!!viewOnly || busy}>{busy ? "Generating…" : rbdId ? "Regenerate from the plant" : "Generate from the plant"}</button>
        </div></>}>
      {error && <Callout tone="danger">{error}</Callout>}
      {sets && <RedundancyAsk sets={sets} answers={answers} onChange={setAnswers} disabled={busy} tried={tried} />}
      <p className="text-muted">The positions inside {p.name} become blocks, wired by their connections, with redundancy groups as k of n. Blocks take their class's fitted non-repairable model.</p>
      {result?.notes?.length > 0 && <ul className="maint-list">{result.notes.map((n, i) => <li key={i} className="text-muted">{n}</li>)}</ul>}
    </Panel.Section>
  );
}

// A small chart of a point's readings, with its alarm limits.
function Sparkline({ point }) {
  const rs = liveReadings(point.readings).reverse();
  if (rs.length < 2) return null;
  const W = 160, H = 40;
  const vals = rs.map((r) => r.value).concat([point.alarm_above, point.alarm_below].filter((v) => v != null));
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const y = (v) => H - 4 - ((v - lo) / (hi - lo || 1)) * (H - 8);
  const x = (i) => 2 + (i / (rs.length - 1)) * (W - 4);
  const d = rs.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(r.value).toFixed(1)}`).join(" ");
  return (
    <svg width={W} height={H} role="img" aria-label={`${point.name} readings`}>
      {point.alarm_above != null && <line x1="0" x2={W} y1={y(point.alarm_above)} y2={y(point.alarm_above)} stroke="var(--danger)" strokeDasharray="3 3" />}
      {point.alarm_below != null && <line x1="0" x2={W} y1={y(point.alarm_below)} y2={y(point.alarm_below)} stroke="var(--danger)" strokeDasharray="3 3" />}
      <path d={d} fill="none" stroke="var(--accent)" strokeWidth="1.5" />
    </svg>
  );
}




// Measurement points: counters (use: hours, cycles) and condition (vibration,
// temperature), read by hand or fed automatically.
// What's measured on a position or an item (target: {kind, id}), with its latest
// readings: counters for tasks by use, condition with alarm limits. `tree`: the address of the tree the item is
// at the top of, whose parts can have meters of their own.
export function MeasurementsCard({ measurements, target, tree = null, onChanged }) {
  const viewOnly = useViewOnly();
  const workOrders = useWorkManagementOn();
  const [modal, setModal] = useState(null);
  return (
    <Panel.Section title="Measurements" headingLevel={2} page aside={<>{/* An hour meter or landings counter is its own button (persona runs, Dec 2026: "Add a counter"
            was only words in the empty state, and the measuring-point form opened on condition). */}
        <div className="maint-row mt-0">
          <button disabled={!!viewOnly} className="secondary" onClick={() => setModal("counter")}>Add a counter</button>
          <button disabled={!!viewOnly} className="secondary" onClick={() => setModal("add")}>Add a measurement</button>
        </div></>}>
      {measurements.length === 0 ? (
        <p className="text-muted">
          {tree ? <>Nothing measured on the item itself; its parts&apos; meters are on <Link to={tree}>its tree</Link>. </> : "Nothing measured. "}
          Add a counter (running hours, landings, cycles): it gives the parts here and
          below their ages, and times tasks that go by use. Or add a measurement (vibration, temperature)
          with alarm limits. Either can be read by hand or fed automatically (Home Assistant, a PLC)
          through the ingest API.
        </p>
      ) : (
        <div className="maint-scroll">
        <table className="table">
          <thead><tr><th>Measurement</th><th>Latest</th><th>Trend</th><th>Rate or alarm</th><th /></tr></thead>
          <tbody>
            {measurements.map((c) => (
              <tr key={c.id}>
                <td>{c.name}
                  <div className="text-muted sm">{c.kind === "counter" ? "counts use" : c.kind === "setting" ? "setting" : "condition"} · {c.source === "automated" ? `feed: ${c.tag}` : "read by hand"}</div></td>
                <td>{c.reading != null ? `${readingValueText(c.reading)} ${c.unit}` : "—"}
                  {c.status !== "ok" && <span className="maint-overdue"> {c.status}</span>}
                  <div className="text-muted sm">{c.read_at ? readingWhen({ when: c.read_when, precision: c.read_precision, at: c.read_at }, fmtDate) : ""}</div></td>
                <td><Sparkline point={c} /></td>
                <td className="text-muted sm">
                  {c.kind === "counter"
                    ? (c.rate_per_day != null ? `${c.rate_per_day} ${c.unit} a day` : "needs two readings")
                    : c.kind === "setting" ? "holds until changed" : <>
                      {[c.alarm_above != null && `above ${c.alarm_above}`, c.alarm_below != null && `below ${c.alarm_below}`].filter(Boolean).join(", ") || "no limits"}
                      {c.projected_alarm && <div>reaches it about {fmtDate(c.projected_alarm)}{c.projected_alarm_range?.early && c.projected_alarm_range.late !== c.projected_alarm_range.early
                        ? ` (10–90%: ${fmtDate(c.projected_alarm_range.early)} to ${c.projected_alarm_range.late ? fmtDate(c.projected_alarm_range.late) : "later"})` : ""}</div>}
                      {workOrders && c.alarm_work_order && <div><Link to={`/maintenance/work-orders/${c.alarm_work_order.id}`}>#{c.alarm_work_order.number} open</Link></div>}
                    </>}
                </td>
                <td>{c.source === "manual" && (
                  <div className="maint-row mt-0">
                    <button disabled={!!viewOnly} className="secondary" onClick={() => setModal({ read: c })}>Record</button>
                    {c.readings.length > 0 && <button className="secondary" onClick={() => setModal({ list: c })}>Readings</button>}
                  </div>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
      {modal === "add" && <PointModal target={target} onClose={() => setModal(null)} onDone={() => { setModal(null); onChanged(); }} />}
      {modal === "counter" && <PointModal target={target} kind="counter" onClose={() => setModal(null)} onDone={() => { setModal(null); onChanged(); }} />}
      {modal?.read && <PointReadingModal point={modal.read} onClose={() => setModal(null)} onDone={() => { setModal(null); onChanged(); }} />}
      {modal?.list && <ReadingsModal point={modal.list} onClose={() => { setModal(null); onChanged(); }} />}
    </Panel.Section>
  );
}

// `kind`: the kind it starts as ("setting" from Add a setting…).
export function PointModal({ target, kind = "condition", onClose, onDone }) {
  const workOrders = useWorkManagementOn();
  const [f, setF] = useState({ name: "", kind, unit: "", source: "manual", tag: "", alarm_above: "", alarm_below: "",
    range_min: "", range_max: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const counter = f.kind === "counter";
  const setting = f.kind === "setting";
  // A counter starts on the unit the lives at the position are in: the counter a life model reads.
  const [lifeUnit, setLifeUnit] = useState("");
  useEffect(() => {
    if (target.kind === "item") return undefined;
    let alive = true;
    listPositionModels(null, { within: target.id }).then((d) => alive && setLifeUnit(startUnit({ rootKey: target.id, units: COUNTER_UNITS,
      models: (d.links || []).filter((l) => l.model && l.model_type !== "rbd").map((l) => ({ position_id: l.position_id, unit: l.model.unit })) })),
    () => {});
    return () => { alive = false; };
  }, [target.kind, target.id]);
  const unit = counter ? f.unit || lifeUnit : f.unit;
  const blank = (v) => (v === "" ? null : v);
  // A counter read by hand takes its First reading here (FLT-J02), optional: a value and its day,
  // saved as the counter's first reading (the same reading event Record makes).
  const [first, setFirst] = useState("");
  const [firstOn, setFirstOn] = useState(today());
  const takesFirst = counter && f.source === "manual";
  const firstGot = takesFirst ? firstReading(first, firstOn, today()) : { reading: null, error: null };
  const missing = (counter ? (unit ? null : "Choose what it counts.") : f.name.trim() ? null : `Give the ${setting ? "setting" : "measuring point"} a name to add it.`)
    || lengthMissing(f.name, "the name") || (f.source === "manual" || f.tag.trim() ? null : "Give the tag the feed sends.")
    || (firstGot.error ? `Fix ${firstGot.field === "on" ? "the day of the first reading" : "the first reading"}, or clear it.` : null);
  const submit = async () => {
    const point = await (target.kind === "item" ? addItemMeasurementPoint : addMeasurementPoint)(target.id, {
      ...f, unit, alarm_above: f.kind === "condition" ? blank(f.alarm_above) : null,
      alarm_below: f.kind === "condition" ? blank(f.alarm_below) : null,
      range_min: setting ? blank(f.range_min) : null, range_max: setting ? blank(f.range_max) : null,
    });
    if (firstGot.reading) await recordMeasurementReading(point.id, firstGot.reading.value, firstGot.reading.on);
    return onDone(point);
  };
  return (
    <FormModal title={kind === "setting" ? "Add a setting" : kind === "counter" ? "Add a counter" : "Add a measuring point"} submitLabel="Add"
               canSubmit={!missing} missing={missing}
               onClose={onClose} onSubmit={submit}>
      <Field label="What it is">
        <Select value={f.kind} onChange={set("kind")}>
          <option value="condition">Condition (vibration, temperature, wear)</option>
          <option value="counter">Counts use (run hours, cycles, km)</option>
          <option value="setting">Setting (output %, hours a day, a setpoint)</option>
        </Select>
      </Field>
      <Field label="Name" text={f.name} optional={counter} help={counter ? `Blank: ${counterName(unit) || "named for what it counts"}.` : null}><TextInput value={f.name} placeholder={counter ? "e.g. Engine hours" : setting ? "e.g. Heater setting" : "e.g. Vibration"} onChange={set("name")} /></Field>
      {counter ? (
        <>
          <Field label="Counts"><Select value={unit} onChange={set("unit")}>
            <option value="">Choose…</option>
            {COUNTER_UNITS.map((u) => <option key={u} value={u}>{UNIT_LABELS[u] || u}</option>)}
          </Select></Field>
          <p className="text-muted">A life model reads the counter in its own unit: a model in landings reads a landings counter, never a cycles one.</p>
        </>
      ) : setting ? (
        <>
          <p className="text-muted">A value someone sets. It holds until the next change: no alarm, never due.{workOrders ? " A work order can record each change." : ""}</p>
          <Field label="Unit"><TextInput value={f.unit} placeholder="e.g. %, h/day, °C" onChange={set("unit")} /></Field>
          <Field label="Lowest allowed" optional><QuantityInput label="Lowest allowed" value={f.range_min} suffix={f.unit || null} onChange={(v) => setF({ ...f, range_min: v })} /></Field>
          <Field label="Highest allowed" optional><QuantityInput label="Highest allowed" value={f.range_max} suffix={f.unit || null} onChange={(v) => setF({ ...f, range_max: v })} /></Field>
        </>
      ) : (
        <>
          <Field label="Unit"><TextInput value={f.unit} placeholder="e.g. mm/s, °C" onChange={set("unit")} /></Field>
          <Field label="Alarm above" optional><QuantityInput label="Alarm above" value={f.alarm_above} suffix={f.unit || null} onChange={(v) => setF({ ...f, alarm_above: v })} /></Field>
          <Field label="Alarm below" optional><QuantityInput label="Alarm below" value={f.alarm_below} suffix={f.unit || null} onChange={(v) => setF({ ...f, alarm_below: v })} /></Field>
        </>
      )}
      <Field label="Readings come from">
        <Select value={f.source} onChange={set("source")}>
          <option value="manual">Someone reads it</option>
          <option value="automated">A feed (Home Assistant, a PLC, a historian)</option>
        </Select>
      </Field>
      {takesFirst && (
        <>
          <Field label="First reading" optional error={firstGot.field === "value" ? firstGot.error : null}
                 help="What it reads now, or on the day the item was fitted: 0 if it went in new. Blank: record it later.">
            <QuantityInput label="First reading" type="text" value={first} suffix={unit ? (UNIT_LABELS[unit] || unit) : null} chars={8}
                           placeholder="e.g. 6100" onChange={setFirst} invalid={firstGot.field === "value"} />
          </Field>
          {first.trim() !== "" && (
            <Field label="Read on" error={firstGot.field === "on" ? firstGot.error : null}>
              <DateInput value={firstOn} max={today()} onChange={(e) => setFirstOn(e.target.value)} />
            </Field>
          )}
        </>
      )}
      {f.source === "automated" && (
        <Field label="Tag the feed sends"><TextInput value={f.tag} placeholder="e.g. sensor.pool_pump_hours" onChange={set("tag")} /></Field>
      )}
      {f.source === "automated" && (
        <p className="text-muted">The feed posts readings to /api/ingest/maintenance/readings with an API token that has the ingest scope (Settings → API access).</p>
      )}
    </FormModal>
  );
}

export function PointReadingModal({ point, onClose, onDone }) {
  const [value, setValue] = useState("");
  const [on, setOn] = useState(today());
  // The time of day it was read, now by default, on the workspace's clock (as the
  // date is: the device's own clock is hours out when it's in another time zone).
  // Clear it when it isn't known.
  // A past day picked with the time untouched: the time clears (the day only), never now's time on
  // that day; the line under it says what will be stored.
  const [time, setTime] = useState(() => workspaceClock());
  const [timeTouched, setTimeTouched] = useState(false);
  useWorkspace(); // draws again when the workspace's zone is set from here
  const zone = workspaceZoneName();
  // The zone set while the form is open: now, on its clock, unless the time was typed.
  useEffect(() => {
    if (!timeTouched && time) { setOn(today()); setTime(workspaceClock()); }
  }, [zone]); // eslint-disable-line react-hooks/exhaustive-deps
  const setting = point.kind === "setting";
  const where = readingWhere(point);
  const missing = Number.isFinite(typedNumber(value)) ? null : `Type the ${setting ? "new setting" : "reading"}, a number.`;
  const pickDay = (day) => {
    setOn(day);
    setTime((t) => readingTimeFor(day, today(), workspaceClock(), timeTouched, t));
  };
  return (
    <FormModal title={`${setting ? "New setting" : "Reading"}: ${point.name}${where ? ` ${where}` : ""}`} submitLabel="Save" canSubmit={!missing} missing={missing} onClose={onClose}
               onSubmit={async () => onDone(await recordMeasurementReading(point.id, typedNumber(value), on, time ? workspaceMoment(on, time) : undefined))}>
      <Field label={setting ? "Set to" : "Reading"}>
        <QuantityInput label={setting ? "Set to" : "Reading"} type="text" autoFocus value={value} suffix={point.unit || null} chars={8}
                       placeholder={meterReading(point) != null ? `${setting ? "now" : "last"}: ${meterReading(point)}` : ""} onChange={setValue} />
      </Field>
      <Field label={setting ? "Changed on" : "Read on"}><DateInput value={on} max={today()} onChange={(e) => pickDay(e.target.value)} /></Field>
      <Field label={`At, ${zone} time (clear it if not known)`} help={readingSavedAs(on ? fmtDate(on) : "", time, zone)}>
        <TimeInput value={time} onChange={(e) => { setTimeTouched(true); setTime(e.target.value); }} />
      </Field>
      {/* No zone set yet: say so where it first matters, with the way to set it (one click for this device's). */}
      {!workspaceTimeZone() ? (shouldSuggestTimeZone(null)
        ? <TimeZoneNudge zone={null} />
        : <p className="text-muted">This workspace has no time zone set, so its times are UTC. <Link to="/settings" target="_blank">Set its time zone</Link></p>
      ) : deviceClockDiffers() && (
        <p className="text-muted">The date and time are on this workspace&apos;s clock ({zone}), not this device&apos;s.</p>
      )}
    </FormModal>
  );
}

// A manual point's readings, newest first (the table its own page shows too),
// with the ones struck out or corrected marked, and a link to the point's page
// (its chart, limits and trend). A reading entered by mistake is voided; a
// wrong value or date is corrected (the original is kept, struck out). Both
// need a reason.
export function ReadingsModal({ point: initial, onClose }) {
  const [point, setPoint] = useState(initial);
  return (
    <Modal title={`Readings: ${point.name}`} onClose={onClose} className="readings-modal"
           footer={<button className="secondary" onClick={onClose}>Done</button>}>
      <div className="rt-modal-head">
        <p className="text-muted">{READINGS_INTRO}</p>
        <Link className="rt-open-page" to={pointPagePath(point)}>Open the full page</Link>
      </div>
      {point.readings.length
        ? <ReadingsTable point={point} onChanged={setPoint} idPrefix="rdm" />
        : <EmptyState body="No readings yet." />}
    </Modal>
  );
}
