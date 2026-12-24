// The dialogs drawn over the RBD canvas: a block's model, common-cause group, vote, count,
// load-sharing, standby and sub-system; Connect to; the diagram's costs, crews and safety
// function; Save and Save as new.
import LifeModelModal from "../../../components/LifeModelModal.jsx";
import { sourceLikeOthers, typicalLife } from "../../../modelPickerSource.js";
import CcfModal from "../../../components/CcfModal.jsx";
import KNodeModal from "../../../components/KNodeModal.jsx";
import CountModal from "../../../components/CountModal.jsx";
import StandbyModal from "../../../components/StandbyModal.jsx";
import LoadShareModal from "../../../components/LoadShareModal.jsx";
import SubsystemModal from "../../../components/SubsystemModal.jsx";
import RbdSaveModal from "../../../components/RbdSaveModal.jsx";
import RbdCostsModal from "../../../components/RbdCostsModal.jsx";
import RbdCrewsModal from "../../../components/RbdCrewsModal.jsx";
import { BLOCK_TYPES } from "../../../components/RbdNodes.jsx";
import { blockName, connectTargets, modelsAmong, voteFedBy } from "../../../rbdBuilderOps.js";
import { hasCapacity } from "../../../rbdCapacity.js";
import { treeRow } from "../../../rbdTreePlan.js";
import ConnectToModal from "./ConnectToModal.jsx";
import { SAMPLE_SUFFIX, crewLimit, policyFields } from "./constants.js";

