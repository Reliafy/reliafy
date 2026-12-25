import Button from "../components/ui/Button.jsx";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { listItemsOfProducts, listMaintenancePlaces } from "../api.js";
import { TreeCapNotice, useCapReached } from "../components/StorageCap.jsx";
import RegisterList, { CountCell } from "../components/RegisterList.jsx";
import { ListFilter } from "../components/SectionToolbar.jsx";
import { PlusIcon } from "../components/LibRows.jsx";
import { DeletedToast, useDeleteTree } from "../components/DeleteTree.jsx";
import { fmtDate } from "../components/MaintenanceParts.jsx";
import { NewLocationModal } from "./MaintenanceLists.jsx";
import TreeSheetPane from "../components/TreeSheetPane.jsx";
import AssetSearchResults from "../components/AssetSearchResults.jsx";
import { itemPagePath } from "../products.js";
import usePhone from "../usePhone.js";
import {
  ASSET_TYPES, NOT_PLACED_PATH, assetNameText, assetOpenPath, assetRows, assetsSummary, dueText, itemHitText, openWorkPath,
  placePath, strayPositions,
} from "../maintenanceAssets.js";
import { pickAssetText } from "../explorerTabs.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useCmms } from "../RolesProvider.jsx";
import { DUE_HORIZON_KEY, dueDays, dueHorizonOf, dueWithinText } from "../maintenanceOrders.js";
import { rememberHorizon, rememberedHorizon } from "../horizon.js";
import DueHorizon from "../components/DueHorizon.jsx";
import "./Maintenance.css";
import { MaintenanceNote, useViewOnly } from "../components/MaintenanceDoor.jsx";

const HELP = { guide: "build-your-asset-tree" };

