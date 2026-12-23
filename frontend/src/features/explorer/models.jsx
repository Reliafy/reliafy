// The Explorer's Modelling tab: its actions, table, heading menu and details.
import { MODEL_COLUMNS, MODEL_TREE_HEAD, ModelCell, ModelSide, ParamsPanel, modelPhoneRow, unlinkModel } from "../../components/ModelTable.jsx";
import { MissionModelCell, missionPhoneRow } from "../../components/MissionTable.jsx";
import { isMissionRow, positionMissionActions, missionCountText } from "../../explorerMissions.js";
import EmptyState from "../../components/ui/EmptyState.jsx";
import { isStrategyRow } from "../../positionStrategy.js";
import { priorFrom } from "../../fitDialog.js";
import {
  MODEL_USUAL, attachGroups, builtRbdLink, isModelRow, rollupText as modelRollup, classModelHint, lifeModelOf, opensInPane, bindingOf,
} from "../../explorerModels.js";
import { linkPositionModel, setNeverFails } from "../../api.js";
import { ColumnChooser } from "../../components/RcmWorksheet.jsx";
import { classFields, classKey } from "../../positionClass.js";
import Loading from "../../components/ui/Loading.jsx";
import { NEVER_FAILS, aboveOf } from "./pieces.js";

// What the Modelling tab's menus do: attach, open, refit, use, unlink.
export function modelActions(scope) {
  const {
    navigate, phone, detailsHeading, setModelModal, confirm, setRcmFocus, setPanel, setExpanded, say, pmodels, pmissions, reloadModels, whole, pick,
    openPane, openFit, openPredict, openRedundancy, openBind, leavePane, openRbd, insideOf, buildRbd, askRebuild, viewOnly,
  } = scope;
  // The Modelling tab's attach groups for a position (explorerModels.attachGroups), and what each item opens.
  const predictionOf = (pid) => (pmodels.links || []).find((l) => l.position_id === pid && l.role === "prediction") || null;
  const modelGroups = (pid, positionClass) => attachGroups({ positionClass: positionClass || "", hasPrediction: !!predictionOf(pid),
    hasLifeModel: !!lifeModelOf(pmodels.links, pid), builtRbd: !!builtRbdLink(pmodels.links, pid), viewOnly,
    hasInside: insideOf(pid).length > 0 });
  // A position's Add a mission… on the Models tab, after the attach groups (or, where it can't have
  // one, the same item off, saying why). A model row's menu has its own (modelMissionActions).
  const missionGroup = (r) => {
    if (!pmissions.links || r?.type !== "pos") return [];
    const add = positionMissionActions(r, { viewOnly })[0];
    return add ? [{ ...add, label: "Add a mission…" }] : [];
  };
  const attachAt = (pid, id) => {
    const rr = whole.rows.get(pid);
    const position = { id: pid, name: rr?.ref.name || "(no name)", ...classFields(rr?.ref) };
    if (id === "model-attach-fit-life") return openFit(position);
    if (id === "model-attach-predict") return openPredict(position);
    if (id === "model-refresh-predict") return openPredict(position, predictionOf(pid));
    if (id === "model-attach-rbd-build") return buildRbd(position);
    if (id === "model-attach-redundancy") return openRedundancy(position);
    if (id === "model-attach-rbd-new") {
      return setModelModal({ kind: "rbd-new", position, hasInside: insideOf(pid).length > 0, hasModel: !!lifeModelOf(pmodels.links, pid) });
    }
    if (id === "model-attach-rbd-open") return openRbd(position, builtRbdLink(pmodels.links, pid)?.model_id);
    if (id === "model-attach-rbd-rebuild") return askRebuild(position, builtRbdLink(pmodels.links, pid));
    // Add to library…: the position's life model in use (else its first) snapshotted into a data library.
    if (id === "model-attach-to-library") return setModelModal({ kind: "to-library", position, link: lifeModelOf(pmodels.links, pid) });
    return setModelModal({ kind: id.slice(13), position });
  };
  // A model row's details spread across the table (a double-click, Open, Enter), as a measurement row's.
  // An RBD row opens the builder in the table area instead (opensInPane).
  // A model's Strategy (its row, or Add a strategy… on the model's row): the pane beside the tree.
  const openStrategy = async (link, how = null) => {
    if (!link || !(await leavePane())) return;
    const pr = whole.rows.get(link.position_id);
    openPane("strategy", { id: link.position_id, name: pr?.ref.name || "(no name)" }, { rbd: link.id, how });
  };
  scope.openStrategy = openStrategy;
  const openModel = (key) => {
    const row = whole.rows.get(key);
    if (isStrategyRow(row)) return openStrategy(row.ref.link);
    const link = row?.ref?.link;
    if (opensInPane(link)) {
      const pr = whole.rows.get(link.position_id);
      return openRbd({ id: link.position_id, name: pr?.ref.name || "(no name)" }, link.model_id);
    }
    pick(key, { go: true });
    if (!phone) setExpanded(true);
    setTimeout(() => detailsHeading.current?.focus(), 0);
  };
  const modelAction = (r, id) => {
    const link = r.ref.link;
    const position = { id: r.ref.position_id, name: whole.rows.get(r.ref.position_id)?.ref.name || "(no name)" };
    if (id === "model-strategy-add" || id === "model-strategy-open") openStrategy(link);
    else if (id === "model-open") openModel(r.key);
    else if (id === "model-rbd-pane") openRbd(position, link.model_id);
    else if (id === "model-page" && link.model?.path) leavePane().then((ok) => ok && navigate(link.model.path));
    else if (id === "model-refit") {
      const scope = link.source?.scope;
      openFit({ ...position, ...classFields(whole.rows.get(r.ref.position_id)?.ref) },
        { link, start: { data: scope === "class" ? "class" : "position" } });
    }
    else if (id === "model-predict") openPredict(position, link);
    else if (id === "model-bind") openBind(position, bindingOf(link), { link, name: link.model?.name || link.name });
    else if (id === "model-adjust") leavePane().then((ok) => ok && openPane("adjust", position, { link, rbd: link.id }));
    else if (id === "model-to-library") setModelModal({ kind: "to-library", position, link });
    else if (id === "model-use-on") leavePane().then((ok) => ok && openPane("useon", position, { link, rbd: link.id }));
    else if (id === "model-rebuild") askRebuild(position, link);
    else if (id === "model-use") {
      linkPositionModel(position.id, { use_link_id: link.id }).then(() => {
        say(`${link.model?.name || link.name} is now ${position.name}'s model in use.`);
        reloadModels(position.id);
      }, (e) => say(e.message, "error"));
    }
    else if (id === "model-bayes") {
      const withClass = { ...position, ...classFields(whole.rows.get(r.ref.position_id)?.ref) };
      // The fit pane with this row's model as the prior: a Bayesian row takes its new failures (its own prior kept).
      openFit(withClass, { ...priorFrom(link), from: link.id });
    }
    else if (id === "model-params-edit") setModelModal({ kind: "params", position, link });
    else if (id === "model-replace") setModelModal({ kind: "assign", position, link });
    else if (id === "model-unlink") unlinkModel(confirm, link, (text) => { say(text); setPanel(false); setRcmFocus(null); reloadModels(link.position_id || position.id); });
  };
  Object.assign(scope, { predictionOf, modelGroups, missionGroup, attachAt, openModel, modelAction });
}

