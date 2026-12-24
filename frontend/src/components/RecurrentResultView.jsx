import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import cx from "../cx.js";
import RecurrentCalculator from "./RecurrentCalculator.jsx";
import RecurrentAside, { CausesSide, GrowthModels } from "./RecurrentAside.jsx";
import RecurrentReach from "./RecurrentReach.jsx";
import RecurrentRelease from "./RecurrentRelease.jsx";
import RecurrentOverhaul from "./RecurrentOverhaul.jsx";
import OverhaulReplace from "./OverhaulReplace.jsx";
import RecurrentProjection from "./RecurrentProjection.jsx";
import RecurrentDiagnostics from "./RecurrentDiagnostics.jsx";
import RecurrentData from "./RecurrentData.jsx";
import SystemRates, { SystemRatesPlot } from "./SystemRates.jsx";
import { CausesPlot, McfPlot, NextFailureView, RecurrentEffects } from "./RecurrentCharts.jsx";
import { TrialsModels, TrialsPlot, TrialsTable } from "./RecurrentTrials.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import { planViews, ratePoints, recurrentTabs, resolveRecurrentTab } from "../recurrentResults.js";
import { apart, systemNoun } from "../systemNames.js";
import EmptyState from "./ui/EmptyState.jsx";
import { repairableRef } from "./ModelPicker.jsx";

// A few systems (five parts, three lines) are each read by itself under the plot; a fleet's are on the Data tab.
const showRates = (r) => (r.system_rates || []).length > 1 && r.system_rates.length <= 12;

// Beside the note that two ids look like one system: the way to read them as one, or as two again.
function SameIds({ note, onSameIds, modelId }) {
  const apart = note.id === "systems_typed_two_ways";
  if (!apart && note.id !== "systems_read_as_one") return null;
  if (onSameIds) {
    return (
      <>{" "}<button type="button" className="link" onClick={() => onSameIds(apart)}>{apart ? "Read them as one system" : "Count them as different systems"}</button></>
    );
  }
  return apart && modelId ? <>{" "}<Link className="link" to={`/models/recurrent/new?from=${encodeURIComponent(modelId)}&same_ids=1`}>Fit again with them as one system ›</Link></> : null;
}

// "its growth projection", and "its MTBF and target".
const planWords = (plans, view) => {
  const words = plans.find((p) => p.value === view)?.label || "";
  return /^[A-Z][a-z]/.test(words) ? words.charAt(0).toLowerCase() + words.slice(1) : words;
};

