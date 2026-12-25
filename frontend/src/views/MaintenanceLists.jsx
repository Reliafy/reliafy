import { useCallback, useEffect, useState } from "react";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import Switch from "../components/ui/Switch.jsx";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  createMaintenanceItem,
  createMaintenanceLocation,
  fitClassModel,
  getClassEconomics,
  getClassForecast,
  getClassLifeData,
  getPositionClass,
  setClassCosts,
  setClassReplacementCost,
  getMaintenanceLocation,
  getPositionClasses,
  adjustMaintenanceStock,
  countMaintenanceStock,
  getSparesCover,
  listMaintenanceParts,
  setMaintenanceReorder,
  listMaintenanceLocations,
  listMaintenanceWorkOrders,
  placeMaintenanceItem,
  updateMaintenanceLocation,
} from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import MaintenancePhotos from "../components/MaintenancePhotos.jsx";
import WorkingDays from "../components/WorkingDays.jsx";
import { PlusIcon, RowLink, rowOpen } from "../components/LibRows.jsx";
import { DocumentsCard, Field, LifeTable, Proposals, fmtDate, today as workspaceToday } from "../components/MaintenanceParts.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import { TreeCapNotice, useTreeFull } from "../components/StorageCap.jsx";
import { NewPositionModal } from "./MaintenanceHome.jsx";
import { costText, costValue } from "../maintenanceFields.js";
import { roleLabel } from "../maintenanceSpares.js";
import { countsText, inheritedText, placePositions } from "../maintenanceLocations.js";
import { ASSETS_LIST_PATH, openWorkPath } from "../maintenanceAssets.js";
import { subjectBadge } from "../maintenanceSubjects.js";
import { TasksCard, WorkOrdersCard } from "../components/MaintenanceTasks.jsx";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useCmms } from "../RolesProvider.jsx";
import {
  ItemClassesSection, KindFilters, PartKindModal, useKinds,
} from "../components/MaintenanceItemClasses.jsx";
import { ConditionsCard, ConditionsSection } from "../components/MaintenanceConditions.jsx";
import { ClassStocking } from "../components/MaintenanceStocking.jsx";
import { ImportBomModal, LevelsModal, StructureTree } from "../components/MaintenanceStructure.jsx";
import { partsForest } from "../maintenanceStructure.js";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import Plot from "../components/Plot.jsx";
import ResultSummary from "../components/ui/ResultSummary.jsx";
import { ACCENT, INK } from "../plotTheme.js";
import { formatBound, formatCount, formatNumber, formatPercent } from "../format.js";
import {
  FORECAST_PERIODS, horizonText, money, moneyRange, periodLabels, rangeText, spareCover,
} from "../maintenanceForecast.js";
import SectionToolbar from "../components/SectionToolbar.jsx";
import "./Maintenance.css";
import { lengthMissing, nameMissing, tooLong } from "../maintenanceText.js";
import { PageTitle } from "../components/usePageTitle.js";
import LoadFailed from "../components/LoadFailed.jsx";
import { isNotFound } from "../components/loadFailed.js";
import { useDeleteTree } from "../components/DeleteTree.jsx";
import { NewPartModal } from "../components/PartForms.jsx";
import { partsInBranch } from "../explorerTabs.js";
import { countIsOld, countedText } from "../sparesYear.js";
import { itemTreePath, productPath } from "../products.js";
import { DateInput } from "../components/ui/DateTimeInput.jsx";
import Loading from "../components/ui/Loading.jsx";
import { Select, TextInput } from "../components/ui/Controls.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import { workspaceCurrency } from "../money.js";
import PlaceStore from "../components/PlaceStore.jsx";
import Panel from "../components/Panel.jsx";
import Fold from "../components/ui/Fold.jsx";
import { paramLabel } from "../paramLabels.js";
import { modelDistId } from "../explorerModelSide.js";
import { LEVEL_TEXT } from "../levels.js";
import Callout from "../components/ui/Callout.jsx";
import Button from "../components/ui/Button.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { orderLateText } from "../maintenanceOrders.js";
import Section from "../components/ui/Section.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";
import PhoneAsset from "../components/PhoneAsset.jsx";
import ReportProblem from "../components/ReportProblem.jsx";
import { labelsPath } from "../labels.js";

const crumbs = [{ label: "Assets", to: "/asset-register" }];

// ---- items -------------------------------------------------------------------------------

// A new item: a spare on the shelf, a unit back from repair, anything not
// fitted yet. Fitting one to a position (from the position's page) makes it
// there and then; this is for the rest. `locations`: where it can be put.
export function NewItemModal({ locations, locationId = null, onClose, onDone }) {
  const [name, setName] = useState("");
  const [serial, setSerial] = useState("");
  const [where, setWhere] = useState(locationId || "");
  return (
    <FormModal title="New item" submitLabel="Create"
               canSubmit={!nameMissing(name) && !tooLong(serial)} missing={nameMissing(name, "the item") || lengthMissing(serial, "the serial number")} onClose={onClose}
               onSubmit={async () => {
                 const item = await createMaintenanceItem({ name, serial });
                 if (where) await placeMaintenanceItem(item.id, where);
                 onDone(item);
               }}>
      <p className="text-muted">An item is one physical thing, with its own history. To fit a new one, open the
        position it goes in and fit it there instead.</p>
      <Field label="Name" text={name}>
        <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Spare seal kit, Motor M-118" />
      </Field>
      <Field label="Serial number" optional text={serial}>
        <TextInput value={serial} onChange={(e) => setSerial(e.target.value)} placeholder="e.g. SK-0042" />
      </Field>
      <Field label="Where it is">
        <Select value={where} onChange={(e) => setWhere(e.target.value)}>
          <option value="">Nowhere yet (no home)</option>
          {locations.map((l) => <option key={l.id} value={l.id}>{l.parent ? `${l.parent.name} › ` : ""}{l.name}</option>)}
        </Select>
      </Field>
    </FormModal>
  );
}

// ---- locations -------------------------------------------------------------------------

// A new location. `asset`: a new asset, a top-level place (no "Inside" to pick).
// designOf: a product's id (its page's Locations): a location in its physical
// layout (one at the top of it is design_of the product; one inside another
// of its locations is the product's too).
export function NewLocationModal({ locations, parentId = null, asset = false, designOf = null, layoutName = "", onClose, onDone }) {
  const [name, setName] = useState("");
  const [parent, setParent] = useState(parentId || "");
  const top = (!asset && parent) || null;
  const full = useTreeFull();
  return (
    <FormModal title={asset ? "New asset" : "New location"} submitLabel="Create" pendingLabel="Adding…"
               canSubmit={!full.why && !nameMissing(name)} missing={full.why || nameMissing(name, asset ? "the asset" : "the location")} onClose={onClose}
               onSubmit={async () => onDone(await createMaintenanceLocation({
                 name, parent_id: top, ...(designOf && !top ? { design_of: designOf } : {}),
               }), { parentId: top })}>
      <TreeCapNotice hit={full.hit} />
      {designOf && (
        <p className="text-muted">A part of the product's physical layout (an arm, a bay). Place its positions there;
          items built from it carry a copy.</p>
      )}
      {asset && (
        <p className="text-muted">An asset is a place you look after: a house, a site, a plant. Add the rooms or
          areas inside it from its page, then say where each position is.</p>
      )}
      <Field label="Name" text={name}
             help={asset ? "Such as 12 Smith Street or North mine site." : designOf ? "Such as Forward left arm or Battery bay." : "Such as Laundry, Garage or Store A."}>
        <TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      {!asset && (
        <Field label="Inside">
          <Select value={parent} onChange={(e) => setParent(e.target.value)}>
            <option value="">{designOf ? `None (the top of ${layoutName || "the product"}'s layout)` : "None (top level: an asset)"}</option>
            {locations.map((l) => <option key={l.id} value={l.id}>{l.parent ? `${l.parent.name} › ` : ""}{l.name}</option>)}
          </Select>
        </Field>
      )}
    </FormModal>
  );
}

