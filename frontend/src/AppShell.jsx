import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { applyPageTitle } from "./components/usePageTitle.js";
import "./openTips.js"; // before any pane: the first to hear Escape
import NavBar from "./components/NavBar.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import Sidebar from "./components/Sidebar.jsx";
import ChatPanel from "./components/ChatPanel.jsx";
import VerifyEmailBanner from "./components/VerifyEmailBanner.jsx";
import NoticeBanner from "./components/NoticeBanner.jsx";
import NeedsApproval from "./components/approvals/NeedsApproval.jsx";
import { useAuth } from "./AuthProvider.jsx";
import { LOCAL_AUTH } from "./firebase.js";
import { WalkthroughProvider } from "./components/Walkthrough.jsx";
const BillingPage = lazy(() => import("./views/BillingPage.jsx"));
// Local accounts (self-hosted): the administrators' page of people.
const OrganisationPage = lazy(() => import("./views/OrganisationPage.jsx"));
const HomePage = lazy(() => import("./views/HomePage.jsx"));
const ReportsPage = lazy(() => import("./views/ReportsPage.jsx"));
const PlannedPage = lazy(() => import("./views/PlannedPage.jsx"));
const ModellingHome = lazy(() => import("./views/ModellingHome.jsx"));
const AllModelsPage = lazy(() => import("./views/AllModelsPage.jsx"));
const NewModelPage = lazy(() => import("./views/NewModelPage.jsx"));
const ModelPage = lazy(() => import("./views/ModelPage.jsx"));
const JointHome = lazy(() => import("./views/JointHome.jsx"));
const JointNewPage = lazy(() => import("./views/JointNewPage.jsx"));
const JointModelPage = lazy(() => import("./views/JointModelPage.jsx"));
const DegradationHome = lazy(() => import("./views/DegradationHome.jsx"));
const DegradationModelPage = lazy(() => import("./views/DegradationModelPage.jsx"));
const RecurrentHome = lazy(() => import("./views/RecurrentHome.jsx"));
const RecurrentNewPage = lazy(() => import("./views/RecurrentNewPage.jsx"));
const RecurrentModelPage = lazy(() => import("./views/RecurrentModelPage.jsx"));
const AltHome = lazy(() => import("./views/AltHome.jsx"));
// Libraries: yours, shared with you and public (with the built-in handbooks), every entry by kind,
// one library's page, and a handbook's record and component pages.
const LibrariesHome = lazy(() => import("./views/Libraries.jsx"));
const LibraryEntriesPage = lazy(() => import("./views/Libraries.jsx").then((m) => ({ default: m.LibraryEntriesPage })));
const LibraryPage = lazy(() => import("./views/Libraries.jsx").then((m) => ({ default: m.LibraryPage })));
const LibraryRecord = lazy(() => import("./views/LibraryPages.jsx").then((m) => ({ default: m.LibraryRecord })));
const LibraryComponent = lazy(() => import("./views/LibraryPages.jsx").then((m) => ({ default: m.LibraryComponent })));
const AltNewPage = lazy(() => import("./views/AltNewPage.jsx"));
const DegradationNewPage = lazy(() => import("./views/DegradationNewPage.jsx"));
const AltModelPage = lazy(() => import("./views/AltModelPage.jsx"));
const RbdHome = lazy(() => import("./views/RbdHome.jsx"));
const RbdBuilder = lazy(() => import("./views/RbdBuilder.jsx"));
// Simulation run history (#112).
const RbdRuns = lazy(() => import("./views/RbdRuns.jsx"));
const RbdRunsDetail = lazy(() => import("./views/RbdRunsDetail.jsx"));
const FaultTreeHome = lazy(() => import("./views/FaultTreeHome.jsx"));
const FaultTreeEditor = lazy(() => import("./views/FaultTreeEditor.jsx"));
const RbdRunsCompare = lazy(() => import("./views/RbdRunsCompare.jsx"));
const DatasetsHome = lazy(() => import("./views/DatasetsHome.jsx"));
const DatasetPage = lazy(() => import("./views/DatasetPage.jsx"));
const StrategyReplacement = lazy(() => import("./views/StrategyReplacement.jsx"));
const StrategyCompare = lazy(() => import("./views/StrategyCompare.jsx"));
const StrategyFailureFinding = lazy(() => import("./views/StrategyFailureFinding.jsx"));
const StrategyOverhaulReplace = lazy(() => import("./views/StrategyOverhaulReplace.jsx"));
const StrategyTestPlanning = lazy(() => import("./views/StrategyTestPlanning.jsx"));
const StrategyAnalyses = lazy(() => import("./views/StrategyAnalyses.jsx"));
const StrategyTracking = lazy(() => import("./views/StrategyTracking.jsx"));
const FleetForecasts = lazy(() => import("./views/FleetForecasts.jsx"));
const FleetTrackingHome = lazy(() => import("./views/FleetTrackingHome.jsx"));
const FleetForecastPage = lazy(() => import("./views/FleetForecastPage.jsx"));
// The quick forecast tool (Spares, Hours and Cost forecast): one page, three views, nothing saved.
const ForecastTool = lazy(() => import("./views/ForecastTool.jsx"));
const StrategyAnalysisPage = lazy(() => import("./views/StrategyAnalysisPage.jsx"));
// Reliability prediction: a parts count from handbook base rates.
const ReliabilityPredictions = lazy(() => import("./views/ReliabilityPredictions.jsx"));
const ReliabilityPredictionNew = lazy(() => import("./views/ReliabilityPredictionNew.jsx"));
const ReliabilityPredictionPage = lazy(() => import("./views/ReliabilityPredictionPage.jsx"));
// Maintainability prediction: the list, the calculator and a saved prediction.
const MaintainabilityHome = lazy(() => import("./views/MaintainabilityHome.jsx"));
const MaintainabilityNewPage = lazy(() => import("./views/MaintainabilityNewPage.jsx"));
const MaintainabilityPage = lazy(() => import("./views/MaintainabilityPage.jsx"));
const MaintenanceOrders = lazy(() => import("./views/MaintenanceOrders.jsx"));
const MyWork = lazy(() => import("./views/MyWork.jsx"));
const MaintenancePackages = lazy(() => import("./views/MaintenancePackages.jsx"));
const MaintenanceRequests = lazy(() => import("./views/MaintenanceRequests.jsx"));
const MaintenanceRequest = lazy(() => import("./views/MaintenanceRequest.jsx"));
const MaintenanceLabels = lazy(() => import("./views/MaintenanceLabels.jsx"));
const ScannedRedirect = lazy(() => import("./views/ScannedRedirect.jsx"));
const MaintenancePerformance = lazy(() => import("./views/MaintenancePerformance.jsx"));
const MaintenanceLegalWork = lazy(() => import("./views/MaintenanceLegalWork.jsx"));
const MaintenanceApprovals = lazy(() => import("./views/MaintenanceApprovals.jsx"));
const MaintenancePackage = lazy(() => import("./views/MaintenancePackage.jsx"));
const MaintenancePlans = lazy(() => import("./views/MaintenancePlans.jsx"));
const MaintenanceCalendar = lazy(() => import("./views/MaintenanceCalendar.jsx"));
const MaintenanceStores = lazy(() => import("./views/MaintenanceStores.jsx"));
const MaintenancePlan = lazy(() => import("./views/MaintenancePlan.jsx"));
const MaintenancePlanDraft = lazy(() => import("./views/MaintenancePlanDraft.jsx"));
const RcmHome = lazy(() => import("./views/RcmHome.jsx"));
const RcmStudyPage = lazy(() => import("./views/RcmStudyPage.jsx"));
const MaintenanceAssets = lazy(() => import("./views/MaintenanceAssets.jsx"));
const MaintenancePosition = lazy(() => import("./views/MaintenancePosition.jsx"));
const FmeaPrint = lazy(() => import("./views/FmeaPrint.jsx"));
const FailureReportPrint = lazy(() => import("./views/FailureReportPrint.jsx"));
const MaintenanceWorkOrder = lazy(() => import("./views/MaintenanceWorkOrder.jsx"));
const JobSheets = lazy(() => import("./views/JobSheets.jsx"));
const MaintenanceItem = lazy(() => import("./views/MaintenanceItem.jsx"));
const AssetExplorer = lazy(() => import("./views/AssetExplorer.jsx"));
const MaintenanceProducts = lazy(() => import("./views/MaintenanceProducts.jsx"));
const ProductDetail = lazy(() => import("./views/MaintenanceProducts.jsx").then((m) => ({ default: m.ProductDetail })));
const MaintenanceLocation = lazy(() => import("./views/MaintenanceLists.jsx").then((m) => ({ default: m.MaintenanceLocation })));
const MaintenancePart = lazy(() => import("./views/MaintenancePart.jsx"));
// A point's and a channel's earlier own pages: they open in the Explorer's Measurements tab now.
const PointRedirect = lazy(() => import("./views/MeasurementRedirects.jsx").then((m) => ({ default: m.PointRedirect })));
const ChannelRedirect = lazy(() => import("./views/MeasurementRedirects.jsx").then((m) => ({ default: m.ChannelRedirect })));
const TeamSettingsPage = lazy(() => import("./views/TeamSettingsPage.jsx"));
const SettingsPage = lazy(() => import("./views/SettingsPage.jsx"));
const ApiDocsPage = lazy(() => import("./views/ApiDocsPage.jsx"));
const ReliabilityAgent = lazy(() => import("./views/ReliabilityAgent.jsx"));
// Pages added by optional extensions (extensions.js).
const ExtensionPage = lazy(() => import("./components/ExtensionPage.jsx"));
// What changed in the workspace (#41).
const ChangesPage = lazy(() => import("./views/ChangesPage.jsx"));
const DataModelPage = lazy(() => import("./views/DataModelPage.jsx"));
import { useAppConfig, useWorkManagementOn } from "./ConfigProvider.jsx";
import { unmatchedRoute } from "./appConfig.js";
import { useWorkspace } from "./WorkspaceProvider.jsx";
import { ExtensionsProvider, useExtensions } from "./ExtensionsProvider.jsx";
import { RolesProvider, useRoles } from "./RolesProvider.jsx";
import { MOVED, fillMoved, movedHref, movedTarget } from "./redirects.js";
import MaintenanceDoor from "./components/MaintenanceDoor.jsx";
import Loading from "./components/ui/Loading.jsx";

