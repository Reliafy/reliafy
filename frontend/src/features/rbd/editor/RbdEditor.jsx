// The RBD editor's top component: it holds the open tab and what's shown beside the canvas, calls
// the hooks that hold the rest (in the order their effects must run), and lays out the builder
// and the result tabs. Every page imports it through components/RbdEditor.jsx.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ReactFlowProvider } from "reactflow";
import Select from "../../../components/Select.jsx";
import RbdMaintenancePlan from "../../../components/RbdMaintenancePlan.jsx";
import RbdPhasesPane from "../../../components/RbdPhasesPane.jsx";
import {
  RbdCcfContext, RbdCountedContext, RbdRenameContext, RbdRepairableContext, RbdUnitContext, RbdVoteFixContext, RbdModelNamesContext,
  RbdCalcDataContext, RbdSafetyContext,
} from "../../../components/RbdNodes.jsx";
import Button from "../../../components/ui/Button.jsx";
import Reason from "../../../components/ui/Reason.jsx";
import SegmentedControl from "../../../components/ui/SegmentedControl.jsx";
import { cardClass } from "../../../components/ui/Card.jsx";
import Tabs from "../../../components/ui/Tabs.jsx";
import { builderWidthClass } from "../../../rbdEditorLayout.js";
import { rbdDirty } from "../../../rbdSaveState.js";
import { hasBlocks } from "../../../rbdReadiness.js";
import { idleEnds } from "../../../rbdMission.js";
import { calcDataById } from "../../../rbdTreePlan.js";
import { testEvery } from "../../../rbdMaintenancePlan.js";
import { choiceAsk } from "../../../urlAsks.js";
import usePhone from "../../../usePhone.js";
import AddBlockMenu from "./AddBlockMenu.jsx";
import { SAMPLE_SUFFIX, TIME_UNITS } from "./constants.js";
import EditorCanvas from "./EditorCanvas.jsx";
import EditorDialogs from "./EditorDialogs.jsx";
import EditorToolbar from "./EditorToolbar.jsx";
import MoreMenu from "./MoreMenu.jsx";
import ResultPanels from "./ResultPanels.jsx";
import useAddBlock from "./useAddBlock.js";
import useBlockDialogs from "./useBlockDialogs.js";
import useBlockOps from "./useBlockOps.js";
import useCanvasMenu from "./useCanvasMenu.js";
import useCanvasView from "./useCanvasView.js";
import useCcfGroups from "./useCcfGroups.js";
import useConnectBlocks from "./useConnectBlocks.js";
import useDiagramHistory from "./useDiagramHistory.js";
import useDiagramState from "./useDiagramState.js";
import useEditorKeys from "./useEditorKeys.js";
import useExport from "./useExport.js";
import useFoldedUnits from "./useFoldedUnits.js";
import { pictureWords } from "../../../diagramPicture.js";
import useOpenDiagram from "./useOpenDiagram.js";
import useSaving from "./useSaving.js";
import useTreePlan from "./useTreePlan.js";
import useUnits from "./useUnits.js";
import useValidation from "./useValidation.js";

export { CCF_TIP, SAMPLE_SUFFIX } from "./constants.js";

// ?tab=<id> (the MCP tools' links: outages; a scripted demonstration's: calc, tree…) opens the
// builder on that tab (urlAsks.js).
const URL_TABS = ["builder", "calc", "tree", "design", "targets", "outages"];
const initialTab = () => choiceAsk("tab", URL_TABS, "builder");
// The result tabs; on a phone the row scrolls, with a cue on the hidden side.
const RBD_TABS = [
  { id: "builder", label: "Builder" },
  { id: "calc", label: "Calculator", wt: "rbd-tab-calc" },
  { id: "tree", label: "Fault tree" },
  { id: "design", label: "Design", title: "How many copies of each block: most reliable within a budget, or cheapest to reach a target" },
  { id: "targets", label: "Targets", title: "What each block needs for the system to meet a target" },
  { id: "outages", label: "Outage history" },
];

