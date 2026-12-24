// The main pages the design-system smoke checks open (phonewidth.spec.js, typescale.spec.js):
// the section landings, the tools, a model, a diagram, a work order, a package, a product and
// the Explorer on the seeded depot conveyor (smoke/seed.js). Ids come from the API, so a page
// whose record isn't there is left out rather than failing.
export async function mainPages(request) {
  const j = async (p) => { try { return await (await request.get(p)).json(); } catch { return {}; } };
  const pages = {
    home: "/home", models: "/models/life", data: "/data", rbds: "/systems/rbds", runs: "/systems/runs",
    assets: "/asset-register", rcm: "/maintenance/rcm", orders: "/maintenance/work-orders", packages: "/maintenance/packages", calendar: "/maintenance/calendar",
    settings: "/settings", team: "/team", tokens: "/tokens", reports: "/reports", forecasts: "/forecasts",
    spares: "/forecasts/spares", strategy: "/strategy", replacement: "/strategy/replacement", libraries: "/libraries",
    risk: "/risk", newModel: "/models/new", predictions: "/predictions", changes: "/changes", guides: "/guides",
    model: "/models/m/sample-model-bearings-weibull", recurrent: "/models/recurrent/sample-rec-compressors",
    degradation: "/models/degradation/sample-deg-brake-wear", rbd: "/systems/b/sample-rbd-instrument-air-design",
  };
  const wo = (await j("/api/maintenance/work-orders")).work_orders?.[0];
  if (wo) pages.order = `/maintenance/work-orders/${wo.id}`;
  const pkg = (await j("/api/maintenance/packages")).packages?.[0];
  if (pkg) pages.package = `/maintenance/packages/${pkg.id}`;
  const prod = (await j("/api/maintenance/products")).products?.[0];
  if (prod) pages.product = `/products/${prod.id}`;
  const depot = ((await j("/api/maintenance/overview")).tree || []).find((n) => /Depot conveyor/.test(n.name));
  if (depot) {
    pages.explorer = `/asset-register/explorer?arrange=positions&root=${depot.id}&sel=${depot.id}`;
    pages.explorerMaintenance = `${pages.explorer}&tab=maintenance`;
  }
  return pages;
}