export function MaintenanceLocation() {
  const treeOnly = useViewOnly({ tree: true });
  // With the tree and failure reports alone (RolesProvider useCmms): the place, what's inside it, its
  // positions and items; no work, conditions or photos.
  const cmms = useCmms();
  const workOrders = useWorkManagementOn() && cmms;
  const { id } = useParams();
  const navigate = useNavigate();
  const deleteTree = useDeleteTree();
  const [loc, setLoc] = useState(null);
  const [all, setAll] = useState([]);
  const [modal, setModal] = useState(null);
  const [error, setError] = useState(null);
  const refresh = useCallback(() => {
    getMaintenanceLocation(id).then(setLoc).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => refresh(), [refresh]);
  // A product's design location (or one a built item carries): its own layout's locations.
  const owner = loc?.design_of?.id || loc?.carried_by?.id || null;
  useEffect(() => {
    if (loc === null) return;
    listMaintenanceLocations(owner).then((d) => setAll(d.locations)).catch(() => {});
  }, [owner, loc === null]); // eslint-disable-line react-hooks/exhaustive-deps
  // A place you look after (not a product's design layout, nor one an item carries) holds
  // positions: adding one here is its main action, and the new position is at this place.
  const canHoldPositions = !!loc && !loc.design_of && !loc.carried_by;
  const addPosition = () => setModal("position");
  if (error && !loc) return <div className="app"><LoadFailed header onRetry={() => { setError(null); refresh(); }} error={error} notFound="Location not found." to={ASSETS_LIST_PATH} label="Go to Assets" /></div>;
  if (!loc) return <div className="app"><Loading card /></div>;
  // The header leaves out the open work: it's its own card below, the whole area's
  // (positions, items there now and the place itself), not only the positions'.
  return (
    <div className="app">
      <PageTitle name={loc?.name} />
      <PageHeader
        crumbs={[...crumbs, ...loc.path.map((a) => ({ label: a.name, to: `/asset-register/locations/${a.id}` }))]}
        title={loc.name} id={loc.id}
        meta={[loc.description, countsText({ ...loc.counts, open_work_orders: 0 })].filter(Boolean).join(" · ")
          || (loc.path.length ? "Location" : "Asset")}
        actions={(
          <>
            <button disabled={!!treeOnly} className="secondary" onClick={() => setModal("child")}><PlusIcon /> Location inside</button>
            {!loc.design_of && <ReportProblem desktop on={loc} />}
          </>
        )}
        primary={canHoldPositions
          ? <button disabled={!!treeOnly} onClick={() => setModal("position")}><PlusIcon /> Add a position here</button>
          : <button disabled={!!treeOnly} onClick={() => setModal("rename")}>Rename</button>}
        menu={treeOnly ? null : (
          <>
            {canHoldPositions && <button className="ovm-item" onClick={() => setModal("rename")}>Rename…</button>}
            {!loc.design_of && <button className="ovm-item" onClick={() => navigate(labelsPath({ inside: loc.id, only: true }))}>Print a label…</button>}
            <button className="ovm-item danger" onClick={async () => {
              // Gone with the places inside and the positions there: the Assets list shows the toast with Undo.
              const done = await deleteTree({ kind: "location", id: loc.id, name: loc.name });
              if (done) navigate(ASSETS_LIST_PATH, { state: { deleted: done.toast } });
            }}>Delete…</button>
          </>
        )}
      />
      <ViewOnlyNote report={!loc.design_of} />
      {!loc.design_of && <PhoneAsset on={loc} view={loc} onChanged={refresh} />}
      {/* The record as one Panel at page width: its parts as Panel sections (Panel.jsx). */}
      <Panel mode="inline" bare className="maint-record" ariaLabel={`${loc.name}: the place`}>
      {loc.design_of && (
        <Card as="p" className="text-muted">
          Part of the physical layout of the product{" "}
          <Link to={`${productPath(loc.design_of.id)}?arrange=locations&sel=${encodeURIComponent(loc.id)}`}>{loc.design_of.name}</Link>:
          where its positions sit. It's a design, so nothing is stored or worked on here; items built from it carry a copy.
        </Card>
      )}
      {loc.carried_by && (
        <Card as="p" className="text-muted">
          Carried by <Link to={itemTreePath(loc.carried_by.id)}>{loc.carried_by.name}</Link> (a copy of its product's
          layout): it is wherever the item is kept, and moves with it.
        </Card>
      )}
      {loc.children.length > 0 && (
        <Panel.Section title="Inside it" headingLevel={2} page>
          <ul className="maint-list">{loc.children.map((c) => (
            <li key={c.id}><Link to={`/asset-register/locations/${c.id}`}>{c.name}</Link>
              {(c.positions > 0 || c.items > 0) && (
                <span className="text-muted"> · {[c.positions && `${c.positions} position${c.positions === 1 ? "" : "s"}`,
                  c.items && `${c.items} item${c.items === 1 ? "" : "s"} placed`].filter(Boolean).join(", ")}</span>
              )}</li>
          ))}</ul>
        </Panel.Section>
      )}
      {!loc.design_of && workOrders && <OpenWorkHere loc={loc} />}
      <LocationPositions loc={loc} onAdd={canHoldPositions && !treeOnly ? addPosition : null} />
      {!loc.design_of && <Panel.Section title="Items placed here" headingLevel={2} page>
        {loc.items.length === 0 ? (
          <EmptyState inline>No spares or items away from their positions here. (Fitted items are where their
            positions are; place an item that isn't fitted from its page.)</EmptyState>
        ) : (
          <ul className="maint-list">
            {loc.items.map((i) => (
              <li key={i.id}><Link to={`/asset-register/items/${i.id}`}>{i.name}</Link>
                <span className="text-muted">
                  {i.location.id !== loc.id && <> · in <Link to={`/asset-register/locations/${i.location.id}`}>{i.location.name}</Link></>}
                  {" "}· since {fmtDate(i.since)}</span></li>
            ))}
          </ul>
        )}
      </Panel.Section>}
      {!loc.design_of && cmms && <TasksCard subject={{ kind: "location", id: loc.id, name: loc.name }} tasks={loc.tasks || []} onChanged={refresh}
                 emptyText={"No tasks on this place. Add a round or walkdown, an Ex (hazardous-area) inspection, or a "
                   + (workOrders ? "building or area check: it raises one work order here, and can list every position here to check."
                     : "building or area check, in the plan for this place.")} />}
      {canHoldPositions && cmms && <PlaceStore loc={loc} />}
      {canHoldPositions && workOrders && <Panel.Section title="Working days" headingLevel={2} page><WorkingDays locationId={loc.id} /></Panel.Section>}
      {cmms && (loc.work_orders || []).length > 0 && <WorkOrdersCard workOrders={loc.work_orders} />}
      {cmms && <ConditionsCard target={{ id: loc.id, name: loc.name, kind: "Location" }} view={loc} onChanged={refresh} />}
      {cmms && <MaintenancePhotos targetId={loc.id} targetKind="Location" targetName={loc.name} photos={loc.photos} onChanged={refresh} />}
      {loc.coordinates && <p className="text-muted">Coordinates: {loc.coordinates.lat}, {loc.coordinates.lon}</p>}
      {modal === "child" && <NewLocationModal locations={all} parentId={loc.id} onClose={() => setModal(null)}
                                              onDone={(l) => { setModal(null); navigate(`/asset-register/locations/${l.id}`); }} />}
      {modal === "position" && (
        <NewPositionFromPlace loc={loc} locations={all} onClose={() => setModal(null)}
                              onCreated={() => { setModal(null); refresh(); }} />
      )}
      {modal === "rename" && <RenameLocation loc={loc} onClose={() => setModal(null)} onDone={(d) => { setLoc(d); setModal(null); }} />}
      </Panel>
    </div>
  );
}

// The open work orders in a place's area: on the positions there, the items there
// now and the place itself (or a place inside it). The first few, and a link to all.
const OPEN_HERE = 8;
function OpenWorkHere({ loc }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(null);
  useEffect(() => {
    listMaintenanceWorkOrders({ status: "open", locationId: loc.id })
      .then((d) => setOpen(d.work_orders)).catch(() => setOpen([]));
  }, [loc]);
  return (
    <Panel.Section title="Open work here" headingLevel={2} page aside={<>{open?.length > OPEN_HERE && <Link to={openWorkPath(loc.id)} className="text-muted">All {open.length}</Link>}</>}>
      {open === null ? <Loading /> : open.length === 0 ? (
        <EmptyState inline>No open work orders here.</EmptyState>
      ) : (
        <div className="maint-scroll"><table className="table">
          <thead><tr><th>#</th><th>Title</th><th>On</th><th>Due</th></tr></thead>
          <tbody>
            {open.slice(0, OPEN_HERE).map((w) => (
              <tr key={w.id} className="is-clickable" onClick={rowOpen(navigate, `/maintenance/work-orders/${w.id}`)}>
                <td>{w.number}</td>
                <td><RowLink to={`/maintenance/work-orders/${w.id}`}>{w.title}</RowLink></td>
                <td>{w.subject?.name}{subjectBadge(w.subject) && <> <span className="maint-badge">{subjectBadge(w.subject)}</span></>}
                  {w.location && ![loc.id, w.subject?.id].includes(w.location.id) && <div className="text-muted sm">{w.location.name}</div>}</td>
                <td><span className="text-muted sm maint-nowrap">{fmtDate(w.due)}</span>
                  {w.overdue && <> <Chip tone="danger">{orderLateText(w, workspaceToday()) || "late"}</Chip></>}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </Panel.Section>
  );
}

// The positions at a location (set on them or inherited, here or inside it), by the
// system each belongs to, with what's fitted to each.
function LocationPositions({ loc, onAdd = null }) {
  const cmms = useCmms();
  const workOrders = useWorkManagementOn() && cmms;
  return (
    <Panel.Section title="Positions here" headingLevel={2} page aside={<>{onAdd && loc.systems.length > 0 && (
          <button type="button" className="secondary sm" onClick={onAdd}><PlusIcon /> Add a position here</button>
        )}</>}>
      {loc.systems.length === 0 ? (
        <EmptyState card={false} body="No positions here yet. Add one here (a pump, a boiler, a pump set with its motor inside), or set an existing position's location on its page: the positions inside it follow, and so does whatever is fitted."
                    action={onAdd && <button type="button" onClick={onAdd}><PlusIcon /> Add a position here</button>} />
      ) : loc.systems.map((g) => (
        <div key={g.system.id} className="maint-group">
          <h3>
            <Link to={`/asset-register/${g.system.kind === "Item" ? "items" : "positions"}/${g.system.id}`}>{g.system.name}</Link>
            <span className="text-muted"> · {g.count} here</span>
          </h3>
          <div className="maint-scroll"><table className="table">
            <thead><tr><th>Position</th><th>Where</th><th>Fitted</th>{workOrders && <th>Work</th>}</tr></thead>
            <tbody>
              {g.positions.map((r) => (
                <tr key={r.id}>
                  <td><Link to={`/asset-register/positions/${r.id}`}>{r.path}</Link>{r.tag && <span className="text-muted sm"> · {r.tag}</span>}</td>
                  <td className="text-muted sm">
                    {r.location.id !== loc.id && <><Link to={`/asset-register/locations/${r.location.id}`}>{r.location.name}</Link> · </>}
                    {r.direct ? "set here" : inheritedText({ inherited: true, inherited_from: r.inherited_from })}
                  </td>
                  <td>{r.item ? <Link to={`/asset-register/items/${r.item.id}`}>{r.item.name}</Link> : <span className="text-muted sm">nothing fitted</span>}</td>
                  {workOrders && <td>{r.open_work_orders > 0 ? <span className="maint-badge maint-nowrap">{r.open_work_orders} open</span> : <span className="text-muted sm">—</span>}</td>}
                </tr>
              ))}
            </tbody>
          </table></div>
        </div>
      ))}
      {loc.positions_truncated && (
        <p className="text-muted">Showing the first {loc.systems.reduce((n, g) => n + g.positions.length, 0)} of{" "}
          {loc.counts.positions} positions.</p>
      )}
    </Panel.Section>
  );
}

// New position at a place: the shared form, its Location filled with this place. Inside offers
// the positions at this place (the pump an impeller goes in), read with the page, so they're
// there at once; none means straight at the place.
function NewPositionFromPlace({ loc, locations, onClose, onCreated }) {
  const positions = placePositions(loc);
  // The place itself is always a choice, even before its layout's list has come back.
  const places = locations.some((l) => l.id === loc.id) ? locations : [...locations, { id: loc.id, name: loc.name }];
  return (
    <NewPositionModal positions={positions} locations={places} locationId={loc.id} emptyLabel={`None: straight at ${loc.name}`}
                      onClose={onClose} onCreated={onCreated} />
  );
}

function RenameLocation({ loc, onClose, onDone }) {
  const [name, setName] = useState(loc.name);
  const [description, setDescription] = useState(loc.description || "");
  return (
    <FormModal title="Rename location" submitLabel="Save" canSubmit={!nameMissing(name)} missing={nameMissing(name, "the location", "save it")} onClose={onClose}
               onSubmit={async () => onDone(await updateMaintenanceLocation(loc.id, { name, description }))}>
      <Field label="Name" text={name}><TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Description"><TextInput value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
    </FormModal>
  );
}

// ---- position classes ----------------------------------------------------------------------

// The Explorer's Classes tab: the position classes used at the row picked and
// inside it (how many of its positions have each), or with "Show all classes"
// every class in the register, with the item classes and conditions (the
// taxonomy). A class picked (?class=) opens its panel: its model, costs,
// forecast and pooled life data, as the Classes page had them.
// `here`: [{position_class, class_key, here}] for the branch (explorerTabs.js
// classesInBranch); `scopeName`: the row's name. A class is picked (`open`, ?class=)
// by its key: a position built from a product's design is of its design position's
// class ("design:<id>"), shown by product and path.
export function ClassesPanel({ here = [], scopeName = "", all = false, onAll, open = null, onOpen }) {
  const [classes, setClasses] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [classError, setClassError] = useState(null);
  // What the open class's lives are counted in: days, or a counter's unit (flight hours). Starts at its model's.
  const [lifeUnit, setLifeUnit] = useState(null);
  useEffect(() => {
    getPositionClasses().then((d) => setClasses(d.classes)).catch((e) => setError(e.message));
  }, []);
  useEffect(() => { setLifeUnit(null); }, [open]);
  const keyOf = (c) => c.class_key || c.position_class;
  const byName = new Map((classes || []).map((c) => [keyOf(c), c]));
  const unit = lifeUnit || byName.get(open)?.model?.unit || "days";
  // The open class as shown (its product and path, for a design class).
  const openLabel = byName.get(open)?.position_class || open;
  useEffect(() => {
    setClassError(null);
    if (!open || classes === null) return;
    setData(null);
    getClassLifeData(open, unit).then(setData).catch((e) => setClassError(e.message));
  }, [open, unit, classes === null]);  // eslint-disable-line react-hooks/exhaustive-deps
  const rows = all ? (classes || []).map((c) => ({ ...c, here: here.find((h) => keyOf(h) === keyOf(c))?.here || 0 }))
    : here.map((h) => ({ positions: 0, fitments: 0, failures: 0, ...byName.get(keyOf(h)), ...h }));
  const missing = open && isNotFound(classError);
  return (
    <div className="td-tab-page maint-classes">
      <SectionToolbar count={all ? "Every class in the register" : `Classes used at ${scopeName || "this row"} and inside it`}>
        <Switch className="td-tab-check" checked={all} onChange={(v) => onAll?.(v)} label="Show all classes" ariaLabel="Show all classes" />
      </SectionToolbar>
      <p className="text-muted">Position classes group like positions by their duty, so their items' lives can be compared and pooled
        into one model. Item classes (optional) say what kind of thing each item is; conditions (optional), what things are exposed to.</p>
      {error && <LoadFailed what="Couldn't load the position classes." error={error} />}
      <CardHeader level={3} className="maint-section" title="Position classes" />
      {classes === null ? (!error && <Loading card />) : rows.length === 0 ? (
        <EmptyState body={all || !classes.length
          ? "No classes yet. Give positions a class (e.g. “Pool pump”) when you create or edit them."
          : `No position inside ${scopeName || "this row"} has a class yet. Give positions a class when you create or edit them, or show all classes.`} />
      ) : (
        <div className="lib maint-scroll">
          <table className="table">
            <thead><tr><th>Class</th><th className="num">Here</th><th className="num">Positions</th><th className="num">Fitments</th><th className="num">Failures</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={keyOf(c)} className="is-clickable" onClick={() => onOpen?.(keyOf(c))}
                    aria-current={keyOf(c) === open ? "true" : undefined}>
                  <td><button type="button" className="link quiet lib-name" onClick={(e) => { e.stopPropagation(); onOpen?.(keyOf(c)); }}>
                    {c.position_class}</button>
                    {c.design_position_id && <div className="text-muted sm">From the product's design</div>}</td>
                  <td className="num" data-label="Here">{c.here}</td>
                  <td className="num" data-label="Positions">{c.positions}</td>
                  <td className="num" data-label="Fitments">{c.fitments}</td>
                  <td className="num" data-label="Failures">{c.failures}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {missing && (
        <Callout tone="danger">Class not found: {openLabel}. <button type="button" className="link" onClick={() => onOpen?.(null)}>Close it</button></Callout>
      )}
      {classError && !missing && <Callout tone="danger">{classError}</Callout>}
      {open && !missing && (
        <>
          <div className="maint-row"><button type="button" className="secondary sm" onClick={() => onOpen?.(null)}>Close {openLabel}</button></div>
          <ClassPanel name={open} label={openLabel} unit={unit} onUnit={setLifeUnit}
                      onChanged={() => getPositionClasses().then((d) => setClasses(d.classes))} />
          <Panel.Section title={`${openLabel}: pooled life data${unit !== "days" ? ` in ${unit}` : ""}`} headingLevel={2} page aside={<>{data && <span className="text-muted">{data.failures} failures · {data.suspensions} suspensions
                {data.uncertain ? (data.unit ? ` · ${data.uncertain} failed between readings (fitted as ranges)`
                  : ` · ${data.uncertain} with dates known only roughly (fitted as ranges)`) : ""}
                {data.excluded?.length ? ` · ${data.excluded.length} left out` : ""}</span>}</>}>
            {data?.note && <p className="text-muted">{data.note}</p>}
            {data === null ? <Loading /> : <div className="maint-scroll"><LifeTable rows={data.rows} showPosition unit={data.unit || "days"} /></div>}
            {data?.excluded?.length > 0 && (
              <Fold title={`Left out: ${data.excluded.length} fitment${data.excluded.length === 1 ? "" : "s"} the readings can’t count`}>
                <div className="maint-scroll"><table className="table">
                  <thead><tr><th>Position</th><th>Item</th><th>In</th><th>Why</th></tr></thead>
                  <tbody>{data.excluded.map((r) => (
                    <tr key={r.fitment_id}><td>{r.position}</td><td>{r.item}</td><td className="text-muted sm">{fmtDate(r.from)}</td><td>{r.reason}</td></tr>
                  ))}</tbody>
                </table></div>
              </Fold>
            )}
          </Panel.Section>
        </>
      )}
      {all ? (
        <>
          <CardHeader level={3} className="maint-section" title="What kind of thing" />
          <ItemClassesSection />
          <CardHeader level={3} className="maint-section" title="What things are exposed to" />
          <ConditionsSection />
        </>
      ) : (
        <p className="text-muted">Item classes and conditions are the whole register's:{" "}
          <button type="button" className="link" onClick={() => onAll?.(true)}>show all classes</button> to manage them.</p>
      )}
    </div>
  );
}

// `name`: the class's key (what the reads take); `label`: the class as shown.
function ClassPanel({ name, label = name, unit = "days", onUnit, onChanged }) {
  const viewOnly = useViewOnly();
  const [c, setC] = useState(null);
  const [costs, setCosts] = useState({ planned_cost: "", failure_cost: "", availability_target: "", downtime_hours: "", downtime_rate: "" });
  const [distribution, setDistribution] = useState("weibull");
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [made, setMade] = useState(null);
  const load = useCallback(() => {
    getPositionClass(name).then((d) => {
      setC(d);
      setCosts({
        planned_cost: d.costs?.planned_cost ?? "", failure_cost: d.costs?.failure_cost ?? "",
        availability_target: d.costs?.availability_target ?? "",
        downtime_hours: d.costs?.downtime_hours ?? "", downtime_rate: d.costs?.downtime_rate ?? "",
      });
    }).catch((e) => setError(e.message));
  }, [name]);
  useEffect(() => { setMade(null); load(); }, [load]);
  const save = async () => {
    setBusy("costs"); setError(null);
    try { setC(await setClassCosts({ position_class: name, ...costs })); onChanged?.(); } catch (e) { setError(e.message); }
    setBusy(null);
  };
  const fit = async () => {
    setBusy("fit"); setError(null);
    try { const d = await fitClassModel(name, distribution, unit); setMade(d.proposals.length); load(); onChanged?.(); } catch (e) { setError(e.message); }
    setBusy(null);
  };
  if (!c) return error ? <LoadFailed what="Couldn't load the position class." error={error} onRetry={load} /> : <Card as="section"><Loading /></Card>;
  const model = c.model;
  const units = c.life_units || ["days"];
  const unitLabel = (u) => (u === "days" ? "days (calendar)" : `${u} (from counters)`);
  return (
    <>
      <Panel.Section title={`${label}: non-repairable model and costs`} headingLevel={2} page>
        {error && <Callout tone="danger">{error}</Callout>}
        <div className="rcm-form">
          <Field label="A planned replacement costs">
            <QuantityInput label="A planned replacement costs" min="0" value={costs.planned_cost} suffix={workspaceCurrency()} chars={8}
                           onChange={(v) => setCosts({ ...costs, planned_cost: v })} /></Field>
          <Field label="A failure costs to put right (repair, parts, damage)">
            <QuantityInput label="A failure costs to put right (repair, parts, damage)" min="0" value={costs.failure_cost} suffix={workspaceCurrency()} chars={8}
                           onChange={(v) => setCosts({ ...costs, failure_cost: v })} /></Field>
          <Field label="A failure keeps it out of use" help="The default for its positions' failure modes; a mode's own figure wins.">
            <QuantityInput label="A failure keeps it out of use" min="0" value={costs.downtime_hours} suffix="h"
                           onChange={(v) => setCosts({ ...costs, downtime_hours: v })} /></Field>
          <Field label="An hour out of use costs" optional>
            <QuantityInput label="An hour out of use costs" min="0" value={costs.downtime_rate} suffix={workspaceCurrency()} chars={8}
                           onChange={(v) => setCosts({ ...costs, downtime_rate: v })} /></Field>
          <Field label="Hidden functions must be available (e.g. 0.99)"><TextInput type="number" inputMode="decimal" min="0" max="1" step="any"
                 value={costs.availability_target} onChange={(e) => setCosts({ ...costs, availability_target: e.target.value })} /></Field>
        </div>
        <div className="maint-row">
          <button className="secondary" onClick={save} disabled={!!viewOnly || busy === "costs"}>{busy === "costs" ? "Saving…" : "Save costs"}</button>
          {units.length > 1 && (
            <label className="text-muted" style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}>
              Count lives in
              <Select value={unit} onChange={(e) => onUnit?.(e.target.value)}>
                {[...new Set([...units, unit])].map((u) => <option key={u} value={u}>{unitLabel(u)}</option>)}
              </Select>
            </label>
          )}
          <Select value={distribution} onChange={(e) => setDistribution(e.target.value)}>
            <option value="weibull">Weibull</option><option value="best">Best fit</option>
            <option value="lognormal">Lognormal</option><option value="exponential">Exponential</option>
          </Select>
          <button onClick={fit} disabled={!!viewOnly || busy === "fit" || c.failures < 2}>
            {busy === "fit" ? "Fitting…" : model ? "Refit the non-repairable model" : "Fit a non-repairable model"}
          </button>
          {c.failures < 2 && <span className="text-muted">Needs at least 2 failures on record ({c.failures} so far).</span>}
        </div>
        {model && (
          <p className="text-muted mt-3">
            {model.distribution} fitted {fmtDate(model.fitted_on)} to {model.failures} failures and {model.suspensions} suspensions:{" "}
            {(model.params || []).map((p) => `${paramLabel(modelDistId({ kind: model.distribution }), p.name)} ${formatNumber(p.value, { sig: 4 })}`).join(", ")} ({model.unit || "days"}).{" "}
            <Link to={`/models/m/${model.model_id}`}>Open the model</Link>
          </p>
        )}
        {made !== null && <p className="text-muted">{made ? `${made} change${made === 1 ? "" : "s"} proposed.` : "No changes to propose (no scheduled tasks here, or they already match)."}</p>}
      </Panel.Section>
      {model && <ForecastCard key={model.model_id} name={name} label={label} />}
      <Proposals proposals={c.proposals} onDecided={load} />
      {model && c.costs?.planned_cost != null && c.costs?.failure_cost != null
        && <EconomicsCard key={model.model_id} name={name} label={label} modelUnit={model.unit || "days"} />}
      <ReplacementCostCard name={name} label={label} cost={c.replacement_cost} onSaved={(d) => { setC(d); onChanged?.(); }} />
      <DocumentsCard title={`${label}: documents`} documents={c.documents} target={{ position_class: name }} onChanged={load} />
    </>
  );
}

// What an item doing this class's job costs to replace: the default for items with
// no replacement cost of their own (for renewal planning).
function ReplacementCostCard({ name, label = name, cost, onSaved }) {
  const viewOnly = useViewOnly();
  const [f, setF] = useState({ amount: cost?.amount ?? "", currency: cost?.currency || "", source: cost?.source || "",
    as_of: cost?.as_of || "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const save = async () => {
    setBusy(true); setError(null);
    try { onSaved(await setClassReplacementCost(name, costValue(f))); } catch (e) { setError(e.message); }
    setBusy(false);
  };
  return (
    <Panel.Section title={`${label}: replacement cost`} headingLevel={2} page aside={<><span className="text-muted">{cost ? costText(cost, fmtDate) : "not set"}</span></>}>
      {error && <Callout tone="danger">{error}</Callout>}
      <p className="text-muted">The default for items in these positions with no replacement cost of their own.</p>
      <div className="maint-row mt-0">
        <TextInput type="number" inputMode="decimal" min="0" step="any" placeholder="amount" aria-label="Replacement cost" value={f.amount} style={{ width: "8rem" }}
               onChange={(e) => setF({ ...f, amount: e.target.value })} />
        <TextInput placeholder="AUD" aria-label="Currency" maxLength={3} value={f.currency} style={{ width: "5rem" }}
               onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} />
        <TextInput placeholder="source, e.g. list price" aria-label="Where the cost came from" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} />
        <button className="secondary" onClick={save} disabled={!!viewOnly || busy}>{busy ? "Saving…" : f.amount === "" ? "Clear" : "Save"}</button>
      </div>
    </Panel.Section>
  );
}

function EconomicsCard({ name, label = name, modelUnit = "days" }) {
  const byUse = modelUnit !== "days";
  const [data, setData] = useState(null);
  const [whatIf, setWhatIf] = useState("");
  // A model by use (flight hours) costs per hour of use: its what-if is in that unit unless asked otherwise.
  const [unit, setUnit] = useState(byUse ? modelUnit : "months");
  const [years, setYears] = useState(10);
  const [rate, setRate] = useState(7);
  const [error, setError] = useState(null);
  const load = useCallback(() => {
    getClassEconomics(name, { interval: whatIf || undefined, unit, horizonYears: years, discountRate: Number(rate) / 100 })
      .then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message));
  }, [name, whatIf, unit, years, rate]);
  useEffect(() => { load(); }, [name]);  // eslint-disable-line react-hooks/exhaustive-deps
  const money = (v) => formatCount(v);
  return (
    <Panel.Section title={`${label}: what the plan costs`} headingLevel={2} page>
      {error && <Callout tone="danger">{error}</Callout>}
      <div className="maint-row mt-0">
        <span className="text-muted">What if every</span>
        <QuantityInput label="What-if interval" min="0" value={whatIf} chars={5} onChange={setWhatIf}
                       units={[...(byUse ? [modelUnit] : []), "days", "weeks", "months", "years"]} unit={unit} unitLabel="What-if interval unit" onUnitChange={setUnit} />
        <span className="text-muted">over</span>
        <QuantityInput label="Over how many years" min="1" max="100" inputMode="numeric" value={years} chars={3} suffix="years" onChange={setYears} />
        <span className="text-muted">at</span>
        <QuantityInput label="Discount rate" min="0" max="99" value={rate} chars={3} suffix="%" onChange={setRate} />
        <button className="secondary" onClick={load}>Calculate</button>
      </div>
      {data && (
        <>
          <table className="table mt-3">
            <thead><tr><th>Plan</th><th>Interval</th><th>Per year</th><th>Net present cost</th></tr></thead>
            <tbody>
              {data.options.map((o) => (
                <tr key={o.plan}>
                  <td>{o.plan === data.cheapest ? <strong>{o.plan}</strong> : o.plan}</td>
                  <td className="text-muted sm">{o.interval}</td>
                  <td>{money(o.per_year)}</td>
                  <td>{money(o.net_present_cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-muted">{data.note}</p>
        </>
      )}
    </Panel.Section>
  );
}

// The class's failure forecast from the register (#407): the figures first, then
// the periods, the positions most at risk, the spares and the budget. `show`
// "spares": the spares and their stock levels alone (an item class's Spares tab
// in the Explorer), with `note` (what the demand counts) under the heading.
// `refused`: shown under a refusal (where else its positions are counted).
export function ForecastCard({ name, label = name, show = "all", note = null, refused = null }) {
  const sparesOnly = show === "spares";
  const [period, setPeriod] = useState("month");
  const [periods, setPeriods] = useState(12);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [noModel, setNoModel] = useState(false); // refused, not failed: the class has nothing to forecast from
  const [allRisk, setAllRisk] = useState(false);
  // The spares' stock levels (#31): a service level for every part, and how often stock is checked.
  const [stocking, setStocking] = useState({ serviceLevel: "", reviewDays: "" });
  const load = useCallback(() => {
    setError(null);
    getClassForecast(name, { period, periods, ...stocking })
      .then(setData).catch((e) => { setData(null); setError(e.message); setNoModel(e.status >= 400 && e.status < 500); });
  }, [name, period, periods, stocking]);
  useEffect(() => { load(); }, [name, stocking]);  // eslint-disable-line react-hooks/exhaustive-deps
  const most = FORECAST_PERIODS.find((p) => p.id === period)?.most || 120;
  const shown = data?.period || period;  // the period the answer shown is in
  const horizon = data ? horizonText(data.periods, data.period) : "";
  const labels = data ? periodLabels(data.per_period, data.period) : [];
  const busy = data?.per_period?.some((r) => r.expected > 0);
  const risk = data ? (allRisk ? data.at_risk : data.at_risk.slice(0, 10)) : [];
  const budget = data?.budget;
  return (
    <Panel.Section title={`${label}: ${sparesOnly ? "spares" : "failure forecast"}`} headingLevel={2} page>
      {note && <p className="text-muted">{note}</p>}
      <div className="maint-row mt-0">
        <span className="text-muted">Next</span>
        <QuantityInput label="How many periods" min="1" max={most} inputMode="numeric" value={periods} chars={4} onChange={setPeriods}
                       units={FORECAST_PERIODS.map((p) => ({ value: p.id, label: p.label.toLowerCase() }))} unit={period} unitLabel="Period"
                       onUnitChange={(v) => { setPeriod(v); setPeriods({ month: 12, quarter: 4, year: 3 }[v]); }} />
        <button className="secondary" onClick={load}>Forecast</button>
      </div>
      {/* No model to forecast from isn't a failure where there's somewhere else to go: said plainly, with the way there. */}
      {error && <Callout tone={refused && noModel ? "info" : "danger"}>{error}</Callout>}
      {error && refused}
      {data === null && !error && <Loading inline as="p" label="Calculating…" />}
      {/* Fitted on other records than today's: said beside every number it feeds (never refitted for them). */}
      {data?.model?.out_of_date && (
        <Callout tone="warning" title="Model out of date">
          {data.model.out_of_date.text}. Refit the class's model to forecast from today's records.
        </Callout>
      )}
      {data && !sparesOnly && (
        <>
          <ResultSummary
            tone={data.n_forecast ? "neutral" : "caveat"}
            stats={[
              data.n_forecast > 0 && { label: `Expected failures, next ${horizon}`, value: `≈ ${formatNumber(data.expected)}`,
                hint: `${formatBound(data.expected, { lower: data.interval?.[0], upper: data.interval?.[1] }) || rangeText(data.interval)}; counting replacements that fail again` },
              data.n_forecast > 0 && data.periods > 1 && { label: `Average a ${shown}`, value: `≈ ${formatNumber(data.expected / data.periods, { sig: 2 })}` },
              { label: "Positions forecast", value: `${data.n_forecast} of ${data.n_positions}` },
              budget && { label: "Budget", value: `≈ ${money(budget.expected, budget.currency)}`, hint: `likely ${moneyRange(budget.interval, budget.currency)}` },
            ]}
          >
            {data.n_forecast ? data.basis : data.headline}
          </ResultSummary>
          {busy && (
            <>
              <Plot
                data={[{
                  // On a date axis, so the ticks thin out on a phone; the hover names the period.
                  type: "bar", x: data.per_period.map((r) => r.start), y: data.per_period.map((r) => r.expected),
                  marker: { color: ACCENT },
                  error_y: {
                    type: "data", symmetric: false, color: INK, thickness: 1, width: 3,
                    array: data.per_period.map((r) => Math.max(0, r.high - r.expected)),
                    arrayminus: data.per_period.map((r) => Math.max(0, r.expected - r.low)),
                  },
                  customdata: data.per_period.map((r, i) => [labels[i], r.low, r.high]),
                  hovertemplate: "%{customdata[0]}: %{y:.2f} expected (likely %{customdata[1]}–%{customdata[2]})<extra></extra>",
                }]}
                layout={{
                  height: 260, bargap: 0.35,
                  xaxis: { title: { text: `${shown[0].toUpperCase()}${shown.slice(1)} starting` }, type: "date" },
                  yaxis: { title: { text: `Expected failures a ${shown}` }, rangemode: "tozero" },
                }}
                download={`${name} — failure forecast`}
              />
              <p className="text-muted sm mt-1 mb-0">Whiskers: each {shown}’s likely range ({LEVEL_TEXT}).</p>
            </>
          )}

          {risk.length > 0 && (
            <Section className="ruled" title="Positions most at risk">
              <div className="maint-scroll"><table className="table">
                <thead><tr><th>Position</th><th>Item</th><th>In service</th><th>Chance it fails next {shown}</th><th>Failures in {horizon}</th></tr></thead>
                <tbody>
                  {risk.map((r) => (
                    <tr key={r.position.id}>
                      <td><Link to={`/asset-register/positions/${r.position.id}`}>{r.position.name}</Link></td>
                      <td>{r.item?.name || "—"}</td>
                      <td className="text-muted sm">{formatNumber(r.age)} {data.model.unit}{r.rate_basis === "counter" ? ` (+${formatNumber(r.rate_per_period)} a ${shown})`
                        : r.rate_basis === "plan" ? ` (+${formatNumber(r.rate_per_period)} a ${shown} on its operating plan)` : ""}</td>
                      <td>{formatPercent(r.prob_next_period)}</td>
                      <td className="text-muted sm">≈ {formatNumber(r.expected_failures, { sig: 2 })}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
              {data.at_risk.length > 10 && (
                <button className="link" onClick={() => setAllRisk(!allRisk)}>
                  {allRisk ? "Show the top 10" : `Show all ${data.at_risk.length}`}
                </button>
              )}
            </Section>
          )}
          {data.not_forecast.length > 0 && (
            <p className="text-muted">Not forecast: {data.not_forecast.slice(0, 12).map((s) => `${s.position.name} (${s.reason})`).join("; ")}
              {data.n_not_forecast > 12 ? `; and ${data.n_not_forecast - 12} more` : ""}.</p>
          )}
        </>
      )}
      {data && (
        <>
          {!sparesOnly && <CardHeader level={3} className="maint-section" title="Spares" />}
          {data.spares.length === 0 ? (
            <EmptyState inline>No replacement part or critical spare on these positions’ parts lists.</EmptyState>
          ) : (
            <div className="maint-scroll"><table className="table">
              <thead><tr><th>Part</th><th>Per failure</th><th>Usable in stock</th><th>Next {shown}</th><th>In {horizon}</th><th>Stock</th></tr></thead>
              <tbody>
                {data.spares.map((s) => (
                  <tr key={s.part.id}>
                    <td>{s.part.part_number} {s.part.name}{s.critical ? <span className="text-muted sm"> · critical</span> : null}</td>
                    <td>{s.per_job.map((q) => formatNumber(q)).join(" / ")} {s.unit}</td>
                    <td>{formatNumber(s.usable_on_hand)}
                      {s.min_on_hand != null && <span className="text-muted sm"> (keep {formatNumber(s.min_on_hand)})</span>}</td>
                    <td>≈ {formatNumber(s.per_period[0].mean, { sig: 2 })}
                      {s.per_period[0].p90 > 0 && <span className="text-muted sm"> (likely up to {formatNumber(s.per_period[0].p90)})</span>}</td>
                    <td>≈ {formatNumber(s.expected, { sig: 2 })} <span className="text-muted sm">(likely {rangeText(s.interval)})</span></td>
                    <td className={s.short ? "maint-overdue" : "text-muted sm"}>{spareCover(s, data.period)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
          <ClassStocking data={data} name={name} serviceLevel={stocking.serviceLevel} reviewDays={stocking.reviewDays}
                         onOptions={(o) => setStocking((s) => ({ ...s, ...o }))} onChanged={load} />
        </>
      )}
      {data && !sparesOnly && (
        <Section className="ruled" title="Budget">
          {!budget ? (
            <p className="text-muted">Set the class’s costs above (a failure, a planned replacement) to see what this costs.</p>
          ) : (
            <div className="maint-scroll"><table className="table">
              <thead><tr><th>What</th><th>How many</th><th>Each</th><th>In {horizon}</th></tr></thead>
              <tbody>
                <tr>
                  <td>Failures</td><td>≈ {formatNumber(data.expected)}</td>
                  <td>{money(budget.cost_per_failure, budget.currency)}{budget.basis === "replacement_cost" ? <span className="text-muted sm"> (replacement cost)</span> : null}</td>
                  <td>≈ {money(budget.failures, budget.currency)} <span className="text-muted sm">(likely {moneyRange(budget.failures_interval, budget.currency)})</span></td>
                </tr>
                {budget.planned_cost != null && (
                  <tr>
                    <td>Planned replacements due</td><td>{budget.planned_count}</td>
                    <td>{money(budget.planned_cost)}</td><td>{money(budget.planned)}</td>
                  </tr>
                )}
                <tr><td><strong>Total</strong></td><td /><td /><td><strong>≈ {money(budget.expected, budget.currency)}</strong></td></tr>
              </tbody>
            </table></div>
          )}
          {data.notes.filter((n) => n !== data.model?.out_of_date?.note).map((n) => <p key={n} className="text-muted">{n}</p>)}
        </Section>
      )}
    </Panel.Section>
  );
}

// ---- parts and stock -------------------------------------------------------------------

// The Explorer's Parts and stock tab: the parts kept in stock at the row
// picked and inside it (a location's stores) and those on the parts lists of
// its positions; with "Show all parts", the whole catalogue and the spares
// cover. List or Structure (what each part is made of). On a product's design
// (`design`) it's the tab "Parts": the parts lists, with no stock.
// `branch`: explorerTabs.js branchOf for the row; `scopeName`: its name.
export function PartsPanel({ branch, scopeName = "", all = false, onAll, design = false, show = "list", onShow }) {
  const viewOnly = useViewOnly();
  const [parts, setParts] = useState(null);
  const [locations, setLocations] = useState([]);
  const [modal, setModal] = useState(null);
  const [filter, setFilter] = useState({ itemClassId: null, manufacturerId: null });
  const [kinds] = useKinds();
  const [error, setError] = useState(null);
  const view = show === "structure" ? "structure" : "list";
  const filtered = !!(filter.itemClassId || filter.manufacturerId);
  const usesKinds = !!(kinds.classes?.length || kinds.makers?.length);
  const load = useCallback(() => {
    listMaintenanceParts(filter).then((d) => setParts(d.parts)).catch((e) => setError(e.message));
  }, [filter]);
  useEffect(() => {
    load();
    if (!design) listMaintenanceLocations().then((d) => setLocations(d.locations)).catch(() => {});
  }, [load, design]);
  const shown = parts === null ? null : all || !branch ? parts : partsInBranch(parts, branch, { design });
  const where = all ? "in the catalogue" : `at ${scopeName || "this row"} and inside it`;
  return (
    <div className="td-tab-page">
      <SectionToolbar
        count={shown === null ? (design ? "Parts" : "Parts and stock") : `${shown.length} part${shown.length === 1 ? "" : "s"} ${where}`}
        start={<SegmentedControl size="sm" label="Show" value={view} onChange={(v) => onShow?.(v)} style={{ flex: "none" }}
                                 options={[{ value: "list", label: "List" }, { value: "structure", label: "Structure" }]} />}
      >
        <Switch className="td-tab-check" checked={all} onChange={(v) => onAll?.(v)} label="Show all parts" ariaLabel="Show all parts" />
      </SectionToolbar>
      <div className="maint-row td-tab-actions">
        <button disabled={!!viewOnly} className="secondary sm" onClick={() => setModal("bom")}>Import a BOM</button>
        <button disabled={!!viewOnly} className="secondary sm" onClick={() => setModal("levels")}>Indenture levels</button>
        {usesKinds && <KindFilters classes={kinds.classes} makers={kinds.makers} value={filter} onChange={setFilter} />}
        <span className="grow" />
        <button disabled={!!viewOnly} className="sm" onClick={() => setModal("new")}><PlusIcon /> New part</button>
      </div>
      {error && <LoadFailed what="Couldn't load the parts." error={error} />}
      {!design && all && parts?.length > 0 && !filtered && <SparesCoverCard parts={parts} />}
      {shown === null ? (!error && <Loading card />) : shown.length === 0 ? (
        <EmptyState body={filtered ? "No parts match."
          : parts.length === 0 ? (design ? "No parts yet. Add the parts that go into it, or import a BOM."
            : "No parts yet. Add the spares you keep: anodes, filters, bearings; or import a BOM.")
          : design ? `No part is on a parts list inside ${scopeName || "this row"} yet. Add parts to a position's parts list on its page, or show all parts.`
          : `No parts are kept or used at ${scopeName || "this row"} or inside it. Show all parts to see the catalogue.`} />
      ) : view === "structure" ? <PartsStructure parts={shown} /> : (
        <div className="lib maint-scroll">
          <table className="table">
            <thead><tr><th>Part number</th><th>Part</th>{!design && <><th>On hand</th><th>Where</th></>}<th>Used at</th>
              {!design && <><th>Used (12 mo)</th><th>Cover</th></>}<th /></tr></thead>
            <tbody>
              {shown.map((pt) => (
                <tr key={pt.id}>
                  <td><Link to={`/asset-register/parts/${pt.id}`}>{pt.part_number}</Link>
                    {pt.superseded_by && <div className="text-muted sm">superseded by {pt.superseded_by.part_number}</div>}</td>
                  <td>{pt.name}{pt.level && <> <span className="maint-badge">{pt.level}</span></>}
                    <div className="text-muted sm">{[pt.manufacturer_entry?.name || pt.manufacturer,
                    pt.components?.length > 0 && `${pt.components.length} part${pt.components.length === 1 ? "" : "s"} inside`,
                    pt.item_class?.name, pt.unit_cost != null && `${pt.unit_cost} each`].filter(Boolean).join(" · ")}</div></td>
                  {!design && (
                    <>
                      <td>{pt.on_hand} {pt.unit}{pt.low && <span className="maint-overdue"> low</span>}
                        {pt.critical_short && <div className="maint-overdue">critical spare short (keep {pt.critical_min})</div>}
                        {(pt.on_hand > 0 || pt.counted_on) && (
                          <div className={countIsOld(pt, workspaceToday()) ? "maint-overdue" : "text-muted sm"}>{countedText(pt, workspaceToday())}</div>)}</td>
                      <td className="text-muted sm">{pt.stock.map((st) => `${st.location.name}: ${st.quantity}${st.reorder_point != null ? ` (reorder at ${st.reorder_point})` : ""}`).join("; ") || "—"}</td>
                    </>
                  )}
                  <td className="text-muted sm">{(pt.used_at || []).length === 0 ? "—" : pt.used_at.map((u, i) => (
                    <span key={u.listing_id}>{i > 0 && "; "}
                      <Link to={`/asset-register/positions/${u.position.id}`}>{u.position.name}</Link>
                      {` (${roleLabel(u.role).toLowerCase()}${u.critical ? ", critical" : ""})`}</span>
                  ))}</td>
                  {!design && (
                    <>
                      <td>{pt.used_last_year}</td>
                      <td className="text-muted sm">{pt.months_of_cover != null ? `${pt.months_of_cover} months` : "—"}</td>
                    </>
                  )}
                  <td>{!design && <button disabled={!!viewOnly} className="secondary sm" onClick={() => setModal({ stock: pt })}>Stock</button>}
                    {usesKinds && <> <button disabled={!!viewOnly} className="secondary sm" onClick={() => setModal({ kind: pt })}>What it is</button></>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {modal === "new" && <NewPartModal kinds={kinds} onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />}
      {modal?.kind && <PartKindModal part={modal.kind} kinds={kinds} onClose={() => setModal(null)}
                                     onDone={() => { setModal(null); load(); }} />}
      {modal?.stock && <StockModal part={modal.stock} locations={locations} onClose={() => setModal(null)}
                                   onDone={() => { setModal(null); load(); }} />}
      {modal === "bom" && <ImportBomModal onClose={() => setModal(null)} onDone={() => { setModal(null); onShow?.("structure"); load(); }} />}
      {modal === "levels" && <LevelsModal onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />}
    </div>
  );
}

// The catalogue as structures (#435): each top assembly with what it's made of, then a
// count of the parts in no structure.
function PartsStructure({ parts }) {
  const { roots, loose } = partsForest(parts);
  return (
    <Card as="section">
      {roots.length === 0 ? (
        <EmptyState inline>No part is made of other parts yet. Open a part to add what goes inside it, or import a BOM.</EmptyState>
      ) : roots.map((r) => (
        <div key={r.id} className="maint-group"><StructureTree tree={r} /></div>
      ))}
      {loose.length > 0 && roots.length > 0 && (
        <p className="text-muted">{loose.length} part{loose.length === 1 ? " is" : "s are"} in no structure (see List).</p>
      )}
    </Card>
  );
}

// Where the spares don't cover the plant: critical spares below the minimum their
// position keeps, positions whose critical replacement part has none in stock, and
// (on request) positions with no parts list yet.
function SparesCoverCard({ parts }) {
  const [cover, setCover] = useState(null);
  const [unlisted, setUnlisted] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    getSparesCover(unlisted).then(setCover).catch((e) => setError(e.message));
  }, [unlisted, parts]);
  if (error) return <LoadFailed what="Couldn't load the spares cover." error={error} />;
  if (!cover) return null;
  const bare = cover.without_parts_list || [];
  const line = (v) => (
    <li key={v.id}>
      <Link to={`/asset-register/positions/${v.position.id}`}>{v.position.name}</Link>: {v.part.part_number} {v.part.name}
      <span className="text-muted"> · {v.usable_on_hand} usable, keep {v.min_on_hand}
        {v.use_instead ? ` · use ${v.use_instead.part_number} instead` : ""}</span>
    </li>
  );
  return (
    <Panel.Section title="Spares cover" headingLevel={2} page aside={<><Switch checked={unlisted} onChange={setUnlisted} label="Positions with no parts list" /></>}>
      {cover.no_spare.length > 0 && (
        <>
          <p><strong className="maint-overdue">No spare</strong> for the critical replacement part at:</p>
          <ul className="maint-list">{cover.no_spare.map(line)}</ul>
        </>
      )}
      {cover.short.length > 0 && (
        <>
          <p><strong>Critical spares short</strong></p>
          <ul className="maint-list">{cover.short.map(line)}</ul>
        </>
      )}
      {cover.short.length === 0 && cover.no_spare.length === 0 && (
        <EmptyState inline>Every critical spare is at or above its minimum. Mark spares critical on a position's Parts card.</EmptyState>
      )}
      {unlisted && (bare.length === 0 ? <EmptyState inline>Every position has a parts list.</EmptyState> : (
        <>
          <p><strong>No parts list</strong> ({bare.length})</p>
          <ul className="maint-list">
            {bare.map((b) => <li key={b.id}><Link to={`/asset-register/positions/${b.id}`}>{b.name}</Link>
              {b.path.length > 0 && <span className="text-muted"> · {b.path.join(" › ")}</span>}</li>)}
          </ul>
        </>
      ))}
    </Panel.Section>
  );
}

// A part's stock at a location: receive or issue, or record a count (what was on the shelf on the
// day it was counted: anything booked after that day still stands), and its reorder point.
// `at`: the store to start on (left out: the first it's in).
export function StockModal({ part, locations: given, at = null, onClose, onDone }) {
  const [made, setMade] = useState([]); // a store added from here, before the list is read again
  const [adding, setAdding] = useState(false); // the New location form, in this one's place
  const locations = [...given, ...made];
  const [loc, setLoc] = useState(at || part.stock[0]?.location.id || "");
  const [mode, setMode] = useState("move");
  const [qty, setQty] = useState("");
  const [on, setOn] = useState("");
  const [by, setBy] = useState("");
  const [reorder, setReorder] = useState("");
  const counting = mode === "count";
  const here = part.stock.find((st) => st.location.id === loc);
  if (adding) {
    return <NewLocationModal locations={locations} onClose={() => setAdding(false)}
                             onDone={(l) => { setMade((cur) => [...cur, l]); setLoc(l.id); setAdding(false); }} />;
  }
  const missing = !loc ? "Choose where it's kept to save." : qty === "" && reorder === "" ? "Give a quantity or a reorder point to save." : null;
  return (
    <FormModal title={`Stock: ${part.part_number}`} submitLabel="Save" canSubmit={!missing} missing={missing}
               onClose={onClose}
               onSubmit={async () => {
                 if (qty !== "" && counting) {
                   await countMaintenanceStock(part.id, { location_id: loc, counted: Number(qty), on: on || null, by });
                 } else if (qty !== "") {
                   await adjustMaintenanceStock(part.id, { location_id: loc, delta: Number(qty), on: on || null,
                     reason: Number(qty) > 0 ? "received" : "issued" });
                 }
                 if (reorder !== "") await setMaintenanceReorder(part.id, { location_id: loc, reorder_point: Number(reorder) });
                 onDone();
               }}>
      <div className="stack gap-2">
        {locations.length === 0 ? <EmptyState inline>No location yet: add the store it's kept in.</EmptyState> : (
          <Field label="Location">
            <Select value={loc} onChange={(e) => setLoc(e.target.value)}>
              <option value="">Choose…</option>
              {locations.map((l) => <option key={l.id} value={l.id}>{l.parent ? `${l.parent.name} › ` : ""}{l.name}</option>)}
            </Select>
          </Field>
        )}
        <div><Button variant="secondary" size="sm" onClick={() => setAdding(true)}><PlusIcon /> New location</Button></div>
      </div>
      <SegmentedControl label="What happened" value={mode} onChange={(v) => { setMode(v); setQty(""); }}
                        options={[{ value: "move", label: "Received or issued" }, { value: "count", label: "Counted" }]} />
      {counting ? (
        <>
          <Field label="On the shelf when counted">
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={qty} placeholder="e.g. 2" onChange={(e) => setQty(e.target.value)} />
          </Field>
          <Field label="Counted on">
            <DateInput value={on} max={workspaceToday()} onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Counted by" optional><TextInput value={by} maxLength={120} onChange={(e) => setBy(e.target.value)} /></Field>
          <p className="text-muted">
            {here?.counted ? `Last counted ${here.counted.quantity} on ${here.counted.on}. ` : "Not counted here before. "}
            Anything received or issued after the count date still stands.
          </p>
        </>
      ) : (
        <>
          <Field label="Received (+) or issued (−)"><TextInput type="number" step="any" value={qty} placeholder="e.g. 3 or -1" onChange={(e) => setQty(e.target.value)} /></Field>
          <Field label="On (default today)"><DateInput value={on} max={workspaceToday()} onChange={(e) => setOn(e.target.value)} /></Field>
        </>
      )}
      <Field label="Reorder at" optional><TextInput type="number" inputMode="decimal" min="0" step="any" value={reorder} onChange={(e) => setReorder(e.target.value)} /></Field>
    </FormModal>
  );
}