export default function EditorDialogs({
  modal, setModal, nodes, edges, rbdUnit, repairable, policies, setPolicies, setRepairable, conditions, groupNames,
  treePlan, pane, modalNodeId, setModalNodeId, setNodeModel, openPlanFor, togglePlan, ccfCtx, setCcfCtx, labelFor, submitCcf,
  fresh = false, unitIds = null, setUnitIds, togetherIds = null, setTogetherIds, knodeCtx, setKnodeCtx, submitKnode, voteUnits = null, unitsAt, drawnList, countCtx, setCountCtx, submitCount, loadshareCtx, setLoadshareCtx,
  onDesignTab = null, submitLoadshare, standbyCtx, setStandbyCtx, submitStandby, connectFrom, setConnectFrom, connectTo,
  setSubsystemNodeId, pickSubsystem, diagramCosts, setDiagramCosts, savedRbdId, savedRbdName, saveError, onSaveRbd,
}) {
  // The blocks edited together are all of a vote's units: how many there are is a number on the vote.
  const vote = togetherIds?.length ? voteFedBy(nodes, edges, togetherIds[0]) : null;
  const allOfVote = !!vote && unitsAt(vote.id)?.ids.length === togetherIds.length;
  return (
    <>
      {modal === "lifemodel" && (
        <LifeModelModal
          initial={togetherIds ? { ...nodes.find((n) => n.id === modalNodeId)?.data, label: null } : unitIds ? { ...nodes.find((n) => n.id === modalNodeId)?.data, label: "Unit" } : nodes.find((n) => n.id === modalNodeId)?.data}
          units={unitIds?.length ?? null}
          fresh={fresh}
          together={togetherIds?.length ?? null}
          countAt={allOfVote ? "How many there are is set on the vote they go into: double-click it on the diagram." : ""}
          togetherModels={togetherIds ? modelsAmong(nodes, togetherIds) : 1}
          repairable={repairable}
          crews={crewLimit(policies)}
          groups={groupNames}
          safety={repairable && !!policies.safety_function}
          capacity={nodes.find((n) => n.id === modalNodeId)?.type === "component"}
          countKind={BLOCK_TYPES[nodes.find((n) => n.id === modalNodeId)?.type]?.count ? nodes.find((n) => n.id === modalNodeId)?.type : null}
          jointBlock={nodes.find((n) => n.id === modalNodeId)?.type === "component"}
          canNeverFail={nodes.find((n) => n.id === modalNodeId)?.type === "component"}
          conditions={conditions}
          nodeId={modalNodeId}
          startSource={(meanEntry, rateFirst) => sourceLikeOthers(nodes, modalNodeId, meanEntry, rateFirst)}
          otherLives={nodes.filter((n) => n.id !== modalNodeId).map((n) => typicalLife(n.data?.model)).filter(Boolean)}
          onClose={() => {
            setModal(null);
            setModalNodeId(null);
            setUnitIds(null);
            setTogetherIds(null);
          }}
          onSubmit={setNodeModel}
          onCrews={repairable ? (payload) => { setNodeModel(payload); setModal("crews"); } : null}
          tree={repairable && !togetherIds ? treeRow(treePlan, modalNodeId) : null}
          onTreeLink={pane?.onOpenFull || null}
          onEditPlan={repairable && !togetherIds && nodes.find((n) => n.id === modalNodeId)?.type === "component"
            ? (payload) => { const id = modalNodeId; setNodeModel(payload); openPlanFor(id); }
            : null}
          blockType={nodes.find((n) => n.id === modalNodeId)?.type}
          onDesign={repairable && onDesignTab && !unitIds ? (payload) => {
            // Several together only go there: what was typed for one isn't put on all of them by the way.
            if (togetherIds) { setModal(null); setModalNodeId(null); setTogetherIds(null); } else setNodeModel(payload);
            onDesignTab();
          } : null}
          onPlan={repairable && togetherIds ? () => { setModal(null); setModalNodeId(null); setTogetherIds(null); togglePlan(true); } : null}
        />
      )}
      {modal === "ccf" && ccfCtx && (
        <CcfModal
          initial={ccfCtx}
          memberLabels={(ccfCtx.members || []).map(labelFor)}
          repairable={repairable}
          unit={rbdUnit}
          onClose={() => { setModal(null); setCcfCtx(null); }}
          onSubmit={submitCcf}
        />
      )}
      {modal === "knode" && (
        <KNodeModal
          initial={knodeCtx}
          units={voteUnits}
          onClose={() => {
            setModal(null);
            setKnodeCtx(null);
          }}
          onSubmit={submitKnode}
        />
      )}
      {modal === "count" && (
        <CountModal
          initial={countCtx}
          onClose={() => {
            setModal(null);
            setCountCtx(null);
          }}
          onSubmit={submitCount}
        />
      )}
      {modal === "loadshare" && (
        <LoadShareModal
          initial={loadshareCtx}
          onClose={() => { setModal(null); setLoadshareCtx(null); }}
          onSubmit={submitLoadshare}
        />
      )}
      {modal === "standby" && (
        <StandbyModal
          initial={standbyCtx}
          repairable={repairable}
          crews={!!policies.repair_crews}
          onClose={() => {
            setModal(null);
            setStandbyCtx(null);
          }}
          onSubmit={submitStandby}
        />
      )}
      {connectFrom && (
        <ConnectToModal
          from={blockName(nodes.find((n) => n.id === connectFrom) || { id: connectFrom })}
          targets={drawnList(connectTargets(nodes, edges, connectFrom))}
          onClose={() => setConnectFrom(null)}
          onConnect={(target) => { connectTo(connectFrom, target); setConnectFrom(null); }}
        />
      )}

      {modal === "subsystem" && (
        <SubsystemModal
          exclude={savedRbdId}
          repairable={!!repairable}
          onClose={() => {
            setModal(null);
            setSubsystemNodeId(null);
          }}
          onPick={pickSubsystem}
        />
      )}
      {(modal === "costs" || modal === "contract") && (
        <RbdCostsModal
          only={modal === "contract" ? "contract" : null}
          capacities={hasCapacity({ nodes })}
          initial={diagramCosts}
          unit={rbdUnit}
          onClose={() => setModal(null)}
          onSubmit={(c) => { setDiagramCosts(c); setModal(null); }}
        />
      )}
      {(modal === "crews" || modal === "safety") && (
        <RbdCrewsModal
          section={modal}
          initial={policies}
          groupNames={groupNames}
          repairable={repairable}
          onClose={() => setModal(null)}
          onSubmit={(p) => {
            setPolicies(policyFields(p));
            // A safety function is a repairable diagram's analysis (#298).
            if (p.safety_function) setRepairable(true);
            setModal(null);
          }}
        />
      )}
      {modal === "saverbd" && (
        <RbdSaveModal
          initialName={savedRbdName}
          initialError={saveError}
          onClose={() => setModal(null)}
          onSubmit={onSaveRbd}
        />
      )}
      {modal === "savetoshare" && (
        <RbdSaveModal
          toShare
          initialName={savedRbdName}
          onClose={() => setModal(null)}
          onSubmit={(name) => onSaveRbd(name, false, { share: true })}
        />
      )}
      {modal === "saveasnew" && (
        <RbdSaveModal
          asNew
          initialName={savedRbdName ? `${savedRbdName.replace(SAMPLE_SUFFIX, "")} (copy)` : ""}
          onClose={() => setModal(null)}
          onSubmit={(name) => onSaveRbd(name, true)}
        />
      )}
    </>
  );
}