function Builder({ rbdId, imported, embedded = false, pane = null, onSaved, onMeta, onTab, onDirty, onDraft = null, addModel = null, onModelAdded, onLoadError }) {
  const [connectHint, setConnectHint] = useState(""); // transient note from the C shortcut
  const startsNew = !rbdId && !imported?.graph && !addModel;
  // The calculator's As of now (blocks' states), for the phased mission beside it.
  const [asOfState, setAsOfState] = useState(null);
  // The Calculator's "Running time" (null until it has one): the fault tree opens at the same time.
  const [calcTime, setCalcTime] = useState(null);
  // That time when it was asked for, not worked out: Design and Targets start at it too.
  const [askedTime, setAskedTime] = useState(null);
  const onCalcTime = useCallback((t, typed) => { setCalcTime(t); setAskedTime(typed ? t : null); }, []);
  // ?tab=outages is the page's: in the Explorer, ?tab= is the Explorer's own.
  // The Maintenance plan (repairable): a table under the canvas, the one place planned work is edited.
  const [planOpen, setPlanOpen] = useState(false);
  // The Phased mission pane, beside the canvas (a sheet on a phone): the diagram stays in view, and
  // editable, while each phase's blocks are picked.
  const [phasesOpen, setPhasesOpen] = useState(false);
  const phone = usePhone();
  const [tab, setTab] = useState(() => (embedded ? "builder" : initialTab())); // 'builder' | 'calc' | 'tree' | 'design' | 'targets' | 'outages'
  // The canvas fills the frame; the result tabs scroll with the page (#311).
  useEffect(() => { onTab?.(tab); }, [onTab, tab]);
  // A tab's empty state (#271) sends the user back to the canvas — or, on a
  // read-only diagram, to save a copy (or, unsaved, to save it): the dialog
  // opens over the Builder.
  const toBuilder = useCallback(() => setTab("builder"), []);
  // A design applied from the Design tab holds autosave until the user saves (useSaving).
  const [autosaveHeld, setAutosaveHeld] = useState(false);
  // The hooks below run in this order on purpose: their effects run in it (a diagram just loaded
  // is rebased before it is checked, saved or opened again).
  const {
    wrapper, builderRef, shellRef, fullBtnRef, moreBtnRef, full, toggleFull, exitFull, builderW, canvasH,
    fitWhenMeasured, fitView, movedRef, ownsKey, refitSoon, screenToFlowPosition, getNodes, getEdges, deleteElements,
  } = useCanvasView({ embedded, phasesOpen, phone, tab });
  const {
    nodes, setNodes, onNodesChange, edges, setEdges, onEdgesChange,
    savedRbdId, setSavedRbdId, savedRbdName, setSavedRbdName, savedRbdUpdatedAt, setSavedRbdUpdatedAt,
    savedRbdEdited, setSavedRbdEdited, savedCalcTime, linkedModelNames, savedRbdReadOnly, setSavedRbdReadOnly,
    rbdUnit, setRbdUnit, askUnit, setAskUnit, repairable, setRepairable, ccfGroups, setCcfGroups,
    diagramCosts, setDiagramCosts, policies, setPolicies, setProduction, mission, setMission,
    conditions, setConditions, tabKept, setTabKept, network, countedMeasures, costsField, setMode, setSafety,
    idRef, newId, rebaseRef, changedOnOpenRef, liveRef, saveGraph, snapNow, saveGraphRef,
    loadGraph, applyGraph, restoreGraph, applyDesign,
  } = useDiagramState({ startsNew, startsNetwork: startsNew && !embedded && choiceAsk("kind", ["network"]) === "network",
    fitWhenMeasured, setAutosaveHeld });
  const { unitsAt, setUnits, setCount } = useUnits({ nodes, setNodes, edges, setEdges, ccfGroups, setCcfGroups, costsField, newId, fitWhenMeasured, setConnectHint });
  // Identical units are drawn as one box: ``units.drawn`` is what the canvas shows, and everything else reads the
  // diagram itself. React Flow's own getNodes and getEdges give what's drawn, so they're only for the view.
  const units = useFoldedUnits({ nodes, setNodes, edges, ccfGroups, costsField, savedRbdId, rebaseRef, liveRef, fitWhenMeasured });
  const nodesNow = useCallback(() => liveRef.current.nodes, [liveRef]);
  const edgesNow = useCallback(() => liveRef.current.edges, [liveRef]);
  const {
    onEdgesChangeVotes, makeRepeatOf, keepSeparate, keepAllNeeded, fixVote, autoLayout, changeKind, setNodeState, addComponent,
    makeKNode, makeBlock, dropBlock, addKNode, addBlock, cloneNode, repeatNode, handleNodesChange, deleteNode, deleteBlocks,
    deleteEdge, everyInstant, toggleAllInstant, groupNames,
  } = useBlockOps({
    nodes, edges, setNodes, setEdges, onNodesChange, onEdgesChange, getNodes: nodesNow, getEdges: edgesNow, repairable, idRef, newId,
    fitWhenMeasured, setConnectHint, network, setMode, inView: units.inView,
  });
  const { blockChanges, lineChanges, showBlock } = units;
  const onDrawnNodes = useCallback((changes) => handleNodesChange(blockChanges(changes)), [handleNodesChange, blockChanges]);
  const onDrawnEdges = useCallback((changes) => onEdgesChangeVotes(lineChanges(changes)), [onEdgesChangeVotes, lineChanges]);
  const {
    menu, setMenu, closeMenu, modal, setModal, modalNodeId, setModalNodeId, connectFrom, setConnectFrom,
    knodeCtx, setKnodeCtx, countCtx, setCountCtx, standbyCtx, setStandbyCtx, loadshareCtx, setLoadshareCtx,
    setSubsystemNodeId, saveFromTab, openBlockModel, openLife, freshId, unitIds, setUnitIds, togetherIds, setTogetherIds, editTogether, placeNewRef, placeVoteRef, submitKnode, submitCount,
    askCount, submitStandby, submitLoadshare, pickSubsystem, setNodeModel, onNodeDoubleClick,
  } = useBlockDialogs({
    liveRef, setTab, setNodes, getEdges: edgesNow, makeKNode, addKNode, makeBlock, dropBlock, setUnits, unitsOf: units.unitsOf, showBlock,
  });
  const { treePlan, calcNodes } = useTreePlan({ savedRbdId, nodes, rbdUnit, repairable, liveRef });
  // Tree-linked blocks' chips show the plan they're calculated with, not their own unused one.
  const calcData = useMemo(() => calcDataById(nodes, calcNodes), [nodes, calcNodes]);
  const idle = useMemo(() => idleEnds({ nodes, edges, network: mission.network }), [nodes, edges, mission.network]);
  const { history, savedSnap, setSavedSnap, rebasing, dirty, dirtySinceStep, stepHistory, undo, redo } = useDiagramHistory({
    nodes, saveGraph, snapNow, saveGraphRef, rebaseRef, changedOnOpenRef, restoreGraph, setConnectHint,
  });
  // An unsaved diagram's canvas, for the page to keep over a reload (views/RbdBuilder.jsx).
  useEffect(() => {
    // Only once it differs from what was opened: an untouched starter isn't "your edits".
    if (onDraft && !savedRbdId && rbdDirty({ rebasing, graph: saveGraph, savedSnap })) onDraft(saveGraph);
  }, [onDraft, savedRbdId, saveGraph, rebasing, savedSnap]);
  const { validation, validating, validationStale, runValidate } = useValidation({
    calcNodes, edges, rbdUnit, repairable, ccfGroups, costsField, rebasing,
  });
  const { onConnect, connectTo, clickOrder, onSelectionChange } = useConnectBlocks({
    nodes: units.drawn.nodes, unitsOf: units.unitsOf, setEdges, setConnectHint, tab, modal, menu, ownsKey,
  });
  // Full screen is the Builder's: another tab (the results) shows on the page.
  useEffect(() => {
    if (tab !== "builder") exitFull();
  }, [tab, exitFull]);
  // Entering or leaving full screen fits the diagram to the new size (and,
  // back on the page, sizes the canvas to it again).
  const fullSeen = useRef(full);
  useEffect(() => {
    if (fullSeen.current === full) return;
    fullSeen.current = full;
    fitWhenMeasured();
  }, [full, fitWhenMeasured]);
  const { exporting, exportAs, exportPicture } = useExport({
    savedRbdId, setConnectHint, wrapper, toCanvas: toBuilder, name: (savedRbdName || "").replace(SAMPLE_SUFFIX, ""),
    about: pictureWords({ network, repairable, safety: repairable && !!policies.safety_function, unit: rbdUnit }),
  });
  const {
    loadedRef, lastCalcRef, onSaveRbd, saveError, quickSave, autosavePref, autosave, saveStatus, viewOnly, saverRef,
    toggleAutosave, navigate,
  } = useSaving({
    embedded, saveGraphRef, snapNow, dirty, savedRbdId, savedRbdName, savedRbdUpdatedAt, savedRbdReadOnly,
    savedRbdEdited, setSavedRbdEdited, savedCalcTime, saveFromTab, repairable, drawn: hasBlocks({ nodes }),
    setSavedRbdId, setSavedRbdName, setSavedRbdUpdatedAt, setSavedRbdReadOnly, setSavedSnap, setModal, setTab,
    setConnectHint, autosaveHeld, setAutosaveHeld, onSaved, onMeta, onDirty,
  });
  const { expandSubsystems } = useOpenDiagram({
    rbdId, imported, addModel, onModelAdded, onLoadError, loadGraph, applyGraph, saveGraph, liveRef, changedOnOpenRef,
    loadedRef, lastCalcRef, setModal,
  });
  const addInPlaceRef = useRef(null);
  // A team's diagram this person can only view: a change to a block can be tried, but nothing is added.
  // A new diagram is all a try, and its page says so.
  const addBlocked = savedRbdId ? viewOnly : null;
  const { canvasMenuFor, onPaneContextMenu, onNodeContextMenu, onEdgeContextMenu, renaming, rename } = useCanvasMenu({
    menu, setMenu, closeMenu, nodes, edges, setNodes, setEdges, getEdges: edgesNow, screenToFlowPosition, liveRef, newId,
    fitWhenMeasured, setConnectHint, network, repairable, treePlan, pane, navigate, addComponent, addKNode, addBlock,
    askCount, autoLayout, deleteNode, deleteEdge, connectTo, setConnectFrom, setNodeState, repeatNode, cloneNode, addInPlaceRef,
    setModal, setModalNodeId, setKnodeCtx, setCountCtx, setStandbyCtx, setLoadshareCtx, setSubsystemNodeId,
    editTogether, units, setCount, deleteBlocks, addBlocked,
  });
  useEditorKeys({
    embedded, network, tab, modal, menu, renaming, rename, ownsKey, liveRef, clickOrder, shellRef, stepHistory, toggleFull,
    getNodes, getEdges, setNodes, deleteElements,
  });
  const {
    inPlace, gathering, unwired, addInPlace, addPairFromMenu, placeNew, standbyWraps, addStandbyFromMenu,
    addComponentFromMenu,
  } = useAddBlock({
    wrapper, screenToFlowPosition, nodes, edges, setNodes, setEdges, repairable, network, idRef, newId,
    fitWhenMeasured, setConnectHint, dropBlock, makeBlock, placeNewRef, placeVoteRef, clickOrder, setCcfGroups, inView: units.inView,
    openLife,
  });
  addInPlaceRef.current = addInPlace; // for a block's right-click menu (useCanvasMenu, above)
  const {
    ccfListOpen, setCcfListOpen, ccfCtx, setCcfCtx, ccfMap, selectedComponentIds, ccfOffered, ccfTip, labelFor,
    openCcfForSelection, submitCcf, editCcf, removeCcf,
  } = useCcfGroups({ nodes, edges, ccfGroups, setCcfGroups, setModal });
  // The Maintenance plan: open it (on one block, from its dialog), edit a block's data in it, and
  // fit the diagram again once the canvas has given the plan its room.
  const togglePlan = useCallback((on) => {
    setPlanOpen((was) => (typeof on === "boolean" ? on : !was));
    refitSoon();
  }, [refitSoon]);
  const openPlanFor = useCallback((id) => {
    showBlock(id);
    setNodes((nds) => nds.map((n) => (n.selected === (n.id === id) ? n : { ...n, selected: n.id === id })));
    togglePlan(true);
  }, [setNodes, togglePlan, showBlock]);
  const setPlanNode = useCallback((id, data) => {
    setNodes((nds) => nds.map((n) => (n.id === id ? { ...n, data } : n)));
  }, [setNodes]);
  const clearSelection = useCallback(() => {
    setNodes((nds) => nds.map((n) => (n.selected ? { ...n, selected: false } : n)));
  }, [setNodes]);

  // The Phased mission pane beside the canvas (wide screens): the canvas then fills the stage's
  // height rather than sizing itself to the diagram, so the pane has room.
  const phasesSide = phasesOpen && !network && !phone;
  const canvasSized = !!canvasH && !full && !(planOpen && repairable) && !phasesSide;

  return (
    <RbdUnitContext.Provider value={rbdUnit}>
    <RbdCountedContext.Provider value={countedMeasures}>
    <RbdRepairableContext.Provider value={repairable}>
    <RbdSafetyContext.Provider value={repairable && !!policies.safety_function}>
    <RbdCcfContext.Provider value={ccfMap}>
    <RbdRenameContext.Provider value={rename}>
    <RbdVoteFixContext.Provider value={savedRbdReadOnly ? null : fixVote}>
    <RbdModelNamesContext.Provider value={linkedModelNames}>
    <RbdCalcDataContext.Provider value={calcData}>
    <div className="rbd-shell" ref={shellRef}>
    {/* Beside the tree (no page title, and no pane heading on a wide screen) the diagram's name
        is the pane's title. */}
    {embedded && pane && (
      <h2 className="rbd-pane-title" title={savedRbdName || undefined}>{(savedRbdName || "").replace(SAMPLE_SUFFIX, "") || "Untitled RBD"}</h2>
    )}
    {/* The tabs on the page, the selected tab's panel in the card under them (Tabs.md, "Where tabs
        go"); in the Explorer's pane the pane is the frame, so no card. */}
    <Tabs tabs={RBD_TABS} value={tab} onChange={setTab} label="Diagram views" className="rbd-tabs" />
    <div className={embedded ? "rbd-panels" : cardClass({ className: "rbd-panels rbd-card" })}>
    <div
      ref={builderRef}
      className={"rbd-builder" + (full ? " is-full" : "") + (planOpen && repairable ? " has-plan" : "") + builderWidthClass(builderW)}
      style={{ display: tab === "builder" ? undefined : "none" }}
      role={full ? "region" : undefined}
      aria-label={full ? "Diagram editor, full screen" : undefined}
    >
    <EditorToolbar
      addMenu={
        <AddBlockMenu
          inPlace={inPlace} gathering={gathering} standbyWraps={standbyWraps} network={network} repairable={repairable}
          addInPlace={addInPlace} addComponentFromMenu={addComponentFromMenu} addStandbyFromMenu={addStandbyFromMenu}
          addPairFromMenu={addPairFromMenu} placeNew={placeNew} makeKNode={makeKNode} makeBlock={makeBlock}
          askCount={askCount} setKnodeCtx={setKnodeCtx} setModal={setModal} blockedBy={addBlocked ? "rbd-view-only" : null}
        />
      }
      moreMenu={
        <MoreMenu
          moreBtnRef={moreBtnRef} full={full} toggleFull={toggleFull} undo={undo} redo={redo} history={history}
          dirtySinceStep={dirtySinceStep} saveStatus={saveStatus} savedRbdId={savedRbdId} setModal={setModal}
          autosavePref={autosavePref} autosaveHeld={autosaveHeld} autosave={autosave} toggleAutosave={toggleAutosave}
          autoLayout={autoLayout} network={network} repairable={repairable} setPhasesOpen={setPhasesOpen}
          mission={mission} everyInstant={everyInstant} toggleAllInstant={toggleAllInstant} diagramCosts={diagramCosts}
          rbdUnit={rbdUnit} policies={policies} exportAs={exportAs} exporting={exporting}
          exportPicture={exportPicture} pane={pane} unitsItems={units.items}
        />
      }
      history={history} undo={undo} redo={redo} dirtySinceStep={dirtySinceStep} rbdUnit={rbdUnit} setRbdUnit={setRbdUnit}
      repairable={repairable} network={network} setMode={changeKind} policies={policies} setSafety={setSafety}
      setModal={setModal} diagramCosts={diagramCosts} planOpen={planOpen} togglePlan={togglePlan} ccfGroups={ccfGroups} ccfListOpen={ccfListOpen}
      setCcfListOpen={setCcfListOpen} labelFor={labelFor} editCcf={editCcf} removeCcf={removeCcf}
      connectHint={connectHint} setConnectHint={setConnectHint} full={full} savedRbdName={savedRbdName}
      savedRbdId={savedRbdId} savedRbdReadOnly={savedRbdReadOnly} saveStatus={saveStatus} saverRef={saverRef}
      validation={validation} validationStale={validationStale} validating={validating} runValidate={runValidate}
      openBlockModel={openBlockModel} makeRepeatOf={makeRepeatOf} keepSeparate={keepSeparate}
      keepAllNeeded={keepAllNeeded} autosave={autosave} quickSave={quickSave} fullBtnRef={fullBtnRef}
      toggleFull={toggleFull} pane={pane}
    />
    {addBlocked && (
      <Reason id="rbd-view-only" under className="rbd-view-only">
        {addBlocked} You can try a change to a block and calculate with it, but it isn&rsquo;t saved.
      </Reason>
    )}
    {askUnit && !savedRbdId && (
      <div className="rbd-unit-ask" role="group" aria-label="Time unit and repairs for this diagram">
        <span>Times are in</span>
        <Select className="rbd-unit-ask-select" ariaLabel="Time unit" value={TIME_UNITS.includes(rbdUnit) ? rbdUnit : ""}
                placeholder={rbdUnit || "Choose a unit"}
                options={TIME_UNITS} searchable={false}
                onChange={setRbdUnit} />
        {/* Repairs decide what the diagram answers, and only Diagram settings said so. */}
        {network ? (
          <>
            <span>A network: its connections work both ways.</span>
            <Button variant="ghost" size="sm" onClick={() => setMode("non")}>Make it a block diagram</Button>
          </>
        ) : (
          <>
            <span>A block that fails</span>
            <SegmentedControl size="sm" label="A block that fails" value={repairable ? "repairable" : "non"} onChange={setMode}
                              options={[{ value: "non", label: "Stays failed", title: "Non-repairable: reliability over time" },
                                { value: "repairable", label: "Is repaired", title: "Repairable: availability, with a repair time on each block" }]} />
            <Button variant="ghost" size="sm" title="Lines or pipes that work both ways: whether points stay connected"
                    onClick={() => changeKind("network")}>It&rsquo;s a network</Button>
          </>
        )}
        <span className="text-muted sm">Change either any time in Diagram settings.</span>
        <button type="button" className="ghost sm" onClick={() => setAskUnit(false)}>Done</button>
      </div>
    )}
    {/* The canvas, and beside it the Phased mission pane while it's open (RbdMission.css: without
        the pane the stage draws no box of its own). On a phone the pane is a sheet over the screen. */}
    <div className={"rbd-stage" + (phasesSide ? " has-side" : "")}>
    <EditorCanvas
      wrapper={wrapper} canvasSized={canvasSized} canvasH={canvasH} embedded={embedded} network={network} nodes={units.drawn.nodes}
      edges={units.drawn.edges} unwired={unwired} handleNodesChange={onDrawnNodes} onEdgesChangeVotes={onDrawnEdges}
      onSelectionChange={onSelectionChange} onConnect={onConnect} onPaneContextMenu={onPaneContextMenu}
      onNodeContextMenu={onNodeContextMenu} onNodeDoubleClick={onNodeDoubleClick} onEdgeContextMenu={onEdgeContextMenu}
      closeMenu={closeMenu} movedRef={movedRef} fitWhenMeasured={fitWhenMeasured} menu={menu}
      canvasMenuFor={canvasMenuFor} ccfOffered={ccfOffered} openCcfForSelection={openCcfForSelection}
      editTogether={editTogether} selectedComponentIds={selectedComponentIds} ccfTip={ccfTip} idle={idle}
      onSafety={!network && !(repairable && policies.safety_function) ? () => setSafety(true) : null}
    >
      <EditorDialogs
        modal={modal} setModal={setModal} nodes={nodes} edges={edges} rbdUnit={rbdUnit} repairable={repairable}
        policies={policies} setPolicies={setPolicies} setRepairable={setRepairable} conditions={conditions}
        groupNames={groupNames} treePlan={treePlan} pane={pane} modalNodeId={modalNodeId}
        setModalNodeId={setModalNodeId} setNodeModel={setNodeModel} openPlanFor={openPlanFor} togglePlan={togglePlan} ccfCtx={ccfCtx}
        setCcfCtx={setCcfCtx} labelFor={labelFor} submitCcf={submitCcf} knodeCtx={knodeCtx} setKnodeCtx={setKnodeCtx}
        submitKnode={submitKnode} fresh={!!freshId} drawnList={units.drawnList} voteUnits={knodeCtx?.mode === "edit" ? unitsAt(knodeCtx.nodeId) : null} unitsAt={unitsAt} unitIds={unitIds} setUnitIds={setUnitIds} togetherIds={togetherIds} setTogetherIds={setTogetherIds} countCtx={countCtx} setCountCtx={setCountCtx} submitCount={submitCount}
        loadshareCtx={loadshareCtx} setLoadshareCtx={setLoadshareCtx} submitLoadshare={submitLoadshare}
        standbyCtx={standbyCtx} setStandbyCtx={setStandbyCtx} submitStandby={submitStandby} connectFrom={connectFrom}
        setConnectFrom={setConnectFrom} connectTo={connectTo} onDesignTab={network ? null : () => setTab("design")} setSubsystemNodeId={setSubsystemNodeId}
        pickSubsystem={pickSubsystem} diagramCosts={diagramCosts} setDiagramCosts={setDiagramCosts}
        savedRbdId={savedRbdId} savedRbdName={savedRbdName} saveError={saveError} onSaveRbd={onSaveRbd}
      />
    </EditorCanvas>
    {phasesOpen && !network && (
      <div className={phasesSide ? "rbd-phases-slot" : undefined}>
        <RbdPhasesPane
          initial={mission.phases}
          nodes={nodes}
          edges={edges}
          unit={rbdUnit}
          conditions={conditions}
          ccfGroups={ccfGroups}
          name={(savedRbdName || "").replace(SAMPLE_SUFFIX, "")}
          phone={phone}
          onClose={() => setPhasesOpen(false)}
          onSubmit={(phases) => {
            setMission((m) => {
              const { phases: _p, ...rest } = m;
              return phases ? { ...rest, phases } : rest;
            });
            setPhasesOpen(false);
            setConnectHint(phases ? "Phases set. The mission's reliability is on the Calculator tab." : "Phases taken off.");
          }}
        />
      </div>
    )}
    </div>
    {planOpen && repairable && (
      <RbdMaintenancePlan
        nodes={nodes}
        unit={rbdUnit}
        crews={!!policies.repair_crews}
        groupNames={groupNames}
        selected={selectedComponentIds}
        onChange={setPlanNode}
        onTestEvery={repairable && policies.safety_function ? (n) => setNodes((ns) => testEvery(ns, n, Object.keys(treePlan?.blocks || {}))) : null}
        onShowAll={clearSelection}
        onCrewsAndGroups={() => setModal("crews")}
        onClose={() => togglePlan(false)}
        onChooseAges={embedded || network ? null : () => setTab("design")}
        tree={treePlan}
        onTreeLink={pane?.onOpenFull || null}
        onExpand={expandSubsystems}
      />
    )}
    </div>
    <ResultPanels
      tab={tab} setTab={setTab} embedded={embedded} network={network} nodes={nodes} calcNodes={calcNodes} edges={edges}
      rbdUnit={rbdUnit} repairable={repairable} ccfGroups={ccfGroups} costsField={costsField} tabKept={tabKept} setTabKept={setTabKept} setNodes={setNodes}
      setMission={setMission} setProduction={setProduction} setConditions={setConditions}
      setPhasesOpen={setPhasesOpen} asOfState={asOfState} setAsOfState={setAsOfState} calcTime={calcTime}
      setCalcTime={onCalcTime} askedTime={askedTime} savedCalcTime={savedCalcTime} validation={validation} validationStale={validationStale} runValidate={runValidate}
      savedRbdId={savedRbdId} savedRbdName={savedRbdName} savedRbdReadOnly={savedRbdReadOnly} toBuilder={toBuilder}
      saveFromTab={saveFromTab} openBlockModel={openBlockModel} fixVote={fixVote} applyDesign={applyDesign}
      quickSave={quickSave} fitView={fitView} wrapper={wrapper}
      onCosts={savedRbdReadOnly ? null : (part) => setModal(part === "contract" ? "contract" : "costs")}
    />
    </div>
    </div>
    </RbdCalcDataContext.Provider>
    </RbdModelNamesContext.Provider>
    </RbdVoteFixContext.Provider>
    </RbdRenameContext.Provider>
    </RbdCcfContext.Provider>
    </RbdSafetyContext.Provider>
    </RbdRepairableContext.Provider>
    </RbdCountedContext.Provider>
    </RbdUnitContext.Provider>
  );
}