// The authenticated app shell. This module is code-split: App.jsx
// lazy-imports it, so the public/marketing pages ship without the app bundle.
// Each view is lazy too, so opening the app downloads only the shell and the
// page being viewed — the chart library (Plotly) and the diagram canvas (React
// Flow) arrive with the pages that use them. The chart module is prefetched
// once the browser is idle so the first chart page doesn't wait for it.

// An earlier address (redirects.js): to the page's new place, with the same
// ids, query, #hash and navigation state.
function Moved({ row }) {
  // Work orders off, here or in this workspace: Maintenance opens on Packages; with the asset tree alone, on
  // RCM studies. A row that depends on either waits for the answer.
  const workOrders = useWorkManagementOn();
  const { has, accessLoaded } = useRoles();
  const byAccess = movedTarget(row, { cmms: false }) !== row.to || movedTarget(row, { workOrders: false }) !== row.to;
  const to = movedTarget(row, { workOrders, cmms: !byAccess || has.maintenance });
  const params = useParams();
  const { search, hash, state } = useLocation();
  if (byAccess && !accessLoaded) return null;
  const encoded = Object.fromEntries(Object.entries(params).map(([k, v]) => [k, encodeURIComponent(v ?? "")]));
  return <Navigate to={movedHref(fillMoved(to, encoded), search, hash)} state={state} replace />;
}

