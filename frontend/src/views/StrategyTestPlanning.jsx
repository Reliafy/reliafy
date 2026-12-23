import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { getStrategyAnalysis } from "../api.js";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import ToolPage from "../components/ToolPage.jsx";
import { SavedOfKind } from "../components/StrategyTool.jsx";
import { STRATEGY_TOOLS } from "../strategyTools.js";
import Card from "../components/ui/Card.jsx";
import Tabs from "../components/ui/Tabs.jsx";
import DemonstrationTest from "../components/DemonstrationTest.jsx";
import SequentialTestPlan from "../components/SequentialTestPlan.jsx";
import LifeTestPlan from "../components/LifeTestPlan.jsx";
import AcceleratedTestPlan from "../components/AcceleratedTestPlan.jsx";
import ComparisonPlan from "../components/ComparisonPlan.jsx";
import GrowthTestPlan from "../components/GrowthTestPlan.jsx";
import { parseDemoPrefill } from "../requirement.js";
import { TEST_PLAN_TABS, tabFromPath } from "../testPlanning.js";
import { savedPlanTab } from "../savedPlans.js";
import "./StrategyTestPlanning.css";

const INTRO = {
  demonstration: "Show a design meets a reliability or MTBF target: how many units to test, for how long, and how many failures to allow. Or read back a test that is over.",
  sequential: "Decide as failures come in: stop as soon as the evidence is clear, usually well before a fixed-length test would.",
  life: "How precisely a life test will estimate a B-life or the mean life, and the units or test time a precision needs.",
  accelerated: "The stresses to test at, the units at each, and the failures to expect, to estimate the life at use.",
  comparison: "Did the change work? The operating time or units it takes to tell a real improvement from luck.",
  growth: "How long a test, analyse and fix programme takes to reach an MTBF, from its first phase and its growth rate.",
};

// Strategy › Test planning: planning reliability tests before they're run,
// one tab per kind of test (each tab its own path, so it can be linked).
// The Demonstration tab keeps the old Demonstration test page's links: a
// requirement in the query string (b, life, conf, unit; #295) pre-fills it,
// and "Use this model" (#294) brings a model's β and unit. A saved plan opens
// again on its own tab with its inputs and answer (?saved=<analysis id>).
export default function StrategyTestPlanning() {
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const tab = tabFromPath(pathname);
  const query = useMemo(() => new URLSearchParams(search), [search]);
  // Each tab stays open once visited (hidden when another is shown), so what
  // was typed on one survives a look at another. A link's prefill (a
  // requirement, an ALT model) is kept by the tab it was for: coming back through the
  // tabs carries no query, and must not start the form again.
  const [visited, setVisited] = useState(() => new Set([tab]));
  useEffect(() => { setVisited((v) => (v.has(tab) ? v : new Set([...v, tab]))); }, [tab]);
  const demoSearch = useRef(search);
  if (tab === "demonstration" && search) demoSearch.current = search;
  // The demonstration tab's link carries a life model: not one this tab can start from.
  const altLink = useRef({ model: null, use: null });
  if (tab === "accelerated" && search) altLink.current = { model: query.get("model"), use: query.get("use") };
  const initial = useMemo(() => parseDemoPrefill(demoSearch.current), [demoSearch.current]); // eslint-disable-line react-hooks/exhaustive-deps
  // A saved plan opened again: its form starts from the inputs it was saved with.
  const savedId = query.get("saved");
  const [saved, setSaved] = useState({});
  const [savedError, setSavedError] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!savedId) return undefined;
    let live = true;
    setSavedError(null);
    getStrategyAnalysis(savedId)
      .then((d) => live && setSaved((s) => ({ ...s, [savedPlanTab(d.kind) || tab]: savedPlanTab(d.kind) ? d : null })))
      .catch((e) => live && setSavedError(e.message));
    return () => { live = false; };
  }, [savedId, attempt]); // eslint-disable-line react-hooks/exhaustive-deps
  const waiting = savedId && saved[tab]?.id !== savedId && saved[tab] !== null;
  // A chart drawn while its tab was hidden has no width: redraw on showing it.
  useEffect(() => { window.dispatchEvent(new Event("resize")); }, [tab]);
  const show = (id) => tab === id || visited.has(id);

  const tool = STRATEGY_TOOLS[tab === "accelerated" ? "accelerated" : tab === "sequential" ? "sequential"
    : tab === "comparison" ? "comparison" : "testPlanning"];
  return (
    <ToolPage section="strategy" title="Test planning" help={tool.help} purpose={INTRO[tab]}>
      <Tabs
        label="Kind of test"
        tabs={TEST_PLAN_TABS.map((t) => ({ id: t.id, label: t.label }))}
        value={tab}
        onChange={(id) => navigate(TEST_PLAN_TABS.find((t) => t.id === id).path)}
      />
      {waiting && (savedError
        ? <LoadFailed onRetry={() => setAttempt((n) => n + 1)} error={savedError} to="/strategy" label="See all saved analyses" />
        : <Loading card />)}
      <Card hidden={!!waiting}>
        {show("demonstration") && (
          <div hidden={tab !== "demonstration"}>
            <DemonstrationTest key={`${demoSearch.current}|${saved.demonstration?.id || ""}`} initial={initial} saved={saved.demonstration} />
          </div>
        )}
        {show("sequential") && (
          <div hidden={tab !== "sequential"}><SequentialTestPlan key={saved.sequential?.id} saved={saved.sequential} /></div>
        )}
        {show("life") && <div hidden={tab !== "life"}><LifeTestPlan /></div>}
        {show("accelerated") && (
          <div hidden={tab !== "accelerated"}>
            <AcceleratedTestPlan key={`${altLink.current.model || ""}|${altLink.current.use || ""}`}
                                 modelId={altLink.current.model} useStress={altLink.current.use} />
          </div>
        )}
        {show("comparison") && <div hidden={tab !== "comparison"}><ComparisonPlan key={saved.comparison?.id} saved={saved.comparison} /></div>}
        {show("growth") && <div hidden={tab !== "growth"}><GrowthTestPlan /></div>}
      </Card>
      {(tab === "demonstration" || tab === "sequential" || tab === "comparison") && <SavedOfKind kind={tool.kind} noun={tool.noun} />}
    </ToolPage>
  );
}
