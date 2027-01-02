// The RBD editor's result tabs: Calculator (or the network's), Fault tree, Design, Targets and
// Outage history. Each stays mounted while another tab shows, except Outage history.
import { lazy, Suspense } from "react";
import RbdCalculator from "../../../components/RbdCalculator.jsx";
import RbdFaultTree from "../../../components/RbdFaultTree.jsx";
import RbdDesignPanel from "../../../components/RbdDesignPanel.jsx";
import RbdTargets from "../../../components/RbdTargets.jsx";
import RbdPhasesResult from "../../../components/RbdPhasesResult.jsx";
import RbdRepairAvailability from "../../../components/RbdRepairAvailability.jsx";
import RbdNetworkPanel, { NetworkOnlyNote } from "../../../components/RbdNetworkPanel.jsx";
import { applyBlockExtras } from "../../../components/RbdBlockCosts.jsx";
import Loading from "../../../components/ui/Loading.jsx";
import { fitOptionsFor } from "./constants.js";

// The "Outage history" tab (an observed-history import and charts) loads on
// first open, so the builder's own bundle doesn't carry it.
const OutageHistory = lazy(() => import("../../../components/OutageHistory.jsx"));

export default function ResultPanels({
  tab, setTab, embedded, network, nodes, calcNodes, edges, rbdUnit, repairable, ccfGroups, costsField, tabKept, setTabKept, setNodes,
  savedCalcTime, setMission, setProduction, setConditions, setPhasesOpen, asOfState, setAsOfState, calcTime, setCalcTime, askedTime,
  validation, validationStale, runValidate, savedRbdId, savedRbdName, savedRbdReadOnly, toBuilder, saveFromTab,
  openBlockModel, fixVote, applyDesign, quickSave, fitView, wrapper, onCosts,
}) {
  return (
    <>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "calc" ? undefined : "none" }}
    >
      {network ? (
        <RbdNetworkPanel
          graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
          active={tab === "calc"}
          name={savedRbdName}
          rbdId={savedRbdId}
          kept={tabKept}
          onKeep={setTabKept}
          onNetworkChange={(n) => setMission((m) => ({ ...m, network: n }))}
          onBuild={toBuilder}
        />
      ) : (
      <RbdCalculator
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        validation={validation}
        stale={validationStale}
        onValidate={runValidate}
        rbdId={savedRbdId}
        name={savedRbdName}
        onBuild={toBuilder}
        onOpenBlock={openBlockModel}
        onFixVote={savedRbdReadOnly ? null : fixVote}
        onCosts={onCosts}
        // With no target typed on Targets or Design yet: the way to one, beside the result.
        onTargets={tabKept?.targets?.target || tabKept?.design?.target ? null : () => setTab("targets")}
        onProduction={setProduction}
        onCurrentState={setAsOfState}
        onNodeData={(updates) =>
          // #52: covariate schedules set in the calculator, put on their blocks (unsaved); and the
          // values of covariates left open at the blocks' positions (null takes one off).
          setNodes((nds) => nds.map((n) => (updates[n.id] ? { ...n, data: applyBlockExtras(n.data, updates[n.id]) } : n)))
        }
        onConditions={setConditions}
        onTime={setCalcTime}
        savedTime={savedCalcTime}
        kept={tabKept}
      />
      )}
      <RbdPhasesResult
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        active={tab === "calc"}
        name={savedRbdName}
        onEdit={savedRbdReadOnly ? null : () => { setTab("builder"); setPhasesOpen(true); }}
        currentState={asOfState}
      />
      <RbdRepairAvailability
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        rbdId={savedRbdId}
        active={tab === "calc"}
        onNodeData={savedRbdReadOnly ? null : (updates) =>
          setNodes((nds) => nds.map((n) => (updates[n.id] ? { ...n, data: applyBlockExtras(n.data, updates[n.id]) } : n)))}
      />
    </div>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "tree" ? undefined : "none" }}
    >
      {network ? <NetworkOnlyNote what="A fault tree" onCalc={() => setTab("calc")} /> : (
      <RbdFaultTree
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        validation={validation}
        stale={validationStale}
        active={tab === "tree"}
        name={savedRbdName}
        onBuild={toBuilder}
        calcTime={calcTime}
      />
      )}
    </div>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "design" ? undefined : "none" }}
    >
      {network ? <NetworkOnlyNote what="Redundancy design" onCalc={() => setTab("calc")} /> : (
      <RbdDesignPanel
        kept={tabKept}
        askedTime={askedTime}
        onKeep={setTabKept}
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        onApply={applyDesign}
        onBuild={toBuilder}
        needsLife={validation?.needs_model || undefined}
        onCalc={() => setTab("calc")}
        onCosts={onCosts}
        readOnly={savedRbdReadOnly}
        onSaveCopy={savedRbdId ? () => saveFromTab("saveasnew") : null}
        onView={() => {
          setTab("builder");
          // Once the canvas is shown again (it can't be fitted while hidden).
          window.setTimeout(() => fitView(fitOptionsFor(wrapper.current?.clientWidth || window.innerWidth, embedded)), 60);
        }}
      />
      )}
    </div>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "targets" ? undefined : "none" }}
    >
      {network ? <NetworkOnlyNote what="Target allocation" onCalc={() => setTab("calc")} /> : (
      <RbdTargets
        kept={tabKept}
        askedTime={askedTime}
        onKeep={setTabKept}
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        onBuild={toBuilder}
        onDesign={() => setTab("design")}
        needsLife={validation?.needs_model || undefined}
      />
      )}
    </div>
    {tab === "outages" && (
      <div className="rbd-calc-panel">
        <Suspense fallback={<Loading />}>
          {network ? <NetworkOnlyNote what="An outage history" onCalc={() => setTab("calc")} /> : (
          <OutageHistory
            rbdId={savedRbdId}
            graph={{ nodes, edges, unit: rbdUnit }}
            readOnly={savedRbdReadOnly}
            onBuild={toBuilder}
            onSave={quickSave}
            onSaveCopy={savedRbdId ? () => saveFromTab("saveasnew") : null}
            onApplyModels={(updates) =>
              // Models fitted from the log, put on their blocks (unsaved).
              setNodes((nds) => nds.map((n) => (updates[n.id] ? { ...n, data: { ...n.data, ...updates[n.id] } } : n)))
            }
          />
          )}
        </Suspense>
      </div>
    )}
    </>
  );
}
