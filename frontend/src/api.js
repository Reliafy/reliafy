// Thin wrappers around the backend endpoints.
// The functions live in src/api/, one file per subject; this file only gathers them, so every
// importer keeps importing from api.js. core.js holds the shared plumbing (auth, the workspace,
// request, the bootstrap) and all module state; its helpers that were private to this file stay
// private (only the names listed here are passed on). Add a function to the file that owns its
// subject; a new file needs its line here.
export {
  apiRequest, authedFetch, dismissRolesOffer, fitModel, fmeaExcelUrl, getAppConfig, getColumns,
  getDataReading, getDistributions, getMaintenanceAccess, getMe, getMyCurrency, getMyRoles, getMyTimeZone,
  getWorkspace, hasFmeaExcel, rbdMeanForms, resetBootstrap, setMyCurrency, setMyRoles, setMyTimeZone,
  setWorkspace, shellRead, zeroFailureBound,
} from "./api/core.js";
export * from "./api/strategy.js";
export * from "./api/models.js";
export * from "./api/datasets.js";
export * from "./api/excel.js";
export * from "./api/rbd.js";
export * from "./api/billing.js";
export * from "./api/assistant.js";
export * from "./api/agent.js";
export * from "./api/faultTrees.js";
export * from "./api/degradation.js";
export * from "./api/recurrent.js";
export * from "./api/alt.js";
export * from "./api/predictions.js";
export * from "./api/rcm.js";
export * from "./api/teams.js";
export * from "./api/sharing.js";
export * from "./api/downloads.js";
export * from "./api/tokens.js";
export * from "./api/fleet.js";
export * from "./api/updateEmails.js";
export * from "./api/walkthroughs.js";
export * from "./api/home.js";
export * from "./api/maintenance/overview.js";
export * from "./api/maintenance/items.js";
export * from "./api/maintenance/failureReports.js";
export * from "./api/maintenance/photos.js";
export * from "./api/maintenance/records.js";
export * from "./api/maintenance/rcm.js";
export * from "./api/maintenance/tasks.js";
export * from "./api/maintenance/setup.js";
export * from "./api/maintenance/work.js";
export * from "./api/maintenance/jobs.js";
export * from "./api/maintenance/closeOut.js";
export * from "./api/maintenance/people.js";
export * from "./api/maintenance/productStructure.js";
export * from "./api/maintenance/signals.js";
export * from "./api/maintenance/classes.js";
export * from "./api/maintenance/conditions.js";
export * from "./api/joint.js";
export * from "./api/maintainability.js";
export * from "./api/maintenance/packages.js";
export * from "./api/maintenance/approvals.js";
export * from "./api/maintenance/restarts.js";
export * from "./api/maintenance/visits.js";
export * from "./api/maintenance/plans.js";
export * from "./api/maintenance/calendar.js";
export * from "./api/maintenance/stores.js";
export * from "./api/maintenance/requests.js";
export * from "./api/maintenance/fieldReports.js";
export * from "./api/maintenance/exports.js";
export * from "./api/maintenance/performance.js";
export * from "./api/maintenance/legal.js";
export * from "./api/maintenance/webhooks.js";
export * from "./api/maintenance/positionModels.js";
export * from "./api/dataLibrary.js";
export * from "./api/libraries.js";
export * from "./api/twoClocks.js";
