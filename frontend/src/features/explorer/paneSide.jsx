// The Explorer's table-area pane, drawn.
import { FitPane } from "../../components/FitLifeModel.jsx";
import PredictionPane from "../../components/PredictionPane.jsx";
import RbdPane, { NEW_RBD, NewRbdPane } from "../../components/RbdPane.jsx";
import MissionPane, { NewMissionPane } from "../../components/MissionPane.jsx";
import { hasFitted, runsOnOptions } from "../../missionSetup.js";
import { NEW_MISSION, missionKey, parseMissionParam, missionsOf } from "../../explorerMissions.js";
import TaskOptimisePane from "../../components/TaskOptimisePane.jsx";
import { taskKey } from "../../explorerTasks.js";
import CovariateBindPane from "../../components/CovariateBindPane.jsx";
import AdjustModelPane from "../../components/AdjustModelPane.jsx";
import RedundancyPane from "../../components/RedundancyPane.jsx";
import BackupPane from "../../components/BackupPane.jsx";
import DesignApplyPane from "../../components/DesignApplyPane.jsx";
import { backupDoneText } from "../../backup.js";
import { markFresh } from "../../freshRows.js";
import { undoAddBackup, undoDesignApply } from "../../api.js";
import StrategyPane from "../../components/StrategyPane.jsx";
import OperatingPlanPane from "../../components/OperatingPlanPane.jsx";
import { OperationsShutdowns } from "../../components/OperationsTable.jsx";
import ForecastLinks from "../../components/ForecastLinks.jsx";
import { clearLabel } from "../../explorerOperations.js";
import { bindingFromParam } from "../../covariate.js";
import { setPaneQuery } from "../../tablePane.js";
import { fitPreset } from "../../fitDialog.js";
import { builtRbdLink, modelKey } from "../../explorerModels.js";
import UseOnSeveralPane from "../../components/UseOnSeveralPane.jsx";
import { placesFor } from "../../useOnSeveral.js";
import { scopesOf } from "./pieces.js";

