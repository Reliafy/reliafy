import { useCallback, useEffect, useState } from "react";
import { countIsOld, countedText } from "../sparesYear.js";
import { formatCount } from "../format.js";
import { workspaceToday } from "../workspaceDate.js";
import { Link, useParams } from "react-router-dom";
import LoadFailed from "../components/LoadFailed.jsx";
import { getMaintenancePart, getPartStructure, getPartWhereUsed, listMaintenanceLocations } from "../api.js";
import { StockModal } from "./MaintenanceLists.jsx";
import PartStock from "../components/PartStock.jsx";
import { PartStockingModal } from "../components/PartForms.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import { ShowMe } from "../components/SectionPage.jsx";
import {
  ComponentModal, LevelModal, PositionsFromStructureModal, RollupCard, StructureTree, WhereUsedCard, removeLine,
} from "../components/MaintenanceStructure.jsx";
import { levelText } from "../sparesPlan.js";
import { holdWay, positionsPlanSummary, qtyNumber, qtyText } from "../maintenanceStructure.js";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import "./Maintenance.css";
import { PageTitle } from "../components/usePageTitle.js";
import { partsPath, partsShown } from "../redirects.js";
import { exactCost } from "../money.js";
import Loading from "../components/ui/Loading.jsx";
import Panel from "../components/Panel.jsx";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";