// A fitted recurrent-event (repairable-system) model in the model frame's
// tabs (components/model/), those that apply:
//   Failures over time  the MCF with the fitted curve [All failures | By cause]
//                       beside the failure rate and MTBF now and the model in words; success or
//                       failure trials open on the reliability of each block [By block | Failures so far]
//   Effects             what changes the failure rate (covariate models)
//   Calculator          expected failures, failure rate and MTBF, at a time or over a window
//   Plan ahead          [MTBF and target | Next failure | Release time | Growth projection | Overhaul interval | Overhaul and replace]
//   Diagnostics         the trend, growth and fit checks (a fit to data)
//   Data                what it was fitted to, and every parameter
// ``modelId`` (a saved model) adds the tools that ask the server (the growth
// projection, the overhaul interval); ``paramsOnly``: a model built from
// parameters. ``datasetId`` links the Data tab to its data. ``tab`` /
// ``onSameIds(same)`` (the wizard) fits again with ids typed two ways read as one system, or not.
// ``onTab``: the open tab (a page keeps it in its address); without them the
// view keeps its own. ``afterFirst``: its times count from the first failure. Handles data fits and models built from parameters.
export default function RecurrentResultView({
  results, name = null, modelId = null, paramsOnly = false, datasetId = null, tab: wanted = undefined, onTab = null,
  onSaveToPlan = null, afterFirst = false, onSameIds = null,
}) {
  const r = results || {};
  // An unsaved fit (the wizard) with a way to save: Plan ahead shows, its saved-model tools asking for the save.
  const ctx = { modelId, paramsOnly, unsaved: !modelId && !!onSaveToPlan };
  const tabs = recurrentTabs(r, ctx);
  const plans = planViews(r, ctx);
  const first = resolveRecurrentTab(tabs, wanted);
  const [own, setOwn] = useState(first.tab);
  const asked = resolveRecurrentTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const tab = asked.tab;
  // Different things in one fit (five parts, twelve months) open on each one's own rate, not the count of them all.
  const [causeView, setCauseView] = useState(first.view === "cause" ? "cause" : apart(r) ? "rates" : "all");
  const [plan, setPlan] = useState(() => (plans.some((p) => p.value === first.view) ? first.view : plans[0]?.value));
  // The Calculator stays once opened, so what was typed in it survives a look at another tab.
  const [calcOpened, setCalcOpened] = useState(tab === "calc");
  if (tab === "calc" && !calcOpened) setCalcOpened(true);
  const setTab = (id) => {
    setOwn(id);
    onTab?.(id);
  };
  // A Plan ahead view asked for by its own id (a link, "Use this model") opens it whenever the ask changes; the
  // switch above the views asks the same way, so the address says which one is open.
  const askedPlan = asked.tab === "plan" ? asked.view : null;
  useEffect(() => { if (askedPlan) setPlan(askedPlan); }, [askedPlan]);
  const label = name || r.model?.name || "Repairable model";
  const causes = (r.by_cause?.causes || []).length > 0;
  const [chosen, setChosen] = useState(() => r.by_cause?.causes?.[0]?.label ?? null);
  const onStats = tabs.some((t) => t.id === "diag") ? () => setTab("diag") : null;
  const onData = () => setTab("data");

  const byBlock = !!r.trials?.blocks?.length;
  const [trialsView, setTrialsView] = useState("blocks");

  // A software growth model: the share of the faults the testing is asked for.
  const [share, setShare] = useState(0.95);

  const planView = plans.some((p) => p.value === plan) ? plan : plans[0]?.value;
  const reaching = tab === "plan" && planView === "reach";
  const [reachOpened, setReachOpened] = useState(reaching);
  if (reaching && !reachOpened) setReachOpened(true);
  let body = null;
  switch (tab) {
    case "failures": {
      if (byBlock) {
        const blocks = trialsView === "blocks";
        body = (
          <PlotPanel
            className="rec-trials"
            sideClassName="rec-side rec-trials-side"
            plot={
              <PlotCard className="rec-growth-plot" controls={
                <SegmentedControl size="sm" label="What the chart shows" value={trialsView} onChange={setTrialsView}
                                  options={[{ value: "blocks", label: "Reliability by block" }, { value: "all", label: "Failures so far" }]} />
              }>
                {blocks ? <TrialsPlot r={r} name={label} /> : <McfPlot r={r} name={label} />}
              </PlotCard>
            }
            below={<TrialsModels r={r} />}
            side={<><TrialsTable r={r} /><RecurrentAside r={r} onStats={onStats} onData={onData} /></>}
          />
        );
        break;
      }
      const byCause = causes && causeView === "cause";
      const rates = !r.faults?.others?.length && !!ratePoints(r);
      const byRate = rates && causeView === "rates";
      const controls = (causes || rates) && (
        <SegmentedControl size="sm" label={rates ? "What to draw" : "Which failures"} value={byCause || byRate ? causeView : "all"} onChange={setCauseView}
                          options={[{ value: "all", label: "All failures" }, rates && { value: "rates", label: `Rate of each ${systemNoun(r)}` },
                            causes && { value: "cause", label: "By cause" }].filter(Boolean)} />
      );
      body = (
        <PlotPanel
          sideClassName="rec-side"
          plot={
            <PlotCard controls={controls} className={!byCause && r.faults?.others?.length ? "rec-growth-plot" : byRate ? "rec-rates-plot" : showRates(r) && !byCause ? "rec-over-rates" : undefined}>
              {byCause ? <CausesPlot r={r} name={label} chosen={chosen} /> : byRate ? <SystemRatesPlot r={r} name={label} /> : <McfPlot r={r} name={label} share={share} />}
            </PlotCard>
          }
          below={byCause ? null : r.faults?.others?.length > 0 ? <GrowthModels r={r} share={share} onShare={setShare} />
            : showRates(r) && <div className="mf-scroll rec-rates"><SystemRates r={r} /></div>}
          side={byCause ? <CausesSide r={r} chosen={chosen} onChoose={setChosen} />
            : <RecurrentAside r={r} share={share} onStats={onStats} onData={onData} onNext={plans.some((p) => p.value === "next")
              ? () => { setPlan("next"); setTab("plan"); } : null} />}
        />
      );
      break;
    }
    case "effects":
      body = <RecurrentEffects r={r} name={label} />;
      break;
    case "calc": // kept below, with the tools
      break;
    case "plan":
      if (planView === "next") body = <NextFailureView r={r} name={label} />;
      else if (!modelId && onSaveToPlan) {
        // Worked out on the saved model (the server reads it by id): save first, then it opens here.
        body = (
          <EmptyState status title={`Save the model to work out its ${planWords(plans, planView)}`}
                      body="Plan ahead works on the saved model. Saving keeps this fit and opens it at Plan ahead."
                      actions={[{ id: "rec-save-plan", label: "Save to plan ahead", primary: true, onSelect: () => onSaveToPlan(planView) }]} />
        );
      }
      break;
    case "diag":
      body = <RecurrentDiagnostics r={r} name={label} modelId={datasetId ? modelId : null} />;
      break;
    case "data":
      body = <RecurrentData r={r} datasetId={datasetId} modelId={modelId} />;
      break;
    default:
  }

  // The server tools stay mounted, so their inputs survive a look at another
  // view or tab.
  const tools = modelId && (
    <>
      {reachOpened && plans.some((p) => p.value === "reach") && (
        <div className="rec-plan-tool rec-plan-scroll" hidden={!reaching}>
          <RecurrentReach modelId={modelId} unit={r.unit} name={label} shown={reaching} />
        </div>
      )}
      {plans.some((p) => p.value === "release") && (
        <div className="rec-plan-tool rec-plan-scroll" hidden={!(tab === "plan" && planView === "release")}>
          <RecurrentRelease modelId={modelId} unit={r.unit} name={label} needsLife={r.model?.id === "musa_okumoto"} />
        </div>
      )}
      {plans.some((p) => p.value === "projection") && (
        <div className="rec-plan-tool" hidden={!(tab === "plan" && planView === "projection")}>
          <RecurrentProjection modelId={modelId} unit={r.unit} fitted={r.model?.id === "crow_amsaa" ? r.mtbf : null} />
        </div>
      )}
      {plans.some((p) => p.value === "replace") && (
        <div className="rec-plan-tool rec-plan-scroll" hidden={!(tab === "plan" && planView === "replace")}>
          <OverhaulReplace modelId={modelId} lockModel compact defaultName={`Overhaul and replace · ${label}`} />
        </div>
      )}
      {plans.some((p) => p.value === "overhaul") && (
        <div className="rec-plan-tool" hidden={!(tab === "plan" && planView === "overhaul")}>
          <RecurrentOverhaul modelId={modelId} unit={r.unit} name={label} systems={r.n_systems} failures={r.n_events} afterFirst={afterFirst}
                             model={repairableRef({ id: modelId, name: label, results: r })} />
        </div>
      )}
    </>
  );

  return (
    <ModelTabs
      tabs={tabs}
      value={tab}
      onChange={setTab}
      before={(
        <>
          {r.fit_warning && <div className="mf-before life-reading caveat" role="note">{r.fit_warning}</div>}
          {/* Tied times are a note about the data: beside the fit, its checks and its data, not on every tab. */}
          {(r.warnings || []).filter((w) => w.id !== "same_time_failures" || !["calc", "plan"].includes(tab)).map((w) => (
            <div key={w.id} className={cx("mf-before life-reading", w.id !== "systems_read_as_one" && "caveat")} role="note">
              {w.text}
              <SameIds note={w} onSameIds={onSameIds} modelId={datasetId ? modelId : null} />
            </div>
          ))}
          {tab === "plan" && plans.length > 1 && (
            <div className="mf-before rec-plan-bar">
              <SegmentedControl size="sm" label="Plan ahead" value={planView} onChange={(v) => { setPlan(v); setTab(v); }} options={plans} />
            </div>
          )}
        </>
      )}
    >
      {body}
      {tools}
      {calcOpened && (
        <div className="rec-kept" hidden={tab !== "calc"}>
          <RecurrentCalculator r={r} name={label} modelId={modelId}
                               onReach={modelId && plans.some((p) => p.value === "reach") ? () => { setPlan("reach"); setTab("plan"); } : null} />
        </div>
      )}
    </ModelTabs>
  );
}

