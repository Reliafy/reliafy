// The Explorer's Missions tab: its actions, table and details.
import MissionSide, { phaseRowChange } from "../../components/MissionSide.jsx";
import { MissionCell, MissionRollup, missionPhoneRow } from "../../components/MissionTable.jsx";
import {
  NEW_MISSION, changedPhases, isMissionRow, missionKey, missionParam, movePhase, phaseKey, withNewPhase, withoutPhase, MISSION_COLUMNS,
  MISSION_TREE_HEAD, rollupText as missionRollupText, newMissionLabel,
} from "../../explorerMissions.js";
import { dropFigure } from "../../missionFigures.js";
import { createPositionMission, deleteMission, getMission, updateMission, calculateMission } from "../../api.js";
import { saveErrorText } from "../../confirm.js";
import { classFields } from "../../positionClass.js";

// What the Missions tab's menus do: open a mission, add, move and delete its phases.
export function missionActions(scope) {
  const {
    pending, confirm, setMissionAddRule, say, pmissions, whole, pick, paneAt, paneKind, openPane, openRedundancy, leavePane, openRbd, buildRbd,
  } = scope;
  // The Missions tab: a mission opens in the table area (?mission=<RBD id>:<mission id>&on=<position>).
  // `phase`: the phase to open it on (its index: a phase row's), its name field focused.
  const openMission = async (positionId, rbdId, missionId, phase = null) => {
    if (!(await leavePane())) return;
    const pr = whole.rows.get(positionId);
    openPane("mission", { id: positionId, name: pr?.ref.name || "(no name)" }, { rbd: missionParam(rbdId, missionId), start: phase == null ? {} : { phase } });
  };
  // A mission or phase row opened (a double-click, Enter, Open…): a phase opens the mission on it.
  const openMissionRow = (r) => openMission(r.ref.position_id, r.ref.rbd.id, r.ref.mission.id, r.ref.phase ? r.ref.phase.index : null);
  scope.openMissionRow = openMissionRow;
  // A phase added, moved or deleted from the tree: the saved mission read, changed with the pane's
  // phase helpers (changedPhases) and saved through the mission's update route. `change`: editable
  // rows in, rows out. Resolves with the phases saved, or null (nothing saved; said why).
  const changeMissionPhases = async (r, change, done) => {
    if (!(await leavePane())) return null;
    const { rbd, mission } = r.ref;
    try {
      const detail = await getMission(rbd.id, mission.id);
      if (detail.rbd?.read_only) {
        say("This RBD is view only here: its missions can't be changed.", "error");
        return null;
      }
      const { phases, errors } = changedPhases(detail, change);
      if (errors.length) {
        say(`Not saved: ${errors[0]} Open the mission to put it right.`, "error");
        return null;
      }
      await updateMission(rbd.id, mission.id, { phases, expected_updated_at: detail.rbd?.updated_at });
      dropFigure(rbd.id, mission.id);
      // Worked out again, so the tree's figures follow the change (kept on the RBD for the lists).
      await calculateMission(rbd.id, mission.id).catch(() => null);
      say(done(phases));
      pmissions.load();
      return phases;
    } catch (e) {
      say(saveErrorText(e, { offline: navigator.onLine === false }), "error");
      return null;
    }
  };
  const addPhase = async (r) => {
    const phases = await changeMissionPhases(r, withNewPhase, (ps) => `Added ${ps[ps.length - 1].name} to ${r.ref.mission.name}: give it its name and duration.`);
    if (!phases) return;
    pending.current = phaseKey(r.ref.rbd.id, r.ref.mission.id, phases.length - 1);
    openMission(r.ref.position_id, r.ref.rbd.id, r.ref.mission.id, phases.length - 1);
  };
  // The mission open in the pane changed from the tree: the pane opened on it again, fresh.
  const reopenIfShown = (r, phase) => {
    if (paneKind === "mission" && paneAt?.mission === missionParam(r.ref.rbd.id, r.ref.mission.id)) {
      openMission(r.ref.position_id, r.ref.rbd.id, r.ref.mission.id, phase);
    }
  };
  const stepPhase = async (r, by) => {
    const { index } = r.ref.phase;
    const phases = await changeMissionPhases(r, (rows) => movePhase(rows, index, by), () => `Moved ${r.ref.name} ${by < 0 ? "earlier" : "later"}.`);
    if (!phases) return;
    pending.current = phaseKey(r.ref.rbd.id, r.ref.mission.id, index + by);
    reopenIfShown(r, index + by);
  };
  const removePhase = async (r) => {
    const ok = await confirm({
      title: `Delete ${r.ref.name}?`, body: `The phase goes from ${r.ref.mission.name}; its other phases and the RBD stay as they are.`,
      confirmLabel: "Delete the phase", cancelLabel: "Keep it", destructive: true,
    });
    if (!ok) return;
    const { index } = r.ref.phase;
    const phases = await changeMissionPhases(r, (rows) => withoutPhase(rows, index), () => `Deleted ${r.ref.name}.`);
    if (!phases) return;
    pending.current = phases.length ? phaseKey(r.ref.rbd.id, r.ref.mission.id, Math.min(index, phases.length - 1)) : missionKey(r.ref.rbd.id, r.ref.mission.id);
    reopenIfShown(r, null);
  };
  const removeMission = async (positionId, rbdId, mission, ownRbd = false) => {
    const ok = await confirm({
      title: `Delete ${mission.name}?`,
      body: ownRbd ? "The mission, its phases and its own RBD go. Other missions and the position's RBDs stay as they are."
        : "The mission and its phases go; the RBD stays as it is.",
      confirmLabel: "Delete the mission", cancelLabel: "Keep it", destructive: true,
    });
    if (!ok) return false;
    try {
      await deleteMission(rbdId, mission.id);
      say(`Deleted ${mission.name}.`);
      pmissions.load();
      return true;
    } catch (e) {
      say(saveErrorText(e, { offline: navigator.onLine === false }), "error");
      return false;
    }
  };
  // Add a mission: its name asked first, in the table pane (?mission=new); then one RBD per mission,
  // built from what's inside the position (placeholders flagged) and named after the mission. From a
  // model row's menu (`link`: that row's), it's flown on that model: a copy of the RBD, or the model
  // in use as its one block.
  const addMission = async (positionId, link = null) => {
    if (!(await leavePane())) return;
    const pr = whole.rows.get(positionId);
    openPane("mission", { id: positionId, name: pr?.ref.name || "(no name)" }, { rbd: NEW_MISSION, link });
  };
  // `form` (the Missions tab's): runs on (linkId or tree), setup and length.
  const createMission = async (positionId, positionName, name, link = null, form = null) => {
    try {
      const made = await createPositionMission(positionId, { name, linkId: link?.id || null, ...(form || {}) });
      const ph = made.placeholders?.length ? ` ${made.placeholders.length} block${made.placeholders.length === 1 ? " is a placeholder" : "s are placeholders"}: give ${made.placeholders.length === 1 ? "it a model" : "them models"} in its RBD.` : "";
      const from = made.built_from === "model" ? `one block, ${link?.model?.name || `${positionName}'s own model in use`}`
        : made.built_from === "copy" ? `a copy of ${link?.model?.name || `${positionName}'s RBD`}, wired as it is there` : `what's inside ${positionName}`;
      const series = made.series_warning ? " Every part is taken as needed: if one backs another up, change that in its RBD." : "";
      say(form ? `Added ${made.mission.name}, built from ${from}, with one phase of its length.${ph}${series}`
        : `Added ${made.mission.name} with an RBD of its own, built from ${from}.${ph}${series} Now give it ${made.mission.simple ? "its length" : "its phases"}.`);
      pmissions.load();
      pending.current = missionKey(made.rbd.id, made.mission.id);
      openMission(positionId, made.rbd.id, made.mission.id);
    } catch (e) {
      // Shown in the pane, beside the name typed (nothing was made).
      throw new Error(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };
  const missionAction = (r, id) => {
    const pid = r.type === "pos" ? r.key : r.ref.position_id;
    const pr = whole.rows.get(pid);
    const position = { id: pid, name: pr?.ref.name || "(no name)", ...classFields(pr?.ref) };
    if (id === "mission-open" || id === "mission-length" || id === "mission-phase-open" || id === "mission-rename") return openMissionRow(r);
    // Under a phase: its covariates (set in their details) and node status rules.
    if (id === "mission-rule-add") {
      setMissionAddRule(r.key);
      pick(r.key, { go: true });
      return undefined;
    }
    if (id === "mission-cov-set" || id === "mission-rule-edit") return pick(r.key, { go: true });
    if (id === "mission-cov-clear") {
      const c = phaseRowChange(r, id);
      return changeMissionPhases(r, c.change, () => c.text);
    }
    if (id === "mission-rule-delete") {
      return confirm({
        title: `Delete the rule for ${r.ref.rule.label}?`,
        body: `${r.ref.rule.label} goes back to working in ${r.ref.phase.name}. Other phases and the RBD stay as they are.`,
        confirmLabel: "Delete the rule", cancelLabel: "Keep it", destructive: true,
      }).then((ok) => {
        if (!ok) return null;
        const c = phaseRowChange(r, id);
        pending.current = phaseKey(r.ref.rbd.id, r.ref.mission.id, r.ref.phase.index);
        return changeMissionPhases(r, c.change, () => c.text);
      });
    }
    if (id === "mission-phase-add") return addPhase(r);
    if (id === "mission-phase-earlier" || id === "mission-phase-later") return stepPhase(r, id === "mission-phase-earlier" ? -1 : 1);
    if (id === "mission-phase-delete") return removePhase(r);
    if (id === "mission-rbd") return openRbd(position, r.ref.rbd.id);
    if (id === "mission-delete") return removeMission(pid, r.ref.rbd.id, r.ref.mission, !!r.ref.rbd.mission_rbd);
    if (id === "mission-new") return addMission(pid);
    // A model row's own: the mission flown on that model.
    if (id === "mission-new-on") return addMission(pid, r.ref.link);
    if (id.startsWith("mission-open-rbd:")) return openRbd(position, id.slice(17));
    if (id === "mission-build-rbd") return buildRbd(position);
    if (id === "mission-redundancy") return openRedundancy(position);
    return undefined;
  };
  Object.assign(scope, { removeMission, addMission, createMission, missionAction });
}

// The Missions tab's table.
export function buildMissionTable(scope) {
  const { unsavedMission, display, shownWidth, reveal, viewOnly, openMissionRow, addMission, wideDetails } = scope;
  // The Missions tab's table: the tree (each mission under the position it lives on, its phases
  // under it, their covariates and node status rules under each phase), then Phases or setting,
  // Length, Completes and Runs on; a position's roll-up counts its missions and those below.
  const mscols = wideDetails ? [] : MISSION_COLUMNS;
  const missionTable = {
    cols: mscols, widths: Object.fromEntries(mscols.map((c) => [c.id, c.width])), treeW: shownWidth,
    total: shownWidth + mscols.reduce((t, c) => t + c.width, 0), expanded: wideDetails,
    tab: "missions", what: "missions", treeHead: MISSION_TREE_HEAD, readOnly: true,
    canEditName: () => false, onEdit: () => {}, onCommit: () => {}, onCancel: () => {}, onGoto: (key) => reveal(key),
    renderCell: (r, c) => (isMissionRow(r) ? <MissionCell r={r} col={c} unsaved={unsavedMission} /> : null),
    onOpen: (key) => {
      const r = display.rows.get(key);
      return isMissionRow(r) ? openMissionRow(r) : undefined;
    },
    rollupOf: (r, isOpen) => (r.type === "pos"
      ? <MissionRollup text={missionRollupText(r, isOpen)} onAdd={viewOnly ? null : () => addMission(r.key)} label={newMissionLabel(r.ref.name)} /> : null),
    phoneRow: (r, isOpen) => missionPhoneRow(r, r.type === "pos" ? missionRollupText(r, isOpen).replace(/ · Add a mission$/, "") : "", unsavedMission),
    hint: null, drag: null,
  };
  Object.assign(scope, { missionTable });
}

// A mission row's details.
export function buildMissionSide(scope) {
  const {
    phone, detailsHeading, setTabMenu, setPanel, missionAddRule, setMissionAddRule, say, pmissions, reveal, viewOnly, missionAction, expandDetails,
    collapseDetails, wideDetails, closeDetails, missionRow,
  } = scope;
  const missionSide = missionRow ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={() => setPanel(false)} aria-hidden="true" />}
      <MissionSide key={missionRow.key} r={missionRow} phone={phone} expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
                   onClose={closeDetails} headingRef={detailsHeading} onMenu={setTabMenu} onAction={missionAction}
                   viewOnly={viewOnly || null} addRule={missionAddRule === missionRow.key}
                   onSelect={(k) => { reveal(k); setPanel(true); }}
                   onChanged={(text) => { if (text) say(text); setMissionAddRule(null); pmissions.load(); }} />
    </div>
  ) : null;
  Object.assign(scope, { missionSide });
}