// The Modelling tab's table.
export function buildModelTable(scope) {
  const {
    modelCols, setLifeAdd, unsavedMission, pmodels, display, shownWidth, focus, reveal, viewOnly, openModel, openMissionRow, wideDetails,
  } = scope;
  // The Models tab's table: the tree, then Kind, Source, Headline, Mean life (or B10),
  // Confidence and Used by; a position's roll-up across them. A mission, its phases and their
  // covariates and node status rules are rows under the model each is flown on, in the same
  // columns (MissionModelCell).
  const modellingRollup = (r, isOpen) => [modelRollup(r, isOpen), missionCountText(r, isOpen)].filter(Boolean).join(" · ");
  // Add a life model… (or another, once it has one) on the picked position's own row.
  const addLifeButton = (r, label) => (
    <button type="button" className="link mt-add-life" onClick={(e) => { e.stopPropagation(); setLifeAdd(r.key); }}>{label}</button>
  );
  const addAnotherLife = (r) => r.type === "pos" && r.key === focus && !viewOnly && !r.ref?.never_fails
    && ((display.rows.get(r.key) || r).lsum?.n || 0) > 0;
  const lcols = wideDetails ? [] : MODEL_COLUMNS.filter((c) => modelCols.includes(c.id));
  const lwidths = Object.fromEntries(lcols.map((c) => [c.id, c.width]));
  const modelTable = {
    cols: lcols, widths: lwidths, treeW: shownWidth, total: shownWidth + lcols.reduce((t, c) => t + c.width, 0), expanded: wideDetails,
    tab: "models", what: "models and missions", treeHead: MODEL_TREE_HEAD, readOnly: true,
    canEditName: () => false, onEdit: () => {}, onCommit: () => {}, onCancel: () => {}, onGoto: (key) => reveal(key),
    renderCell: (r, c) => (isModelRow(r) ? <ModelCell r={r} col={c} /> : isMissionRow(r) ? <MissionModelCell r={r} col={c} unsaved={unsavedMission} /> : null),
    onOpen: (key) => {
      const r = display.rows.get(key);
      return isModelRow(r) ? openModel(key) : isMissionRow(r) ? openMissionRow(r) : undefined;
    },
    rollupOf: (r, isOpen) => {
      if (r.type !== "pos") return null;
      const text = modellingRollup(r, isOpen) || (r.lall?.n ? "" : classModelHint(r, pmodels.classModels, { short: true }));
      // The picked position with a life model of its own: a second one (another failure mode) is one
      // click away on its row, as the first was on the empty state beside the table.
      if (!addAnotherLife(r)) return text;
      return <span>{text}{text ? " · " : null}{addLifeButton(r, "Add another life model…")}</span>;
    },
    phoneRow: (r, isOpen) => {
      if (isMissionRow(r)) return missionPhoneRow(r, "", unsavedMission);
      const got = modelPhoneRow(r, r.type === "pos" ? modellingRollup(r, isOpen) : "");
      // On a phone the tree is the screen, with no empty state beside it: the picked position has Add a
      // life model… on its second line (the wide screen has its button), or Add another… once it has one.
      if (r.type !== "pos" || r.key !== focus || viewOnly || r.ref?.never_fails) return got;
      const has = ((display.rows.get(r.key) || r).lsum?.n || 0) > 0;
      return {
        ...got,
        line: (
          <span>
            {got.line}{got.line ? " · " : null}
            {addLifeButton(r, has ? "Add another life model…" : "Add a life model…")}
          </span>
        ),
      };
    },
    hint: null, drag: null,
  };
  Object.assign(scope, { modelTable });
}