// One catalogue part (#435): its details and indenture level, its structure (the
// parts it's made of, expand and collapse), the quantities rolled up, and where it's
// used (the parts it's in, positions, items).
export default function MaintenancePart() {
  const viewOnly = useViewOnly();
  const { id } = useParams();
  const [part, setPart] = useState(null);
  const [structure, setStructure] = useState(null);
  const [used, setUsed] = useState(null);
  const [modal, setModal] = useState(null);
  const [made, setMade] = useState(null);
  const [error, setError] = useState(null);
  const confirm = useConfirm();
  const load = useCallback(() => {
    setError(null);
    Promise.all([getMaintenancePart(id), getPartStructure(id), getPartWhereUsed(id)])
      .then(([p, s, u]) => { setPart(p); setStructure(s); setUsed(u); })
      .catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => { setMade(null); load(); }, [load]);

  if (error && !part) return <div className="app"><LoadFailed header onRetry={() => { setError(null); load(); }} error={error} notFound="Part not found." to={partsShown() ? partsPath() : "/asset-register"} label={partsShown() ? "See all parts and stock" : "See all assets"} /></div>;
  if (!part || !structure || !used) return <div className="app"><Loading card /></div>;

  const lines = structure.tree.children || [];
  // As the stock levels do: a repairable part without a turnaround is still stocked over its lead time.
  const stockedOnTurnaround = part.repairable && part.turnaround_days != null;
  const hold = holdWay(part, used);
  const days = (n) => `${qtyNumber(n)} day${Number(n) === 1 ? "" : "s"}`;
  const remove = async (line) => {
    if (!(await confirm({ title: "Remove from the structure?", body: `${line.node.part_number} comes out of this structure${line.node.qty != null ? ` (all ${qtyText(line.node.qty)})` : ""}. The part stays in the catalogue.`, confirmLabel: "Remove line" }))) return;
    setError(null);
    try { await removeLine(line); load(); } catch (e) { setError(e.message); }
  };
  return (
    <div className="app">
      <PageTitle name={part && `${part.part_number} ${part.name}`} />
      <PageHeader
        crumbs={[{ label: "Assets", to: "/asset-register" }, partsShown() && { label: "Parts and stock", to: partsPath() }]}
        title={`${part.part_number} ${part.name}`}
        meta={[part.level, part.manufacturer_entry?.name || part.manufacturer, `${qtyNumber(part.on_hand)} on hand`, part.critical_text]
          .filter(Boolean).join(" · ")}
        id={part.id}
        actions={<>
          <button disabled={!!viewOnly} className="secondary" onClick={() => setModal("stock")}>Stock…</button>
          <button disabled={!!viewOnly} className="secondary" onClick={() => setModal("stocking")}>Lead time…</button>
          <button disabled={!!viewOnly} className="secondary" onClick={() => setModal("level")}>Indenture level</button>
          <ShowMe help={{ guide: "superseded-and-obsolete-parts" }} asHelp />
        </>}
        primary={<button disabled={!!viewOnly} onClick={() => setModal({ line: null })}>Add a part to it</button>}
      />
      <ViewOnlyNote />
      {error && <Callout tone="danger">{error}</Callout>}
      {/* The record as one Panel at page width: its parts as Panel sections (Panel.jsx). */}
      <Panel mode="inline" bare className="maint-record" ariaLabel={`${part.part_number}: the part`}>

      <Panel.Section title="Details" headingLevel={2} page>
        <dl className="maint-plate">
          <dt>Indenture level</dt><dd>{part.level || <span className="text-muted">none</span>}</dd>
          {(part.manufacturer_entry?.name || part.manufacturer) && <><dt>Manufacturer</dt><dd>{part.manufacturer_entry?.name || part.manufacturer}</dd></>}
          {part.item_class && <><dt>Item class</dt><dd>{part.item_class.name}</dd></>}
          <dt>Unit</dt><dd>{part.unit}{part.unit_cost != null && <span className="text-muted"> · {exactCost(part.unit_cost)} each</span>}</dd>
          <dt>On hand</dt><dd>{qtyNumber(part.on_hand)}{part.stock.length > 0 && (
            <span className="text-muted"> · {part.stock.map((s) => `${s.location.name}: ${qtyNumber(s.quantity)}`).join(", ")}</span>)}
            {(part.on_hand > 0 || part.counted_on) && (
              <span className={countIsOld(part, workspaceToday()) ? "maint-overdue" : "text-muted"}>
                {" "}· {countedText(part, workspaceToday())}{part.counted_on ? ` (${part.counted_on})` : ""}</span>)}</dd>
          {/* A critical spare's keep, what's usable (with what supersedes it) and how short: said as its
              parts lists and search say it. */}
          {part.critical_text && <><dt>Critical spare</dt>
            <dd className={part.critical_short ? "maint-overdue" : undefined}>{part.critical_text.replace(/^Critical spare · /, "")}</dd></>}
          {/* What its stock levels rest on: a repairable part's turnaround, else its lead time (assumed when
              left out, so it's said here, where Parts and stock works the levels out). A repairable part's lead time isn't used: only one that was given shows. */}
          {part.repairable && <><dt>Repair turnaround</dt><dd>{part.turnaround_days != null
            ? <>{days(part.turnaround_days)}<span className="text-muted"> · failed ones are repaired and come back</span></>
            : <span className="text-muted">not set</span>}</dd></>}
          {(!stockedOnTurnaround || part.lead_time_days != null) && <><dt>Lead time</dt><dd>
            {part.lead_time_days != null ? days(part.lead_time_days) : <span className="text-muted">not set{partsShown() && " · stock levels assume 30 days"}</span>}
            {partsShown() && stockedOnTurnaround && <span className="text-muted"> · stock levels use the repair turnaround</span>}</dd></>}
          {part.service_level != null && <><dt>Service level</dt><dd>{levelText(part.service_level)}</dd></>}
          {/* The settings are here and the quantity isn't: said, with where it's worked out. */}
          {hold && <><dt>Stock to hold</dt><dd><span className="text-muted">{hold.text}</span>{" "}
            {hold.links.map((l, i) => <span key={l.to + l.label}>{i > 0 && " · "}<Link to={l.to}>{l.label}</Link></span>)}</dd></>}
          {/* The same items as the list under Where used: linked to the part, or with its part number typed in. */}
          <dt>Items of it</dt><dd>{formatCount(used.counts.items)}{used.counts.items > part.items && (
            <span className="text-muted"> · {formatCount(used.counts.items - part.items)} with the part number typed in, not linked</span>)}</dd>
          {part.superseded_by && <><dt>Superseded by</dt><dd><Link to={`/asset-register/parts/${part.superseded_by.id}`}>{part.superseded_by.part_number}</Link></dd></>}
          {part.external_id && part.external_id !== part.part_number && <><dt>ID in the other system</dt><dd>{part.external_id}</dd></>}
          {part.notes && <><dt>Notes</dt><dd>{part.notes}</dd></>}
        </dl>
      </Panel.Section>

      <PartStock part={part} viewOnly={viewOnly} onChanged={load} />

      <Panel.Section title="Structure" headingLevel={2} page aside={<><div className="maint-row mt-0">
            {lines.length > 0 && <button disabled={!!viewOnly} className="secondary" onClick={() => setModal("positions")}>Create positions from it</button>}
            <button disabled={!!viewOnly} className="secondary" onClick={() => setModal({ line: null })}>Add a part</button>
          </div></>}>
        {lines.length === 0 ? (
          <EmptyState inline>Nothing inside it yet. Add the parts it's made of (assemblies, replaceable units, components),
            each with how many go into one{partsShown() ? <>, or import a BOM on the <Link to={partsPath()}>Parts page</Link></> : ""}.</EmptyState>
        ) : (
          <>
            <p className="text-muted">{structure.counts.parts} part{structure.counts.parts === 1 ? "" : "s"} in {structure.counts.depth} level{structure.counts.depth === 1 ? "" : "s"} below it.
              {structure.truncated && " A large structure: some lines aren't drawn."}</p>
            <StructureTree tree={structure.tree} showTop={false}
                           onEdit={viewOnly ? null : (line) => setModal({ line })} onRemove={viewOnly ? null : remove} />
          </>
        )}
        {made && <p className="text-muted">{positionsPlanSummary(made)}{made.top && <> <Link to={`/asset-register/positions/${made.top}`}>Open the top one</Link>.</>}</p>}
      </Panel.Section>

      {lines.length > 0 && <RollupCard structure={structure} />}
      <WhereUsedCard used={used} />

      {modal?.line !== undefined && (
        <ComponentModal part={part} line={modal.line} onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />
      )}
      {modal === "stock" && <StockForm part={part} onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />}
      {modal === "stocking" && <PartStockingModal part={part} onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />}
      {modal === "level" && <LevelModal part={part} onClose={() => setModal(null)} onDone={() => { setModal(null); load(); }} />}
      {modal === "positions" && (
        <PositionsFromStructureModal structure={structure} onClose={() => setModal(null)}
                                     onDone={(r) => { setModal(null); setMade(r); load(); }} />
      )}
      </Panel>
    </div>
  );
}

// The part's stock form (receive, issue or count at a store), as on the parts list.
function StockForm({ part, onClose, onDone }) {
  const [locations, setLocations] = useState(null);
  useEffect(() => {
    listMaintenanceLocations().then((d) => setLocations((d.locations || []).filter((l) => !l.retired)))
      .catch(() => setLocations([]));
  }, []);
  if (!locations) return null;
  return <StockModal part={part} locations={locations} onClose={onClose} onDone={onDone} />;
}
