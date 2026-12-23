import { useSearchParams } from "react-router-dom";
import ToolPage from "../components/ToolPage.jsx";
import { SavedOfKind } from "../components/StrategyTool.jsx";
import { STRATEGY_TOOLS } from "../strategyTools.js";
import Card from "../components/ui/Card.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import OverhaulReplace from "../components/OverhaulReplace.jsx";
import RepairOrReplace from "../components/RepairOrReplace.jsx";
import { modelFromSearch } from "../modelNext.js";

const TOOL = STRATEGY_TOOLS.overhaulReplace;

const PURPOSE = {
  unit: "For a unit repaired at each failure: when to replace it, and how often to overhaul it on the way if you do, for the lowest long-run cost.",
  fleet: "For a fleet whose units differ: the long-run cost of repairing a new unit until it's written off, replacing it at an age, or replacing it at a count of failures.",
};

// Strategy › Overhaul and replace: overhaul every X, replace after N overhauls, for a repairable
// unit. A link can preset it: ?model=<saved repairable model>&repair=&overhaul=&replace=&restores=&now=&use=
// (a saved analysis's "Open in Overhaul and replace", a model's "Use this model"). ?mode=fleet
// opens the fleet rule instead: repair again or replace, from a joint frailty model (gap 4.6).
export default function StrategyOverhaulReplace() {
  const [params, setParams] = useSearchParams();
  const mode = params.get("mode") === "fleet" ? "fleet" : "unit";
  const pick = (m) => {
    const next = new URLSearchParams(params);
    if (m === "unit") next.delete("mode");
    else next.set("mode", m);
    setParams(next, { replace: true });
  };
  const presets = {
    cost_repair: params.get("repair"), cost_overhaul: params.get("overhaul"), cost_replace: params.get("replace"),
    overhaul_restores: params.get("restores"), current_interval: params.get("now"), use_per_year: params.get("use"),
  };
  const model = modelFromSearch(`?${params}`);
  return (
    <ToolPage
      section="strategy"
      title="Overhaul and replace"
      help={TOOL.help}
      purpose={PURPOSE[mode]}
    >
      <SegmentedControl
        label="Overhaul and replace mode"
        value={mode}
        onChange={pick}
        options={[
          { value: "unit", label: "One unit: repair, overhaul, replace" },
          { value: "fleet", label: "Fleet: repair or replace" },
        ]}
      />
      <Card>
        {mode === "fleet" ? <RepairOrReplace />
          : <OverhaulReplace key={[...params.values()].join("|")} modelId={model} presets={presets} />}
      </Card>
      {mode === "unit" && <SavedOfKind kind={TOOL.kind} noun={TOOL.noun} />}
    </ToolPage>
  );
}