// The Modelling tab's heading menu and column chooser.
export function buildModelMenu(scope) {
  const {
    phone, modelsOn, tabMenu, colsOpen, setColsOpen, modelCols, setModelCols, panel, display, focusRow, modelGroups, missionGroup, attachAt,
    missionAction, posRow, moreButton,
  } = scope;
  // The Modelling tab's "…": attach a model to the position picked (fit from its history, a
  // saved one, its class's), the columns; and the row picked's own (from its details).
  const modelPosition = posRow?.type === "pos" ? { id: posRow.key, name: posRow.ref.name || "(no name)" } : null;
  // The heading's "…": the same three groups (two levels), a line, Columns… and the row picked's own.
  const modelMenu = modelsOn && modelPosition ? [
    ...modelGroups(modelPosition.id, classKey(posRow.ref)).map((g) => ({
      ...g, items: g.items.map((it) => ({ ...it, title: it.reason, onSelect: () => attachAt(modelPosition.id, it.id) })),
    })),
    ...missionGroup(display.rows.get(posRow.key) || posRow).map((it) => ({
      ...it, title: it.reason || it.title, onSelect: () => missionAction(display.rows.get(posRow.key) || posRow, it.id) })),
    { separator: true },
    !phone && { id: "l-columns", label: "Columns…", onSelect: () => setColsOpen(true) },
    ...(isModelRow(focusRow) && panel ? tabMenu || [] : []),
  ].filter(Boolean) : [];
  const modelColumns = modelsOn && colsOpen && !phone && (
    <ColumnChooser open cols={modelCols} usual={MODEL_USUAL} columns={MODEL_COLUMNS}
                   onCols={(next) => setModelCols(next)} onClose={() => setColsOpen(false)} returnFocus={moreButton} />
  );
  Object.assign(scope, { modelMenu, modelColumns });
}

