// The Explorer's rows: each tab's read grafted into the tree.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTreeMeasurements } from "../../components/MeasurementTable.jsx";
import { graftMeasurements } from "../../explorerMeasurements.js";
import { useTreeModels } from "../../components/ModelTable.jsx";
import { useTreeMissions } from "../../components/MissionTable.jsx";
import { nestMissions, graftMissions } from "../../explorerMissions.js";
import { useTreeTasks } from "../../components/TaskTreeTable.jsx";
import { anyFilter, filterTasks, graftTasks } from "../../explorerTasks.js";
import { SAVED_EVENT } from "../../components/SaveAnalysisButton.jsx";
import { strategiesByLink } from "../../positionStrategy.js";
import { useTreeOperations } from "../../components/OperationsTable.jsx";
import { graftModels } from "../../explorerModels.js";
import { getItemClasses, listStrategyAnalyses } from "../../api.js";
import { graftRcm, hasLinkedEvidence } from "../../explorerRcm.js";
import { graftFmea } from "../../explorerFmea.js";
import { buildDisplay } from "../../assetTree.js";
import { isDesignScope } from "../../products.js";
import { workspaceToday } from "../../workspaceDate.js";

// The tree's rows: the arrangement's tree with the tab's own rows in it (`whole`), from each tab's read.
export function useExplorerRows(scope) {
  const {
    root, fmeaOn, rcmOn, measOn, modelsOn, missionTabOn, missionsOn, tasksOn, opsOn, data, mode, version, selected, rcm, setPicked, tfilters,
  } = scope;
  // By Classes: the item-class taxonomy, read with the tree (and again after each change). Until
  // it's in, the tree is empty rather than every position under "No item class" for a moment.
  const [classTree, setClassTree] = useState(null);
  const byClasses = mode === "classes";
  useEffect(() => {
    if (!byClasses) return undefined;
    let live = true;
    getItemClasses()
      .then((d) => live && setClassTree(d.tree || []))
      .catch(() => live && setClassTree([]));
    return () => { live = false; };
  }, [byClasses, version]);
  const base = useMemo(() => buildDisplay(byClasses ? (data && classTree ? { ...data, classes: classTree } : null) : data, mode),
    [data, mode, byClasses, classTree]);
  // By Classes, a position's Summary reads its row in the Positions tree (what's inside it,
  // what's overdue there or inside), the same facts whichever way the tree is arranged.
  const structure = useMemo(() => (byClasses && data ? buildDisplay(data, "positions") : null), [byClasses, data]);
  // The Measurements tab: every position's points, settings, channels and consumables.
  const meas = useTreeMeasurements({ on: measOn && !!data, display: data ? base : null });
  // The Modelling tab: every model attached to a position.
  const pmodels = useTreeModels({ on: modelsOn && !!data, within: root });
  // The Operations tab: every position's duty, other use, windows and time zone, in one read.
  const pops = useTreeOperations({ on: opsOn && !!data, root });
  // The strategies saved for models on positions (a model's Strategy row shows once it has one): read
  // with the tab, and again when one is saved. Only rows of this tree's models are grafted, so no
  // other asset's strategy shows here.
  const [strategyList, setStrategyList] = useState(null);
  const [strategyTick, setStrategyTick] = useState(0);
  useEffect(() => {
    const onSaved = () => setStrategyTick((t) => t + 1);
    window.addEventListener(SAVED_EVENT, onSaved);
    return () => window.removeEventListener(SAVED_EVENT, onSaved);
  }, []);
  useEffect(() => {
    if (!modelsOn || !data) return undefined;
    let live = true;
    listStrategyAnalyses().then((d) => live && setStrategyList(d.analyses || [])).catch(() => live && setStrategyList([]));
    return () => { live = false; };
  }, [modelsOn, !!data, strategyTick]); // eslint-disable-line react-hooks/exhaustive-deps
  const strategies = useMemo(() => strategiesByLink(strategyList || []), [strategyList]);
  // The Models tab's missions: every position's RBDs and their missions.
  const pmissions = useTreeMissions({ on: missionsOn && !!data, within: root });
  // A model attached, changed or removed changes which positions can fly a mission (FLT-J08: the Missions
  // tab said "needs a life model" after one was attached, until a reload, since the Models and Missions
  // tabs share one missions read that only ran when the tabs were switched on). So every models' reload
  // reads the missions again too.
  // Through a ref, so a handler kept from an earlier render still reloads the missions read in use now.
  const missionsReload = useRef(null);
  missionsReload.current = missionsOn ? pmissions.load : null;
  const loadModels = pmodels.load;
  const reloadModels = useCallback((at = null) => {
    const done = loadModels(at);
    missionsReload.current?.();
    return done;
  }, [loadModels]);
  // The Maintenance tab: every task in the asset opened, in one read (the whole register open: the
  // asset the row picked is in, its top row; never every asset's).
  const tasksWithin = useMemo(() => {
    if (root) return root;
    let k = selected[mode];
    if (!base?.rows?.has(k)) return null;
    while (base.rows.get(k)?.parent != null && base.rows.has(base.rows.get(k).parent)) k = base.rows.get(k).parent;
    const top = base.rows.get(k);
    return top?.type === "pos" || top?.type === "loc" ? k : null;
  }, [root, base, selected, mode]);
  // A product's design has no packages or forecasts (no due dates there: they're the built items').
  const tasksDesign = isDesignScope(data, root);
  // The asset opened is what its scope says (a place opened by Positions draws its row as a
  // position's heading); any other top row is what its row says.
  const tasksKind = tasksWithin && data?.scope?.id === tasksWithin ? (data.scope.kind === "place" ? "loc" : "pos")
    : base?.rows?.get(tasksWithin)?.type || (data?.scope?.kind === "place" ? "loc" : "pos");
  // The RCM tab reads them too: its header counts the tasks that serve no failure mode (the gap).
  const ptasks = useTreeTasks({ on: (tasksOn || (rcmOn && !fmeaOn)) && !!data, within: tasksWithin, kind: tasksKind, packages: !tasksDesign });
  // A change on the RCM tab (a task linked to a failure mode) changes the gap: read the tasks again.
  const ptasksLoad = ptasks.load;
  useEffect(() => { if (rcmOn && !fmeaOn && rcm) ptasksLoad(); }, [rcm]); // eslint-disable-line react-hooks/exhaustive-deps
  const whole = useMemo(() => (rcmOn && rcm ? (fmeaOn ? graftFmea(base, rcm) : graftRcm(base, rcm))
    : measOn && meas.data ? graftMeasurements(base, meas.data, data?.today || workspaceToday(), meas.fittedAt)
      : modelsOn && pmodels.links ? (pmissions.links ? nestMissions(graftModels(base, pmodels.links, strategies), pmissions.links, pmissions.hasModel, pmissions.otherModel, pmissions.flyable)
        : graftModels(base, pmodels.links, strategies))
        : missionTabOn && pmissions.links ? graftMissions(base, pmissions.links, pmissions.hasModel, pmissions.otherModel, pmissions.flyable)
          : tasksOn && ptasks.tasks ? graftTasks(base, filterTasks(ptasks.tasks, tfilters), {
            prune: anyFilter(tfilters), packages: ptasks.packages, all: ptasks.tasks,
          })
            : base), [base, rcmOn, fmeaOn, rcm, measOn, meas.data, meas.fittedAt, data?.today, modelsOn, pmodels.links, strategies, missionsOn, missionTabOn, pmissions.links, pmissions.hasModel, pmissions.otherModel, pmissions.flyable, tasksOn, ptasks.tasks, ptasks.packages, tfilters]);
  const linkedEvidence = useMemo(() => hasLinkedEvidence(rcm), [rcm]);
  // The modes picked that are still in the tree after a read.
  useEffect(() => {
    setPicked((was) => {
      if (!was.size) return was;
      const kept = [...was].filter((k) => whole.rows.get(k)?.type === "mode");
      return kept.length === was.size ? was : new Set(kept);
    });
  }, [whole, setPicked]);
  Object.assign(scope, {
    base, structure, meas, pmodels, pops, strategyList, strategies, pmissions, reloadModels, tasksWithin, ptasks, whole, linkedEvidence,
  });
}