// The desktop rail's collapsed/expanded choice is remembered per device.
// Storage can throw (private mode, blocked site data), so access is guarded.
const COLLAPSED_KEY = "reliafy.sidebarCollapsed";
function readCollapsed() {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

// True while the window matches `query`, following it as it changes.
function useMedia(query) {
  const [on, setOn] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const onChange = () => setOn(mq.matches);
    onChange();
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [query]);
  return on;
}

// Below this width the sidebar leaves the layout and becomes an off-canvas
// drawer, opened from the menu button in the top bar. Keep in step with the
// `max-width: 720px` sidebar rules in index.css.
const PHONE_QUERY = "(max-width: 720px)";
// Between a phone and this width (721–1100px) the rail starts folded, so the
// page keeps the room its desktop layout needs (an open rail takes 205px).
// It still opens from its toggle; that choice lasts until the window crosses
// this width or the page reloads, and never changes the remembered choice
// for a wide window.
const NARROW_QUERY = "(max-width: 1100px)";

export default function AppShell() {
  return (
    <ExtensionsProvider>
      <Shell />
    </ExtensionsProvider>
  );
}

function Shell() {
  const [wideCollapsed, setWideCollapsed] = useState(readCollapsed);
  const phone = useMedia(PHONE_QUERY);
  const narrow = useMedia(NARROW_QUERY);
  const [narrowOpen, setNarrowOpen] = useState(false);
  const collapsed = narrow ? !narrowOpen : wideCollapsed;
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButtonRef = useRef(null);
  const { pathname } = useLocation();
  const toggleCollapsed = () => {
    if (narrow) {
      setNarrowOpen((o) => !o);
      return;
    }
    const next = !wideCollapsed;
    setWideCollapsed(next);
    try {
      localStorage.setItem(COLLAPSED_KEY, next ? "1" : "0");
    } catch {
      // Not remembered on this device; the toggle still applies.
    }
  };
  // Crossing 1100px either way: a narrow window starts folded again.
  useEffect(() => {
    setNarrowOpen(false);
  }, [narrow]);
  // The drawer closes on navigation, and whenever the window grows wide
  // enough for the rail.
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname, phone]);
  // Each page's own tab title ("RBDs · Reliafy"); a detail page adds its
  // record's name with usePageTitle.
  useEffect(() => {
    applyPageTitle(pathname);
  }, [pathname]);
  // Backdrop tap, Escape or the close button: focus returns to the menu button.
  const closeMenu = useCallback(() => {
    setMenuOpen(false);
    menuButtonRef.current?.focus();
  }, []);
  // Deployment capabilities: hide the assistant and billing entirely when this
  // deployment can't offer them (e.g. an open-source self-hosted instance).
  const config = useAppConfig();
  const { ai, billing, reliability_agent: agentEnabled, maintenance: maintenanceEnabled } = config;
  // Keying the routed content on the workspace remounts every view on switch,
  // so all lists refetch under the new X-Workspace-Id without any per-view code.
  const { workspace } = useWorkspace();
  // And once a change on the page has gone for approval: it shows what waits.
  const [round, setRound] = useState(0);
  const { user } = useAuth();
  const { mounts: extensionMounts, loaded: extensionsLoaded } = useExtensions();
  useEffect(() => {
    const prefetch = () => import("./components/Plot.jsx").catch(() => {});
    if ("requestIdleCallback" in window) {
      const id = window.requestIdleCallback(prefetch, { timeout: 4000 });
      return () => window.cancelIdleCallback(id);
    }
    const id = window.setTimeout(prefetch, 2000);
    return () => window.clearTimeout(id);
  }, []);
  return (
    <RolesProvider>
    <WalkthroughProvider>
      {/* The first Tab stop: past the bar and the menu to the page. Focused
          by hand so the address keeps no #hash. */}
      <a className="skip-link" href="#main-content"
         onClick={(e) => { e.preventDefault(); document.getElementById("main-content")?.focus(); }}>
        Skip to content
      </a>
      <NavBar
        menuOpen={phone && menuOpen}
        onMenu={() => setMenuOpen((o) => !o)}
        menuButtonRef={menuButtonRef}
      />
      <VerifyEmailBanner />
      <NoticeBanner />
      <div className="layout">
        <Sidebar
          collapsed={!phone && collapsed}
          onToggle={toggleCollapsed}
          phone={phone}
          open={phone && menuOpen}
          onClose={closeMenu}
        />
        <main className="content" id="main-content" tabIndex={-1} key={`${workspace} ${round}`}>
          <ErrorBoundary>
          <Suspense fallback={<Loading card />}>
          <Routes>
            <Route path="/" element={<Navigate to="/home" replace />} />
            <Route path="/home" element={<HomePage />} />

            {/* Design: systems as designed. */}
            <Route path="/systems/rbds" element={<RbdHome />} />
            <Route path="/systems/b" element={<RbdBuilder />} />
            <Route path="/systems/b/:id" element={<RbdBuilder />} />
            <Route path="/systems/runs" element={<RbdRuns />} />
            <Route path="/systems/runs/compare" element={<RbdRunsCompare />} />
            <Route path="/systems/runs/:runId" element={<RbdRunsDetail />} />
            <Route path="/systems/fault-trees" element={<FaultTreeHome />} />
            <Route path="/systems/fault-trees/new" element={<FaultTreeEditor />} />
            <Route path="/systems/fault-trees/:id" element={<FaultTreeEditor />} />

            {/* Operate: the assets as maintained (Reliafy Maintenance), and
                their maintenance. ("/assets" is where the server keeps the
                build's files, so the register lives at /asset-register.) */}
            {/* Products (the designs) and Items (every serial-numbered thing). */}
            {maintenanceEnabled && <Route path="/products" element={<MaintenanceDoor title="Products"><MaintenanceProducts /></MaintenanceDoor>} />}
            {maintenanceEnabled && <Route path="/products/:id" element={<MaintenanceDoor title="Product"><ProductDetail /></MaintenanceDoor>} />}
            {maintenanceEnabled && <Route path="/asset-register" element={<MaintenanceAssets />} />}
            {maintenanceEnabled && <Route path="/asset-register/explorer" element={<AssetExplorer />} />}
            {maintenanceEnabled && <Route path="/asset-register/positions/:id" element={<MaintenancePosition />} />}
            {maintenanceEnabled && <Route path="/asset-register/positions/:id/fmea" element={<FmeaPrint />} />}
            {maintenanceEnabled && <Route path="/asset-register/failure-reports/:id/print" element={<FailureReportPrint />} />}
            {maintenanceEnabled && <Route path="/asset-register/items/:id" element={<MaintenanceItem />} />}
            {maintenanceEnabled && <Route path="/asset-register/locations/:id" element={<MaintenanceLocation />} />}
            {maintenanceEnabled && <Route path="/asset-register/parts/:id" element={<MaintenanceDoor title="Part"><MaintenancePart /></MaintenanceDoor>} />}
            {maintenanceEnabled && <Route path="/asset-register/labels" element={<MaintenanceLabels />} />}
            {/* What the code on a printed label opens: the asset's own page, in the workspace that has it. */}
            {maintenanceEnabled && <Route path="/a/:id" element={<ScannedRedirect />} />}
            {maintenanceEnabled && <Route path="/asset-register/points/:id" element={<PointRedirect />} />}
            {maintenanceEnabled && <Route path="/asset-register/channels/:id" element={<ChannelRedirect />} />}
            {/* Maintenance opens on Orders (/maintenance redirects there, redirects.js), then Packages. */}
            {/* Work orders off (workManagement.js, or the workspace's own choice): no Orders and no work
                order's page; their addresses land on Packages (the plan). They're kept, only hidden. */}
            {maintenanceEnabled && (
              <Route path="/maintenance/work-orders"
                     element={<MaintenanceDoor title="Orders" workOrders><MaintenanceOrders /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/work-orders/print"
                     element={<MaintenanceDoor title="Work orders to print" workOrders><JobSheets /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/work-orders/:id/print"
                     element={<MaintenanceDoor title="Work order" workOrders><JobSheets /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/my-work"
                     element={<MaintenanceDoor title="My work" workOrders><MyWork /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/calendar"
                     element={<MaintenanceDoor title="Calendar" workOrders><MaintenanceCalendar /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/packages"
                     element={<MaintenanceDoor title="Packages"><MaintenancePackages /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/inbox"
                     element={<MaintenanceDoor title="Requests"><MaintenanceRequests /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/inbox/:id"
                     element={<MaintenanceDoor title="Request"><MaintenanceRequest /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/packages/:id"
                     element={<MaintenanceDoor title="Package"><MaintenancePackage /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/approvals"
                     element={<MaintenanceDoor title="Approvals"><MaintenanceApprovals /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/plans" element={<MaintenanceDoor title="Plans"><MaintenancePlans /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/plans/:id" element={<MaintenanceDoor title="Plan"><MaintenancePlan /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/plans/drafts/:id"
                     element={<MaintenanceDoor title="Draft"><MaintenancePlanDraft /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/stores" element={<MaintenanceDoor title="Stores"><MaintenanceStores /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/work-orders/:id"
                     element={<MaintenanceDoor title="Work order" workOrders><MaintenanceWorkOrder /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/performance"
                     element={<MaintenanceDoor title="Performance" workOrders><MaintenancePerformance /></MaintenanceDoor>} />
            )}
            {maintenanceEnabled && (
              <Route path="/maintenance/required-by-law"
                     element={<MaintenanceDoor title="Required by law" workOrders><MaintenanceLegalWork /></MaintenanceDoor>} />
            )}
            {/* RCM studies: standalone worksheets, for every account (with or
                without Reliafy Maintenance). They share no data with the RCM
                on the asset tree (the Explorer's RCM tab). */}
            <Route path="/maintenance/rcm" element={<RcmHome />} />
            <Route path="/maintenance/rcm/:id" element={<RcmStudyPage />} />
            <Route path="/data-model" element={<DataModelPage />} />
            {/* Risk: models in use. Condition monitoring is the tracked items
                against their degradation models. */}
            <Route path="/risk" element={<FleetTrackingHome />} />
            <Route path="/risk/:fleetId" element={<StrategyTracking />} />

            {/* Analyse: the calculations. */}
            <Route path="/data" element={<DatasetsHome />} />
            <Route path="/data/:id" element={<DatasetPage />} />
            {/* Models opens on every model; its children are the types. */}
            <Route path="/models" element={<AllModelsPage />} />
            <Route path="/models/life" element={<ModellingHome />} />
            <Route path="/models/new" element={<NewModelPage />} />
            <Route path="/models/m/:id" element={<ModelPage />} />
            <Route path="/models/degradation" element={<DegradationHome />} />
            <Route path="/models/degradation/new" element={<DegradationNewPage />} />
            <Route path="/models/degradation/:id" element={<DegradationModelPage />} />
            <Route path="/models/recurrent" element={<RecurrentHome />} />
            <Route path="/models/recurrent/new" element={<RecurrentNewPage />} />
            <Route path="/models/recurrent/:id" element={<RecurrentModelPage />} />
            <Route path="/models/alt" element={<AltHome />} />
            <Route path="/models/alt/new" element={<AltNewPage />} />
            <Route path="/models/alt/:id" element={<AltModelPage />} />
            <Route path="/models/joint" element={<JointHome />} />
            <Route path="/models/joint/new" element={<JointNewPage />} />
            <Route path="/models/joint/:id" element={<JointModelPage />} />
            {/* Maintainability prediction: Mct, M_max and availability from a parts list. */}
            <Route path="/maintainability" element={<MaintainabilityHome />} />
            <Route path="/maintainability/new" element={<MaintainabilityNewPage />} />
            <Route path="/maintainability/:id" element={<MaintainabilityPage />} />
            <Route path="/strategy" element={<StrategyAnalyses />} />
            <Route path="/strategy/replacement" element={<StrategyReplacement />} />
            <Route path="/strategy/compare" element={<StrategyCompare />} />
            <Route path="/strategy/failure-finding" element={<StrategyFailureFinding />} />
            <Route path="/strategy/overhaul-replace" element={<StrategyOverhaulReplace />} />
            <Route path="/strategy/test-planning" element={<StrategyTestPlanning />} />
            <Route path="/strategy/test-planning/sequential" element={<StrategyTestPlanning />} />
            <Route path="/strategy/test-planning/life" element={<StrategyTestPlanning />} />
            <Route path="/strategy/test-planning/accelerated" element={<StrategyTestPlanning />} />
            <Route path="/strategy/test-planning/comparison" element={<StrategyTestPlanning />} />
            <Route path="/strategy/test-planning/growth" element={<StrategyTestPlanning />} />
            <Route path="/strategy/analyses/:id" element={<StrategyAnalysisPage />} />
            {/* Reliability prediction: the saved parts counts, the builder and each one's page. */}
            <Route path="/predictions" element={<ReliabilityPredictions />} />
            <Route path="/predictions/new" element={<ReliabilityPredictionNew />} />
            <Route path="/predictions/:id" element={<ReliabilityPredictionPage />} />
            {/* The fleets' forecasts and (Reliafy Maintenance) the position classes'. */}
            <Route path="/forecasts" element={<FleetForecasts />} />
            <Route path="/forecasts/spares" element={<ForecastTool />} />
            <Route path="/forecasts/hours" element={<ForecastTool />} />
            <Route path="/forecasts/costs" element={<ForecastTool />} />
            <Route path="/forecasts/:id" element={<FleetForecastPage />} />

            {/* Blank pages for menu entries not built yet (plannedPages.js). */}
            <Route path="/requirements" element={<PlannedPage id="requirements" />} />
            <Route path="/failures" element={<PlannedPage id="failures" />} />
            <Route path="/asset-register/fleets" element={<PlannedPage id="fleets" />} />
            <Route path="/libraries" element={<LibrariesHome />} />
            <Route path="/libraries/data" element={<LibraryEntriesPage type="data" />} />
            <Route path="/libraries/models" element={<LibraryEntriesPage type="model" />} />
            <Route path="/libraries/:id" element={<LibraryPage />} />
            <Route path="/libraries/:source/:record" element={<LibraryRecord />} />
            <Route path="/libraries/:source/components/:component" element={<LibraryComponent />} />

            <Route path="/reports" element={<ReportsPage />} />
            {agentEnabled && <Route path="/agent" element={<ReliabilityAgent />} />}

            {/* Account. */}
            <Route path="/team" element={<TeamSettingsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            {LOCAL_AUTH && user?.role === "admin" && <Route path="/organisation" element={<OrganisationPage />} />}
            <Route path="/api-docs" element={<ApiDocsPage page="" />} />
            <Route path="/api-docs/authentication" element={<ApiDocsPage page="authentication" />} />
            <Route path="/api-docs/tools" element={<ApiDocsPage page="tools" />} />
            <Route path="/api-docs/examples" element={<ApiDocsPage page="examples" />} />
            <Route path="/api-docs/cli" element={<ApiDocsPage page="cli" />} />
            <Route path="/api-docs/python" element={<ApiDocsPage page="python" />} />
            <Route path="/api-docs/files" element={<ApiDocsPage page="files" />} />
            <Route path="/api-docs/mcp" element={<ApiDocsPage page="mcp" />} />
            <Route path="/api-docs/v1-routes" element={<ApiDocsPage page="v1-routes" />} />
            <Route path="/changes" element={<ChangesPage />} />
            {billing && <Route path="/billing" element={<BillingPage />} />}

            {/* Earlier addresses, each to its page's new place (redirects.js). */}
            {/* Where an address lands can hang on the config (work management off: Maintenance opens
                on Packages), so those rows wait for it. */}
            {MOVED.map((m) => <Route key={m.path} path={m.path} element={
              !config.loaded && movedTarget(m, { workOrders: false }) !== m.to ? null : <Moved row={m} />
            } />)}
            {/* API tokens moved into Settings; keep old links working. */}
            <Route path="/tokens" element={<Navigate to="/settings?tab=api" replace />} />
            {/* Pages added by optional extensions (extensions.js). */}
            {extensionMounts.map((m) => (
              <Route key={`${m.extension}/${m.id}`} path={`${m.path}/*`} element={<ExtensionPage mount={m} />} />
            ))}
            {/* Until the config and the extension pages load, /billing, /agent
                and those pages aren't registered: wait rather than redirect a
                direct load of them. */}
            <Route
              path="*"
              element={unmatchedRoute(config, extensionsLoaded) === "redirect"
                ? <Navigate to="/home" replace />
                : <Loading card />}
            />
          </Routes>
          </Suspense>
          </ErrorBoundary>
        </main>
        {ai && <ChatPanel />}
      </div>
      <NeedsApproval onChanged={() => setRound((n) => n + 1)} />
    </WalkthroughProvider>
    </RolesProvider>
  );
}
