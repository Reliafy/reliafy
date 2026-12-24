// What the Explorer shows beside the table.
import { MissionsLanding } from "../../components/MissionTable.jsx";
import { DraftPackagesPane, PackagePane } from "../../components/TaskTreeTable.jsx";
import { commonHolder } from "../../explorerTasks.js";
import SheetImportPane from "../../components/SheetImportPane.jsx";
import TreeSheetPane from "../../components/TreeSheetPane.jsx";
import MergeAssetPane from "../../components/MergeAssetPane.jsx";
import { mergeSourceKind } from "../../assetMerge.js";
import RcmImportPane from "../../components/RcmImportPane.jsx";
import { explorerPath } from "../../assetTree.js";

// What's beside (or across) the table now: packaging, a merge, the Excel sheet, an import, the pane, or the tab's details.
export function buildSide(scope) {
  const {
    navigate, params, root, phone, rcmOn, measOn, modelsOn, missionTabOn, tasksOn, opsOn, tableOn, data, assetTree, setSheet, sheet, mergeHeading,
    sheetHeading, paneHeading, pending, load, setSheetFor, sheetFor, sheetDirty, say, setTpicked, pkgPane, setPkgPane, draftAt, setDraftAt,
    tasksWithin, ptasks, whole, display, closeMerge, viewOnly, addMission, closePkgPane, sheetImported, posRow, missionsLanding, importOn, rcmSide,
    summary, measSide, modelSide, modelLandingSide, missionSide, taskSide, paneSide,
  } = scope;
  // Package… or Add to package… on the tasks picked, in the table area (a phone: the screen).
  const pkgTasks = pkgPane ? pkgPane.keys.map((k) => whole.rows.get(k)?.ref?.task).filter(Boolean) : [];
  const draftRow = tasksOn && draftAt ? whole.rows.get(draftAt.key) : null;
  const pkgSide = draftRow ? (
    <div className="rw tt-side">
      <DraftPackagesPane key={draftAt.n} holder={draftRow} phone={phone} headingRef={paneHeading}
                         onClose={() => setDraftAt(null)}
                         onDone={(text) => { say(text); setDraftAt(null); ptasks.load(); }} />
    </div>
  ) : tasksOn && pkgPane && pkgTasks.length ? (
    <div className="rw tt-side">
      <PackagePane key={pkgPane.n} kind={pkgPane.kind} tasks={pkgTasks} holder={commonHolder(whole, pkgTasks)}
                   asset={tasksWithin ? whole.rows.get(tasksWithin) : null} display={whole} phone={phone}
                   headingRef={paneHeading} onClose={closePkgPane}
                   onDone={(text) => {
                     say(text);
                     setPkgPane(null);
                     setTpicked(new Set());
                     ptasks.load();
                   }} />
    </div>
  ) : null;
  const mergeKind = assetTree ? mergeSourceKind(data?.scope) : null;
  const mergeSide = mergeKind && params.get("merge") && !tableOn ? (
    <MergeAssetPane key={root} source={{ id: root, name: data.scope.name || "", kind: mergeKind }} data={data} phone={phone}
                    headingRef={mergeHeading} readOnly={viewOnly || null} onClose={closeMerge}
                    // The merged part is revealed once the target's tree is in (its ?sel= is the same id as before).
                    onDone={({ target, text }) => { pending.current = root; navigate(explorerPath(mergeKind === "place" ? "locations" : "positions", { root: target.id, sel: root }),
                                                           { state: { note: { text, fade: true } } }); }} />
  ) : null;
  // Excel import and export: in the panel's place (Summary tab), its own screen on a phone.
  // One asset open: its branches only, never the whole register's tree.
  const sheetSide = sheet?.start === "history" && !tableOn ? (
    // Another system's export (items, failures…): not the tree's own sheet, so it has its own pane.
    <div className="rw tt-side">
      <SheetImportPane key={sheet.n} subject={data?.scope?.name || "Assets"} phone={phone} onClose={() => setSheet(null)}
                       onDone={(text) => { setSheet(null); say(text, "ok", { fade: true }); load(); }} />
    </div>
  ) : sheet && !tableOn ? (
    <TreeSheetPane key={sheet.n} start={sheet.start} branch={sheet.branch} whole={!root} phone={phone} headingRef={sheetHeading}
                   readOnly={viewOnly || null} onClose={() => setSheet(null)}
                   onChanged={(text) => { say(text, "ok", { fade: true }); load(); }} />
  ) : null;
  const importSide = importOn ? (
    <div className="rw tt-side">
      <RcmImportPane key={`${sheetFor.id}:${sheetFor.mode || "rcm"}`} position={sheetFor} mode={sheetFor.mode || "rcm"} phone={phone}
                     dirtyRef={sheetDirty} onClose={() => setSheetFor(null)} onImported={sheetImported} />
    </div>
  ) : null;
  const side = mergeSide && !phone ? mergeSide : sheetSide && !phone ? sheetSide : importSide || (opsOn ? paneSide : rcmOn ? rcmSide : measOn ? paneSide || measSide : modelsOn ? paneSide || modelSide || missionSide || modelLandingSide : missionTabOn ? paneSide || (missionsLanding ? (
      <div className="rw tt-side">
        <MissionsLanding row={display.rows.get(posRow.key) || posRow} onAdd={viewOnly ? null : () => addMission(posRow.key)} />
      </div>
    ) : missionSide)
    : tasksOn ? pkgSide || paneSide || taskSide : paneSide || (phone ? null : summary));
  Object.assign(scope, { mergeSide, sheetSide, side });
}
