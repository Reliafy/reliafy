// The Explorer's panel heading and tabs.
import { rollupText as measRollup } from "../../explorerMeasurements.js";
import { MissionRollup } from "../../components/MissionTable.jsx";
import { positionMissionActions, headRollupText as missionHeadRollup, newMissionLabel } from "../../explorerMissions.js";
import { rollupText as taskRollup, NO_MODE_FILTER, tasksWithoutMode } from "../../explorerTasks.js";
import { opsHeadline } from "../../components/OperationsTable.jsx";
import ForecastLinks from "../../components/ForecastLinks.jsx";
import { rollupText as modelRollup, classModelHint } from "../../explorerModels.js";
import { HeaderTabs, SlimHeader, fullPagePath } from "../../components/TreeDetail.jsx";
import { RollupBadges } from "../../components/RcmStatusBadge.jsx";
import { cellRow, isRcmRow } from "../../explorerRcm.js";
import { rowKind, tabsFor } from "../../explorerTabs.js";
import { PlusIcon } from "../../components/LibRows.jsx";
import { explorerRowMenu } from "../../explorerMenu.js";
import { NEVER_FAILS, rollupOf } from "./pieces.js";
import MoreMenu from "../../components/ui/MoreMenu.jsx";

// The panel's heading (the row picked, its way up, the tab's menu) and its tabs.
export function buildHead(scope) {
  const {
    root, phone, tab, fmeaOn, rcmOn, measOn, modelsOn, missionTabOn, tasksOn, opsOn, tableOn, heading, headingRef, tabMenu, rcm, panel, message,
    setTfilters, base, meas, pmodels, pops, pmissions, ptasks, whole, display, focusRow, setTab, reveal, openPane, leavePane, crumbGo, above,
    viewOnly, designScope, addMission, missionAction, addTaskAt, treeChangesOf, tabActions, rowAction, posRow, fullButton, msg, summaryRow, rcmMenu,
    columns, exportMenu, measMenu, measColumns, measAdd, modelMenu, modelColumns, taskHolder, taskMenu,
  } = scope;
  // The panel heading's ⋯: the same menu as the row's (right-click, its ⋯), with what the tab adds
  // for the heading (Columns…, Export CSV, Trade rates…, Open the full page) among the row's own
  // actions: one list for one row, never a third.
  const headMenu = (row, extras = []) => {
    const list = (extras || []).filter(Boolean);
    if (!row) return list;
    const own = tabActions(row) || [];
    const ids = new Set(own.flatMap((it) => [it.id, ...(it.items || []).map((s) => s.id)]));
    const more = list.filter((it) => !it.separator && !ids.has(it.id))
      .map((it) => ({ ...it, add: false, ...(it.disabled && !it.reason ? { reason: it.title || "Not available for this row." } : {}) }));
    // Every account has the full pages: each shows what the account can use (RolesProvider useCmms).
    // A product's page is its design's own full page (an asset's page would offer to fit and order work on it).
    const page = designScope && row.key === root ? null : fullPagePath(row);
    const items = explorerRowMenu(row, [...own, ...more, ...(page ? [{ id: "open-full", label: "Open the full page", to: page }] : [])], { tree: treeChangesOf(row) });
    const bind = (it) => (it.separator ? it : {
      ...it, onSelect: it.onSelect || (it.to ? undefined : () => rowAction(row, it.id)), ...(it.items ? { items: it.items.map(bind) } : {}),
    });
    return items.map(bind);
  };
  const exportButton = exportMenu && <MoreMenu text="Export" label={`Export ${posRow.ref.name || "this position"}`} items={exportMenu} />;
  const openDuty = () => leavePane().then((ok) => ok && openPane("plan", { id: posRow.key, name: posRow.ref.name || "(no name)" }));
  const dutyWord = pops.byId.get(posRow?.key)?.duty?.source === "own" ? "Change duty" : "Set duty";
  const head = phone ? null : opsOn ? posRow && (posRow.type === "pos" || posRow.type === "item") && (
    <SlimHeader display={whole} row={posRow} onSelect={reveal} onCrumb={(k) => crumbGo(k, reveal)} above={above}
                headingRef={headingRef} fullScreenButton={fullButton} message={msg} heading={heading}
                meta={pops.data ? (() => {
                  const line = posRow.type === "item" ? "Runs as the position it's fitted to" : opsHeadline(pops.byId.get(posRow.key));
                  return <span className="tt-rollup mt-rollup" title={typeof line === "string" ? line : undefined}>{line}</span>;
                })() : null}
                actions={posRow.type === "pos" ? <>
                  {!viewOnly && pops.data && (
                    // The visible way to say how it runs (the duty's grey text had to be guessed at).
                    <button type="button" className="secondary sm" onClick={openDuty}
                            aria-label={`${dutyWord} for ${posRow.ref.name || "this position"}`}>{dutyWord}…</button>
                  )}
                  {!designScope && <ForecastLinks row={posRow} root={root || null} tab={tab} />}
                </> : null}
                menu={headMenu(posRow, posRow.type === "pos" && !viewOnly ? [{ id: "ops-plan", label: "Operating plan…", onSelect: openDuty }] : [])} />
  ) : tasksOn ? taskHolder && (
    <SlimHeader display={whole} row={posRow} onSelect={reveal} onCrumb={(k) => crumbGo(k, reveal)} above={above}
                headingRef={headingRef} fullScreenButton={fullButton} message={msg} heading={heading}
                meta={ptasks.tasks ? <span className="tt-rollup mt-rollup">{taskRollup(taskHolder, true)}</span> : null}
                actions={<>
                  {!viewOnly && (
                    // The visible way to add a task here (the persona runs, Dec 2026: Add task… only in the ⋯ went unfound).
                    <button type="button" className="secondary sm" onClick={() => addTaskAt(taskHolder)}
                            aria-label={`Add a task to ${taskHolder.ref?.name || "this position"}`}><PlusIcon /> Add task…</button>
                  )}
                  {exportButton}
                </>}
                menu={headMenu(posRow, taskMenu)} />
  ) : missionTabOn ? posRow && posRow.type === "pos" && (
    <SlimHeader display={whole} row={posRow} onSelect={reveal} onCrumb={(k) => crumbGo(k, reveal)} above={above}
                headingRef={headingRef} fullScreenButton={fullButton} message={msg} heading={heading}
                meta={pmissions.links ? (
                  <span className="tt-rollup mt-rollup"
                        title={(display.rows.get(posRow.key)?.mall?.missions || 0) > 0 ? missionHeadRollup(display.rows.get(posRow.key) || posRow) : undefined}>
                    {(display.rows.get(posRow.key)?.mall?.missions || 0) > 0
                      ? <MissionRollup text={missionHeadRollup(display.rows.get(posRow.key) || posRow)} label={newMissionLabel(posRow.ref.name)}
                                       onAdd={viewOnly ? null : () => addMission(posRow.key)} />
                      : "No missions here"}
                  </span>
                ) : null}
                menu={headMenu(posRow, positionMissionActions(display.rows.get(posRow.key) || posRow, { viewOnly }).map((it) => ({
                  ...it, label: it.id === "mission-new" || it.id === "mission-none" ? newMissionLabel(posRow.ref.name) : it.label, title: it.reason || it.title,
                  onSelect: () => missionAction(display.rows.get(posRow.key) || posRow, it.id) })))} />
  ) : modelsOn ? posRow && posRow.type === "pos" && (
    <SlimHeader display={whole} row={posRow} onSelect={reveal} onCrumb={(k) => crumbGo(k, reveal)} above={above}
                headingRef={headingRef} fullScreenButton={fullButton} message={msg} heading={heading}
                meta={pmodels.links ? (
                  <span className="tt-rollup mt-rollup">
                    {modelRollup(posRow, false) || classModelHint(display.rows.get(posRow.key) || posRow, pmodels.classModels)
                      || (posRow.ref.never_fails ? NEVER_FAILS : pmodels.pending.has(posRow.key) ? "Updating…" : "No models here yet")}
                    {/* The missions here and below, and how many are worked out (none: nothing said). */}
                    {pmissions.links && (display.rows.get(posRow.key)?.mall?.missions || 0) > 0 && (
                      <>{" · "}<MissionRollup text={missionHeadRollup(display.rows.get(posRow.key))}
                                              onAdd={viewOnly ? null : () => addMission(posRow.key)} /></>
                    )}
                  </span>
                ) : null}
                menu={headMenu(posRow, modelMenu)} popover={modelColumns} />
  ) : measOn ? posRow && posRow.type === "pos" && (
    <SlimHeader display={whole} row={posRow} onSelect={reveal} onCrumb={(k) => crumbGo(k, reveal)} above={above}
                headingRef={headingRef} fullScreenButton={fullButton} message={msg} heading={heading}
                meta={meas.data ? (
                  <span className="tt-rollup mt-rollup">
                    {measRollup(posRow, false) || (viewOnly || designScope ? "Nothing measured here yet" : (
                      <span className="mt-rollup-in"><span className="mt-rollup-text">Nothing measured here yet{" · "}</span>
                        <button type="button" className="link mt-add-mission" onClick={() => measAdd(posRow, "add-counter")}>Add a counter…</button></span>
                    ))}
                  </span>
                ) : null}
                actions={!viewOnly ? (
                  // The visible way to add one: only in the ⋯, it went unfound, as Add task… had.
                  <button type="button" className="secondary sm" onClick={() => measAdd(posRow, "add-point")}
                          aria-label={`Add a measuring point to ${posRow.ref?.name || "this position"}`}><PlusIcon /> Add a measuring point…</button>
                ) : null}
                menu={headMenu(posRow, measMenu)} popover={measColumns} />
  ) : rcmOn ? posRow && posRow.type === "pos" && (
    <SlimHeader display={whole} row={posRow} onSelect={reveal} onCrumb={(k) => crumbGo(k, reveal)} above={above}
                headingRef={headingRef} fullScreenButton={fullButton} message={msg} heading={heading}
                meta={rcm?.positions ? <span className="tt-rollup"><RollupBadges rollup={rollupOf(rcm, posRow.key, whole)} gap={fmeaOn ? null : {
                  // Hidden (0) when the tasks can't be read: the chip never puts an error on the page.
                  n: ptasks.error ? 0 : tasksWithoutMode(base?.rows, posRow.key, ptasks.tasks || []),
                  onClick: () => { setTfilters(NO_MODE_FILTER); setTab("maintenance"); },
                }} /></span> : null}
                actions={exportButton} menu={headMenu(posRow, rcmMenu)} popover={columns} />
  ) : summaryRow && (
    <SlimHeader display={whole} row={summaryRow} onSelect={reveal} onCrumb={(k) => crumbGo(k, reveal)} above={above}
                headingRef={headingRef} fullScreenButton={fullButton} heading={heading} menu={headMenu(summaryRow, tabMenu || [])}
                meta={rowKind(summaryRow) ? <span className="tt-kind text-muted xs">{rowKind(summaryRow)}</span> : null}
                message={message?.fade ? msg : null} />
  );
  // On a tree-table tab the tabs are for the position picked; any other row that has the tab on
  // show (an item on the Measurements tab) keeps them too, so picking a row never takes them away.
  const tabsRow = tableOn ? (posRow && (posRow.type === "pos" || tabsFor(posRow).some((t) => t.id === tab)) ? posRow : null) : summaryRow;
  const headTabs = !phone && tabsRow && <HeaderTabs row={tabsRow} tab={tab} onTab={setTab} />;
  const detailsRow = rcmOn && panel && isRcmRow(focusRow) && focusRow.type !== "cause" && focusRow.type !== "nofail" ? cellRow(focusRow) : null;
  Object.assign(scope, { headMenu, head, headTabs, detailsRow });
}