// Assets (the menu entry's landing page): the assets themselves, the roots of the
// register: the top-level places (a house, a site, a plant), each with what it
// holds anywhere inside it, and beside them each piece of equipment at no place
// yet (the top of its own tree), A to Z, a type filter picking either kind. Any
// positions at no place that no listed equipment holds are one row at the end,
// opening the Explorer filtered to them. Opening an asset opens the Explorer on it; Parts and stock
// and Classes are tabs there. The same page as Products (RegisterList), with
// the maintenance columns: open work and what's due. The search finds the assets
// by name, and under them the positions (name or tag) and items (name or serial)
// inside them; the items of your products (built from one) are one row at the end
// too, opening in place to list them.
export default function MaintenanceAssets() {
  const treeOnly = useViewOnly({ tree: true });
  const navigate = useNavigate();
  // With the tree and failure reports alone: no due dates, open work or products, the rest of Maintenance's.
  const cmms = useCmms();
  const [view, setView] = useState(null);
  const [modal, setModal] = useState(false);
  const full = useCapReached("tree_lines", view); // the Free plan's limit on the tree
  const [error, setError] = useState(null);
  // How far ahead the Due column looks: this viewer's choice (the same as Orders' and Home's), else 30 days.
  const [horizon, setHorizon] = useState(() => dueHorizonOf(rememberedHorizon(DUE_HORIZON_KEY)));
  const days = dueDays(horizon);
  const reload = useCallback(() => {
    setError(null);
    listMaintenancePlaces(days).then(setView).catch((e) => setError(e));
  }, [days]);
  useEffect(() => reload(), [reload]);
  const changeHorizon = (h) => {
    setHorizon(h);
    rememberHorizon(DUE_HORIZON_KEY, h);
  };
  // The items of your products: built from one, or of a product's part (null while loading).
  const [productItems, setProductItems] = useState(null);
  const [itemsOpen, setItemsOpen] = useState(false);
  useEffect(() => {
    if (cmms) listItemsOfProducts().then((d) => setProductItems(d.items || [])).catch(() => setProductItems([]));
  }, [cmms]);
  // Delete… on a row: the asset with everything at it ({id, name}), then the toast with Undo.
  const deleteTree = useDeleteTree();
  const onDelete = async (p) => {
    const done = await deleteTree({ kind: p.kind === "unplaced" ? "position" : "location", id: p.id, name: p.name });
    if (done) { setDeleted(done.toast); reload(); }
  };
  const location = useLocation();
  const [deleted, setDeleted] = useState(() => location.state?.deleted || null);
  // Sent here from the Explorer with no asset in its address (the Explorer is always one asset):
  // say to pick one, and open it with what that address asked for (its tab, a pane).
  const [fromExplorer] = useState(() => (typeof location.state?.fromExplorer === "string" ? location.state.fromExplorer : null));
  useEffect(() => {
    // Shown once: a reload of the page doesn't bring the toast back.
    if (location.state?.deleted || location.state?.fromExplorer != null) navigate(`${location.pathname}${location.search}`, { replace: true, state: null });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Excel import and export of every asset's tree (the Explorer is one asset at a time, so the
  // whole register's sheet lives here): under the header, in the list's place on a phone.
  const phone = usePhone();
  const [sheet, setSheet] = useState(null);
  const openSheet = (start) => setSheet((x) => ({ start, n: (x?.n || 0) + 1 }));
  const menu = (
    <>
      <button disabled={!!treeOnly} type="button" className="ovm-item" onClick={() => openSheet("import")}>Import from Excel…</button>
      <button type="button" className="ovm-item" onClick={() => openSheet("export")}>Export to Excel…</button>
    </>
  );
  useEffect(() => {
    if (!sheet) return undefined;
    const esc = (e) => { if (e.key === "Escape" && !e.defaultPrevented) setSheet(null); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [sheet]);
  const sheetPane = sheet && (
    <div className="reg-sheet">
      <TreeSheetPane key={sheet.n} start={sheet.start} phone={phone} onClose={() => setSheet(null)}
                     onChanged={() => reload()} />
    </div>
  );

  const workOrders = useWorkManagementOn() && cmms;
  const stray = strayPositions(view);
  const all = useMemo(() => assetRows(view), [view]);
  // The type filter: shown when both places and equipment with no place are listed.
  const [type, setType] = useState("");
  const kinds = new Set((all || []).map((r) => r.kind));
  const typeFilter = (kinds.size > 1 || type) && (
    <ListFilter label="Type" value={type} onChange={setType} options={[{ value: "", label: "All types" }, ...ASSET_TYPES]} />
  );
  // The horizon the answer was read for, in words ("30 days", "6 weeks").
  const within = dueWithinText(view?.horizon_days, horizon);
  const filters = <>{typeFilter || null}{cmms && <DueHorizon label="Due within" value={horizon} onChange={changeHorizon} />}</>;
  const newAsset = <button disabled={!!treeOnly} onClick={() => setModal(true)}><PlusIcon /> New asset</button>;
  const columns = [
    { key: "positions", label: "Positions", num: true, cell: (p) => p.positions },
    { key: "items", label: "Items", num: true, cell: (p) => p.items },
    // Work management off (workManagement.js): no open-work column.
    workOrders && {
      key: "work", label: "Open work", num: true,
      cell: (p) => <CountCell n={p.open_work_orders} to={p.id && p.kind === "place" ? openWorkPath(p.id) : null}
                              label={`${p.open_work_orders} open work order${p.open_work_orders === 1 ? "" : "s"} at ${p.name}`} />,
    },
    cmms && { key: "due", label: `Due in ${within}`, cell: (p) => <Due row={p} today={view?.today} /> },
  ].filter(Boolean);
  // Only with every kind shown: the row is about positions at no place.
  const notPlaced = stray > 0 && type !== "place" && (
    <tr className="is-clickable maint-not-placed" onClick={() => navigate(NOT_PLACED_PATH)}>
      <td>
        <Link to={NOT_PLACED_PATH} className="lib-name maint-node-name" onClick={(e) => e.stopPropagation()}>
          Not at a place yet</Link>
        <div className="text-muted sm">Other positions with no place set. Set one on a position's page, or on the position above it.</div>
      </td>
      {columns.map((c) => (
        <td key={c.key} className={c.num ? "num" : undefined} data-label={c.label}>
          {c.key === "positions" ? stray : <span className="text-muted sm">—</span>}
        </td>
      ))}
      <td />
    </tr>
  );

  const ofProducts = productItems?.length > 0 && !type && (
    <>
      <tr className="is-clickable maint-not-placed reg-products-row" onClick={() => setItemsOpen((o) => !o)}>
        <td>
          <button type="button" className="plain reg-disclose" aria-expanded={itemsOpen}
                  onClick={(e) => { e.stopPropagation(); setItemsOpen((o) => !o); }}>
            <span aria-hidden="true" className="reg-disclose-mark">{itemsOpen ? "▾" : "›"}</span> Items of your products
          </button>
          <div className="text-muted sm">Each item built from a product, by serial. Open one for its page and its tree.</div>
        </td>
        {columns.map((c) => (
          <td key={c.key} className={c.num ? "num" : undefined} data-label={c.label}>
            {c.key === "items" ? productItems.length : <span className="text-muted sm">—</span>}
          </td>
        ))}
        <td />
      </tr>
      {itemsOpen && productItems.map((it) => {
        const t = itemHitText(it);
        return (
          <tr key={it.id} className="is-clickable reg-child" onClick={() => navigate(itemPagePath(it.id))}>
            <td colSpan={columns.length + 2}>
              <Link to={itemPagePath(it.id)} className="lib-name maint-node-name" onClick={(e) => e.stopPropagation()}>{t.title}</Link>
              <div className="text-muted sm reg-sub" title={t.sub}>{t.sub}</div>
            </td>
          </tr>
        );
      })}
    </>
  );

  return (
    <>
      <RegisterList
        title="Assets"
        purpose={fromExplorer != null ? pickAssetText(fromExplorer)
          : "The places and equipment you look after, and everything in each."}
        help={HELP} primary={newAsset} menu={menu} pane={sheetPane} note={!sheet && <MaintenanceNote limit={full ? <TreeCapNotice hit={full} /> : null} />}
        loadError={error} onRetry={reload} rows={all} noun={["asset", "assets"]} filter={filters}
        keep={type ? (p) => p.kind === type : null}
        count={assetsSummary(view)} search={(p) => [p.name, p.tag, p.description, p.kind === "unplaced" ? "not at a place yet" : ""]}
        name={(p) => ({ to: assetOpenPath(p.id, fromExplorer || "", p.kind), ...assetNameText(p) })}
        columns={columns} after={notPlaced || ofProducts ? <>{notPlaced || null}{ofProducts || null}</> : null}
        found={(q, shown) => <AssetSearchResults query={q} shown={shown} />}
        placeholder="Name, tag or serial…"
        // Merge into another asset… opens the asset in the Explorer with the merge pane beside its tree.
        // Equipment at no place: Set a place… opens its own page, where the place is set.
        rowMenu={(p) => [
          { id: "open", label: "Open", onSelect: () => navigate(assetOpenPath(p.id, fromExplorer || "", p.kind)) },
          ...(treeOnly ? [] : [{ separator: true },
          p.kind === "unplaced"
            ? { id: "place", label: "Set a place…", onSelect: () => navigate(`/asset-register/positions/${p.id}`) }
            : { id: "merge", label: "Merge into another asset…", onSelect: () => navigate(assetOpenPath(p.id, "merge=1")) },
          { separator: true },
          { id: "delete", label: "Delete…", danger: true, onSelect: () => onDelete(p) }]),
        ]}
        empty={{
          title: "No assets yet",
          text: "An asset is a place you look after: a house, a site, a plant. Add one, then add the rooms or areas inside it and say where each position is. Have an equipment list already? Import it from Excel or CSV.",
          sample: <Button variant="secondary" onClick={() => openSheet("import")}>Import from Excel…</Button>,
          guide: "How the asset tree works",
        }}
      />
      {modal && <NewLocationModal asset locations={[]} onClose={() => setModal(false)}
                                  onDone={(l) => navigate(placePath(l.id))} />}
      {deleted && <DeletedToast key={deleted.id} deleted={deleted} onClose={() => setDeleted(null)} onRestored={reload} />}
    </>
  );
}

function Due({ row, today }) {
  const { text, overdue } = dueText(row, fmtDate, today);
  return (
    <>
      <span className={row.due ? undefined : "text-muted sm"}>{text}</span>
      {overdue && <div className="maint-overdue">{overdue}</div>}
    </>
  );
}