// The pane open in the table area, by kind.
export function buildPaneSide(scope) {
  const {
    navigate, root, phone, missionTabOn, opsOn, setQuery_, setVersion, paneSeed, paneDirty, setUnsavedMission, paneSaving, paneHeading, pending, load,
    missionJump, say, setToast, announce, base, pmodels, pops, strategies, pmissions, reloadModels, ptasks, whole, display, paneAt, panePosition,
    paneKind, leavePane, closeRbd, openRbd, insideOf, buildRbd, askRebuild, closePane, viewOnly, designScope, predictionOf, removeMission, addMission,
    createMission,
  } = scope;
  // The fit or the prediction in the table area (a wide screen), or the whole screen with Back (a
  // phone). A reloaded "Refresh the prediction…" (no seed) refreshes the position's prediction
  // rather than adding a second one.
  const seed = panePosition && paneSeed?.id === panePosition.id && paneSeed.kind === paneKind ? paneSeed : null;
  const paneProps = panePosition ? {
    position: panePosition, phone, headingRef: paneHeading, onClose: () => closePane(),
    onDirty: (d) => { paneDirty.current = d; }, onSaving: (b) => { paneSaving.current = b; },
    onDone: (made, text) => {
      closePane({ focusRow: false });
      say(text);
      // The new row picked and brought into view once the models are read again.
      if (made?.id) pending.current = modelKey(made.id);
      reloadModels(made?.position_id || null);
    },
  } : null;
  const predictLink = seed ? seed.link : panePosition ? predictionOf(panePosition.id) : null;
  const fitAt = panePosition ? fitPreset(seed, paneAt.from, pmodels.links) : null;
  const paneSide = !panePosition ? null : paneKind === "rbd" && paneAt.rbd === NEW_RBD ? (
    <div className="rw tt-side">
      <NewRbdPane position={panePosition} kids={insideOf(panePosition.id)} phone={phone} headingRef={paneHeading}
                  onClose={() => closePane()} onCreate={(name, arrangements) => buildRbd(panePosition, null, name, arrangements)} />
    </div>
  ) : paneKind === "rbd" ? (
    <div className="rw tt-side">
      <RbdPane key={`${paneAt.rbd}:${seed?.n || 0}`} rbdId={paneAt.rbd} position={panePosition} built={seed?.built || null}
               onRebuild={seed?.start?.rebuild && seed.link && !viewOnly ? (arrangements) => buildRbd(panePosition, seed.link, undefined, arrangements) : null}
               phone={phone} headingRef={paneHeading} onClose={closeRbd}
               onDirty={(d) => { paneDirty.current = d; }}
               onSaved={(id, { auto = false } = {}) => {
                 // An autosave changes nothing the tree lists.
                 if (auto) return;
                 reloadModels();
                 // Save as new: the copy is what's open now, as on the RBD's page.
                 if (id && id !== paneAt.rbd) setQuery_((q) => { setPaneQuery(q, "rbd", panePosition.id, { rbd: id }); });
               }}
               onOpenFull={(e, path) => {
                 if (!paneDirty.current) return;
                 e.preventDefault();
                 leavePane().then((ok) => ok && navigate(path));
               }} />
    </div>
  ) : paneKind === "mission" && paneAt.mission === NEW_MISSION ? (
    <div className="rw tt-side">
      <NewMissionPane position={panePosition} phone={phone} headingRef={paneHeading}
                      taken={missionsOf(display.rows, panePosition.id).map((x) => x.ref.mission?.name || "")}
                      on={seed?.link?.model?.name || null}
                      onClose={() => closePane()}
                      runsOn={missionTabOn ? runsOnOptions(display.rows, panePosition.id) : null}
                      fitted={hasFitted(display.rows, panePosition.id)}
                      scopes={missionTabOn ? scopesOf(whole.rows, panePosition.id) : null}
                      onScope={(id) => addMission(id)}
                      onCreate={(name, form) => createMission(panePosition.id, panePosition.name, name, seed?.link || null, form || null)} />
    </div>
  ) : paneKind === "mission" && parseMissionParam(paneAt.mission) ? (
    <div className="rw tt-side">
      <MissionPane key={`${paneAt.mission}:${seed?.n || 0}`} rbdId={parseMissionParam(paneAt.mission).rbdId}
                   missionId={parseMissionParam(paneAt.mission).missionId} position={panePosition} phone={phone}
                   answersMode={missionTabOn} jump={missionTabOn ? missionJump : null}
                   phase={seed?.start?.phase ?? null}
                   headingRef={paneHeading} onClose={() => leavePane().then((ok) => ok && closePane())}
                   onDirty={(d) => { paneDirty.current = d; setUnsavedMission(d ? parseMissionParam(paneAt.mission).missionId : null); }}
                   onSaved={(text) => { if (text) say(text); pmissions.load(); }}
                   onOpenRbd={() => openRbd(panePosition, parseMissionParam(paneAt.mission).rbdId)}
                   onDelete={() => {
                     const { rbdId, missionId } = parseMissionParam(paneAt.mission);
                     const ref = whole.rows.get(missionKey(rbdId, missionId))?.ref;
                     const m = ref?.mission || { id: missionId, name: "this mission" };
                     removeMission(panePosition.id, rbdId, m, !!ref?.rbd?.mission_rbd).then((gone) => gone && closePane());
                   }} />
    </div>
  ) : paneKind === "strategy" ? (
    // Waits for the models, so the row's link (its model, the tools that fit) is known.
    (pmodels.links || []).find((l) => l.id === paneAt.strategy && l.position_id === panePosition.id) ? (
      <div className="rw tt-side">
        <StrategyPane key={paneAt.strategy} position={{ ...panePosition, root: root || null }} phone={phone} headingRef={paneHeading}
                      link={(pmodels.links || []).find((l) => l.id === paneAt.strategy)} saved={strategies[paneAt.strategy] || []}
                      how={paneAt.how || null} onClose={() => closePane()}
                      onHow={(h) => setQuery_((q) => { setPaneQuery(q, "strategy", panePosition.id, { rbd: paneAt.strategy, how: h }); })} />
      </div>
    ) : null
  ) : paneKind === "apply" ? (
    <div className="rw tt-side">
      <DesignApplyPane key={`${panePosition.id}:${seed?.n || 0}:${paneAt.item || ""}`} product={panePosition} item={paneAt.item || null}
                       revise={!!paneAt.revise} phone={phone} headingRef={paneHeading} readOnly={viewOnly || null}
                       onClose={() => closePane()}
                       // The tree read again: a file taken out next is named with the design's revision.
                       onRevised={() => load()}
                       onApplied={(out) => {
                         closePane({ focusRow: false });
                         setToast({ text: out.message, undoFn: () => undoDesignApply(out.apply_id), show: panePosition.id,
                                    duration: 15000, at: Date.now() });
                         announce(`${out.message} Press Control Z to undo.`);
                         load();
                       }} />
    </div>
  ) : paneKind === "backup" ? (
    <div className="rw tt-side">
    <BackupPane key={`${panePosition.id}:${seed?.n || 0}`} position={panePosition} phone={phone} headingRef={paneHeading}
                mark={whole.rows.get(panePosition.id)?.ref?.redundancy || null} readOnly={viewOnly || null}
                onClose={() => closePane()}
                onAdded={(out) => {
                  const parent = whole.rows.get(panePosition.id)?.ref?.parent_id || null;
                  closePane({ focusRow: false });
                  markFresh((out.positions || []).map((x) => x.id));
                  pending.current = parent || panePosition.id;
                  const text = backupDoneText(out);
                  setToast({ text, undoFn: () => undoAddBackup(out.undo), show: panePosition.id, at: Date.now() });
                  announce(`${text} Press Control Z to undo.`);
                  load();
                }} />
    </div>
  ) : paneKind === "redundancy" ? (
    <div className="rw tt-side">
      <RedundancyPane key={`${panePosition.id}:${seed?.n || 0}`} position={panePosition} phone={phone} headingRef={paneHeading}
                      readOnly={viewOnly || null} onClose={() => leavePane().then((ok) => ok && closePane())}
                      onDirty={(d) => { paneDirty.current = d; }}
                      onChanged={(text) => { say(text); load(); }}
                      onRebuild={builtRbdLink(pmodels.links, panePosition.id) && !viewOnly
                        ? () => askRebuild(panePosition, builtRbdLink(pmodels.links, panePosition.id)) : null} />
    </div>
  ) : paneKind === "optimise" && paneAt.optimise ? (
    <div className="rw tt-side">
      <TaskOptimisePane key={paneAt.optimise} position={panePosition} phone={phone} headingRef={paneHeading}
                        task={{ id: paneAt.optimise, name: whole.rows.get(taskKey(paneAt.optimise))?.ref?.task?.name || "" }}
                        onClose={() => closePane()} onUsed={(text) => { say(text); ptasks.load(); }} />
    </div>
  ) : paneKind === "plan" ? (
    <div className="rw tt-side op-side">
      <OperatingPlanPane key={`${panePosition.id}:${seed?.n || 0}:${pops.byId.get(panePosition.id)?.duty?.plan?.id || ""}`} position={panePosition} root={root || null} phone={phone}
                         headingRef={paneHeading} readOnly={viewOnly || null}
                         title={opsOn ? "Operations" : "Operating plan"}
                         clearText={pops.byId.get(panePosition.id)?.duty?.source === "own" ? clearLabel(pops.byId.get(panePosition.id)) : null}
                         onClose={() => leavePane().then((ok) => ok && closePane())}
                         onDirty={(d) => { paneDirty.current = d; }}
                         onChanged={(text) => { say(text); setVersion((v) => v + 1); pops.load(); }}>
        {/* On a phone the heading (and its Forecast ›) isn't drawn: the pane carries it. */}
        {opsOn && phone && !designScope && (
          <ForecastLinks row={{ type: "pos", key: panePosition.id, ref: { name: panePosition.name } }} root={root || null} className="fc-links-pane" tab="operations" />
        )}
        {opsOn && pops.byId.get(panePosition.id) && (
          <OperationsShutdowns op={pops.byId.get(panePosition.id)} position={panePosition} readOnly={viewOnly || null} today={pops.data?.today}
                               onChanged={(text) => { say(text); setVersion((v) => v + 1); pops.load(); }} />
        )}
      </OperatingPlanPane>
    </div>
  ) : paneKind === "bind" && bindingFromParam(paneAt.bind) ? (
    <div className="rw tt-side">
      <CovariateBindPane key={`${paneAt.bind}:${seed?.n || 0}`} binding={bindingFromParam(paneAt.bind)}
                         name={seed?.start?.name || ""} link={seed?.link || null} {...paneProps} />
    </div>
  ) : paneKind === "adjust" ? (
    // Waits for the models, so a reload finds the row's link (its model and failure modes).
    (seed?.link || (pmodels.links || []).find((l) => l.id === paneAt.adjust)) ? (
      <div className="rw tt-side">
        <AdjustModelPane key={`${paneAt.adjust}:${seed?.n || 0}`}
                         link={seed?.link || (pmodels.links || []).find((l) => l.id === paneAt.adjust)} {...paneProps} />
      </div>
    ) : null
  ) : paneKind === "useon" ? (
    // Waits for the models, so a reload finds the row's link.
    (seed?.link || (pmodels.links || []).find((l) => l.id === paneAt.useon)) ? (
      <div className="rw tt-side">
        <UseOnSeveralPane key={`${paneAt.useon}:${seed?.n || 0}`}
                          link={seed?.link || (pmodels.links || []).find((l) => l.id === paneAt.useon)}
                          places={placesFor(base.rows, base.roots, seed?.link || (pmodels.links || []).find((l) => l.id === paneAt.useon), pmodels.links)}
                          {...paneProps} />
      </div>
    ) : null
  ) : paneKind === "predict" ? (
    // Waits for the models, so a reload knows whether it refreshes one.
    seed || pmodels.links ? (
      <div className="rw tt-side">
        <PredictionPane key={`${panePosition.id}:${seed?.n || 0}:${predictLink?.id || ""}`} link={predictLink} {...paneProps} />
      </div>
    ) : null
  ) : fitAt ? (
    <div className="rw tt-side">
      <FitPane key={`${panePosition.id}:${seed?.n || 0}`} {...fitAt} {...paneProps} />
    </div>
  ) : null;
  Object.assign(scope, { paneSide });
}
