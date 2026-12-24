// The main feature pages, each of which must be linked from at least one
// how-to guide (frontend/src/content/guides/*.md), in its body or as its
// `related_href`. guideChecks.test.js fails for any entry no guide links to.
//
// Why: guides fell behind the app when features shipped without one. When a
// release adds or moves a main page, add it here; the test then says which
// page needs a guide until one links to it. Keep it to pages a user would
// look for help on, not every route (detail pages, settings tabs, redirects).
// Most of Maintenance is operators-only for now and stays off this list; the
// asset tree and its FME(C)A are open to every account (Dec 2026).
//
// `href` is a path the router knows (checked too); a query string on it must
// appear on the guide's link (a mode such as ?mode=calendar).
export const GUIDE_COVERAGE = [
  // Where the app opens.
  { feature: "Home", href: "/home" },
  // Life data and the other model types.
  { feature: "Fit a non-repairable model (life data)", href: "/models/new" },
  { feature: "Repairable models (repairable systems)", href: "/models/recurrent" },
  { feature: "Accelerated life models", href: "/models/alt" },
  { feature: "Degradation models", href: "/models/degradation" },
  { feature: "Condition and life (remaining life from readings)", href: "/models/joint" },
  { feature: "Per-demand (one-shot) models", href: "/models/new?mode=perdemand" },
  { feature: "Maintainability prediction", href: "/maintainability" },
  { feature: "Libraries: your data and models to share or publish, and the built-in handbooks", href: "/libraries" },
  // Data.
  { feature: "Data (datasets)", href: "/data" },
  // System modelling.
  { feature: "Reliability block diagrams", href: "/systems/rbds" },
  { feature: "RBD builder (targets, design, phases, production, outages)", href: "/systems/b" },
  { feature: "Simulation run history", href: "/systems/runs" },
  { feature: "Reliability prediction (a parts count)", href: "/predictions" },
  { feature: "Reliability prediction: new prediction", href: "/predictions/new" },
  { feature: "Fault trees built by hand", href: "/systems/fault-trees" },
  // Strategy.
  { feature: "Saved strategy analyses", href: "/strategy" },
  { feature: "Optimal replacement by age", href: "/strategy/replacement" },
  { feature: "Replacement over a shutdown calendar", href: "/strategy/replacement?mode=calendar" },
  { feature: "Compare two models", href: "/strategy/compare" },
  { feature: "Failure-finding interval", href: "/strategy/failure-finding" },
  { feature: "Overhaul and replace", href: "/strategy/overhaul-replace" },
  { feature: "Test planning", href: "/strategy/test-planning" },
  { feature: "Test planning: sequential test", href: "/strategy/test-planning/sequential" },
  { feature: "Test planning: life test precision", href: "/strategy/test-planning/life" },
  { feature: "Test planning: accelerated test", href: "/strategy/test-planning/accelerated" },
  { feature: "Test planning: comparison", href: "/strategy/test-planning/comparison" },
  { feature: "Test planning: reliability growth", href: "/strategy/test-planning/growth" },
  // Fleets.
  { feature: "Fleet failure and spares forecasts", href: "/forecasts" },
  { feature: "Spares forecast (quick, not saved)", href: "/forecasts/spares" },
  { feature: "Hours forecast (quick, not saved)", href: "/forecasts/hours" },
  { feature: "Cost forecast (quick, not saved)", href: "/forecasts/costs" },
  { feature: "Condition monitoring (tracked items)", href: "/risk" },
  // The asset tree and its FME(C)A.
  { feature: "Assets (the asset tree, and FME(C)A on it)", href: "/asset-register" },
  // RCM.
  { feature: "RCM studies", href: "/maintenance/rcm" },
  // RCM is also on the Explorer's RCM tab (/asset-register/explorer?tab=rcm), a
  // page the guide check treats as operators-only while the Explorer is
  // (guides/rcm-on-your-asset-tree.md, hidden, is opened from the tab itself and
  // describes it without a link). When the Explorer opens to every account, add:
  //   { feature: "RCM on the asset tree", href: "/asset-register/explorer?tab=rcm" },
  // Missions (the Explorer's and a product page's Missions tab, ?tab=missions; rows under their models
  // on the Models tab too) are on the same operators-only page: guides/missions.md and
  // missions-and-phases.md are opened from the tab itself (Read the guide) and describe it without a
  // link. When the Explorer opens, add:
  //   { feature: "Missions on the asset tree", href: "/asset-register/explorer?tab=missions" },
  // Sharing, reports and teams.
  { feature: "Reports (reports, saved analyses, shared links)", href: "/reports" },
  { feature: "Teams", href: "/team" },
  { feature: "What changed in the workspace", href: "/changes" },
  // Agents, MCP and the API.
  { feature: "Reliability Agent", href: "/agent" },
  { feature: "Claude (MCP) connector", href: "/api-docs/mcp" },
  { feature: "API tokens", href: "/settings?tab=api" },
  { feature: "API reference", href: "/api-docs" },
  { feature: "Command line", href: "/api-docs/cli" },
];
