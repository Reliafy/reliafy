import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { listStrategyAnalyses, deleteStrategyAnalysis } from "../api.js";
import { relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import OverflowMenu from "../components/OverflowMenu.jsx";
import { SectionHeader, SectionList } from "../components/SectionPage.jsx";
import SafetyStarterCard from "../components/RbdSafetyStarter.jsx";
import { PlusIcon, RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { CompareIcon, CostIcon, ListIcon, StrategyIcon, TestIcon } from "../components/icons.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import Callout from "../components/ui/Callout.jsx";

const KIND_LABEL = {
  optimal_replacement: "Optimal replacement",
  compare_two: "Two-model comparison",
  failure_finding: "Failure finding",
  demonstration_test: "Demonstration test",
  sequential_test: "Sequential test",
  comparison_test: "Comparison test plan",
  on_condition_interval: "Check interval (P-F)",
  failure_finding_interval: "Test interval",
  calendar_replacement: "Shutdown calendar",
};

const HELP = { walkthrough: "replacement", guide: "optimal-replacement-interval" };

// The tools that make an analysis: the menu's Strategy children, and the
// "New analysis" menu here.
const TOOLS = [
  { to: "/strategy/replacement", icon: <CostIcon />, label: "Optimal replacement" },
  { to: "/strategy/compare", icon: <CompareIcon />, label: "Compare two models" },
  { to: "/strategy/failure-finding", icon: <StrategyIcon />, label: "Failure finding" },
  { to: "/strategy/test-planning", icon: <TestIcon />, label: "Test planning" },
  // Spares for the year live on a saved forecast (its Spares card): how many the items will use, what
  // to hold for the lead time, what to order now and buy over the forecast.
  { to: "/forecasts", icon: <ListIcon />, label: "Spares for the year" },
];

// The Strategy section's landing page: the saved analyses — persistent
// calculations that RCM decisions can link to as evidence. The tools that
// make them are its children in the menu, and under "New analysis".
export default function StrategyAnalyses() {
  const navigate = useNavigate();
  // A tool's "See all" opens the list filtered to its kind (?kind=).
  const [params] = useSearchParams();
  const kind = KIND_LABEL[params.get("kind")] ? params.get("kind") : "";
  const [analyses, setAnalyses] = useState(null);
  const [error, setError] = useState(null);

  const [loadError, setLoadError] = useState(null);
  const refresh = useCallback(() => {
    setLoadError(null);
    listStrategyAnalyses()
      .then((d) => setAnalyses(d.analyses))
      .catch(setLoadError);
  }, []);
  useEffect(() => refresh(), [refresh]);

  const confirm = useConfirm();
  const onDelete = async (a) => {
    if (!(await confirm(deleteOrRemoveConfirm(a, "analysis", { name: itemName(a) })))) return;
    try {
      await deleteStrategyAnalysis(a.id);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const pathOf = (id) => `/strategy/analyses/${id}`;

  const newAnalysis = (
    <OverflowMenu label={<><PlusIcon /> New analysis</>}>
      {TOOLS.map((t) => (
        <Link key={t.to} className="ovm-item ovm-tool" to={t.to}>{t.icon}{t.label}</Link>
      ))}
    </OverflowMenu>
  );

  return (
    <div className="app">
      <SectionHeader
        title="Strategy"
        purpose="Turn fitted models into maintenance decisions. Saved analyses can be cited as evidence for RCM decisions."
        help={HELP}
        primary={newAnalysis}
      />

      <SafetyStarterCard />

      {error && <Callout tone="danger">{error}</Callout>}

      <SectionList
        loadError={loadError}
        onRetry={refresh}
        key={kind}
        rows={analyses}
        noun={["saved analysis", "saved analyses"]}
        placeholder="Search analyses…"
        fields={(a) => [a.name, a.kind, KIND_LABEL[a.kind], a.headline]}
        types={Object.entries(KIND_LABEL).map(([value, label]) => ({ value, label }))}
        typeOf={(a) => a.kind}
        initialType={kind}
        help={HELP}
        empty={{
          title: "No saved analyses yet",
          body: <>Run a tool and save its result to see it here:{" "}
            {TOOLS.map((t, i) => (
              <span key={t.to}>{i > 0 && " · "}<Link to={t.to}>{t.label}</Link></span>
            ))}.</>,
        }}
        head={[
          <th key="n" style={{ width: "34%" }}>Analysis</th>,
          <th key="k" className="lib-opt" style={{ width: 180 }}>Kind</th>,
          <th key="r">Result</th>,
          <th key="s" className="lib-opt">Saved</th>,
          <th key="a"><span className="sr-only">Actions</span></th>,
        ]}
        render={(a) => (
          <tr key={a.id} className="is-clickable" onClick={rowOpen(navigate, pathOf(a.id))}>
            <td>
              <div className="lib-name">
                <RowLink to={pathOf(a.id)}>{itemName(a)}</RowLink>
                {a.shared_by && <Chip title={`Shared by ${a.shared_by}`}>Shared</Chip>}
              </div>
            </td>
            <td className="lib-opt">{KIND_LABEL[a.kind] || a.kind}</td>
            <td className="text-muted sm">{a.headline}</td>
            <td className="text-muted sm lib-opt">{relativeTime(a.updated_at || a.created_at)}</td>
            <RowActions item={a} to={pathOf(a.id)} onDelete={() => onDelete(a)} />
          </tr>
        )}
      />
    </div>
  );
}