// A model row's details, and what the Modelling tab shows a position with no model.
export function buildModelSide(scope) {
  const {
    phone, modelsOn, missionsOn, detailsHeading, setTabMenu, lifeAdd, setLifeAdd, load, panel, setPanel, say, pmodels, reloadModels, whole, display,
    focusRow, panePosition, openPane, leavePane, viewOnly, attachAt, modelAction, expandDetails, collapseDetails, posRow, wideDetails, closeDetails,
  } = scope;
  // The Modelling tab with a model row picked: its details beside the table (a sheet on a phone).
  const modelRow = modelsOn && panel && isModelRow(focusRow) && !isStrategyRow(focusRow) ? focusRow : null;
  const modelSide = modelRow ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={() => setPanel(false)} aria-hidden="true" />}
      <ModelSide r={modelRow} phone={phone} expanded={wideDetails} onExpand={expandDetails} onCollapse={collapseDetails}
                 onClose={closeDetails} headingRef={detailsHeading} onMenu={setTabMenu} onAction={modelAction} canEdit={!viewOnly} />
    </div>
  ) : null;
  // The Models tab with a mission, phase, covariate or rule row picked: its details beside the
  // table (a sheet on a phone).
  const missionRow = missionsOn && panel && isMissionRow(focusRow) ? focusRow : null;
  // The Models tab on a position with no model of its own (nothing picked in the table): its empty
  // state beside the table, with Add a life model… (#1005: the one visible way, opening the parameters
  // form there), fitting one from its failure history and Never fails; every other way stays in the
  // row's ⋯ menu. At the asset's top it shows only when nothing below has a model either, so a full
  // table keeps its width. Not on a phone, where the tree is the screen (the ⋯ menu and the Summary have it).
  const posSums = posRow?.type === "pos" ? display.rows.get(posRow.key) : null;
  const modelsLanding = modelsOn && !phone && !panePosition && !!pmodels.links && !!posSums
    && !pmodels.pending.has(posRow.key) && (posSums.lsum?.n || 0) === 0 && ((posSums.lall?.n || 0) === 0 || (posRow.depth || 0) > 0);
  // Its models still loading (a slow read can take seconds): say so beside the table, where the empty
  // state and its Add a life model… will be, rather than an empty table that reads as "nothing to do here".
  const modelsLoading = modelsOn && !phone && !panePosition && posRow?.type === "pos" && !lifeAdd
    && (!pmodels.links || pmodels.pending.has(posRow.key));
  const lifeAddRow = modelsOn && !panePosition && lifeAdd && posRow?.type === "pos" && posRow.key === lifeAdd ? posRow : null;
  // Marked as never failing (a frame: it always works), or marked back, from the landing.
  const markNeverFails = (key, on) => setNeverFails(key, on).then(() => {
    load();
    say(on ? "Marked as never failing: it needs no life model." : "It can fail again: give it a life model.", "ok", { fade: true });
  }, (e) => say(e.message, "error"));
  const neverFailsHere = modelsLanding && !!posRow.ref.never_fails;
  const landingOff = viewOnly ? { disabled: true, reason: viewOnly } : {};
  // A life model just typed in and attached: offered on the other positions at once (#1013: Use on
  // several positions… went unfound on the row menu), as that row's own Use on several positions… does.
  const savedLife = (made, text, position) => {
    if (!made?.id || viewOnly) return say(text);
    say(text, "ok", { action: { label: "Use it on other positions too…",
      onSelect: () => leavePane().then((ok) => ok && openPane("useon", position, { link: made, rbd: made.id })) } });
  };
  const modelLandingSide = lifeAddRow ? (
    <div className="rw tt-side">
      {phone && <div className="rw-scrim" onClick={() => setLifeAdd(null)} aria-hidden="true" />}
      <ParamsPanel key={lifeAddRow.key} phone={phone} position={{ id: lifeAddRow.key, name: lifeAddRow.ref.name || "this position", above: aboveOf(whole.rows, lifeAddRow.key) }}
                   onCancel={() => setLifeAdd(null)}
                   onFit={() => { setLifeAdd(null); attachAt(lifeAddRow.key, "model-attach-fit-life"); }}
                   onDone={(made, text) => {
                     const position = { id: lifeAddRow.key, name: lifeAddRow.ref.name || "this position" };
                     setLifeAdd(null); savedLife(made, text, position); reloadModels(lifeAddRow.key);
                   }} />
    </div>
  ) : modelsLoading ? (
    <div className="rw tt-side">
      <Loading card label={`Loading the models on ${posRow.ref.name || "this position"}…`} />
    </div>
  ) : modelsLanding ? (
    <div className="rw tt-side">
      {neverFailsHere ? (
        <EmptyState title={`${posRow.ref.name || "This position"}: ${NEVER_FAILS.toLowerCase()}`} guide="models-on-your-asset-tree" className="models-landing"
                    actions={[{ id: "can-fail", label: "It can fail", onSelect: () => markNeverFails(posRow.key, false), ...landingOff }]}>
          Marked as never failing, so it needs no life model. An RBD built from what it sits in draws it as a block
          that is always working.
        </EmptyState>
      ) : (
        <EmptyState title={`No model on ${posRow.ref.name || "this position"} yet`} guide="models-on-your-asset-tree" className="models-landing"
                    actions={[
                      { id: "life-add", label: "Add a life model…", primary: true, onSelect: () => setLifeAdd(posRow.key), ...landingOff },
                      { id: "model-attach-fit-life", label: "Fit from failure history…", onSelect: () => attachAt(posRow.key, "model-attach-fit-life"), ...landingOff },
                      { id: "never-fails", label: NEVER_FAILS, onSelect: () => markNeverFails(posRow.key, true), ...landingOff },
                    ]}>
          A life model says how this position fails over time. Add one (a saved model, or numbers you have: a data sheet, a
          handbook, an MTBF), or fit one from its failure history. A part that never fails (a frame) needs none: mark it so.
          The row's ⋯ menu has the other ways: the data library, its class, an RBD or a parts-count prediction.
        </EmptyState>
      )}
    </div>
  ) : null;
  Object.assign(scope, { modelSide, missionRow, savedLife, modelLandingSide });
}