// The RBD editor: the builder's tabs (Builder, Calculator, Fault tree, Design, Targets, Outage
// history) for the diagram `rbdId` (none: a new one, or `imported`, unsaved). The RBD page
// (views/RbdBuilder.jsx) and the Explorer's table area (RbdPane.jsx) both show this one
// component, so a change here is a change to both (Derryn, 9 Nov 2026).
//
//   embedded   in the Explorer's table area: it fills the pane, takes keys only from inside
//              itself, shows the diagram's name and whether it's saved in its toolbar, and leaves
//              the address's ?tab= alone
//   onSaved(id)      saved (a new id after Save as new, or a first save)
//   onMeta({id, name, readOnly, repairable})   onTab(tab)   onDirty(changed since opened or saved)
//   onDraft(graph)   an unsaved diagram's canvas as it changes (the page keeps it over a reload)
//   onLoadError(err) the diagram couldn't be opened (not there, not yours, offline)
//   addModel, onModelAdded   a model's "Add to an RBD" (#294), on the page
export default function RbdEditor({ embedded = false, ...props }) {
  return (
    <div className={"rbd-wrap" + (embedded ? " rbd-wrap-embedded" : "")}>
      <ReactFlowProvider>
        <Builder embedded={embedded} {...props} />
      </ReactFlowProvider>
    </div>
  );
}
